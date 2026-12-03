"""🎙️ Narra textos con la voz clonada de Miguel (Chatterbox multilingüe, licencia MIT: se puede usar en videos
monetizados). Corre en su propio entorno de Python (voz_venv) para no chocar con lo demás de la sala.

Uso: python voz_clon.py MUESTRA.wav TRABAJOS.json CARPETA_SALIDA
TRABAJOS.json = [{"nombre": "escena_01", "texto": "…"}, …] → CARPETA_SALIDA/escena_01.wav …
Imprime «AVANCE hechos total» para que la sala vea cómo va.

⚡ python voz_clon.py --servidor: se queda prendido con el modelo cargado (no vuelve a cargar 3 GB en cada trabajo).
Lee un trabajo por línea en la entrada: {"muestra": …, "trabajos": …, "salida": …} y contesta «LISTO» o «FALLO …»."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MAX_TROZO = 280  # caracteres por pedazo: frases juntas suenan con entonación seguida (no robótica)
INTENTOS = 3  # veces que se puede volver a narrar un pedazo que se oyó mal
PAUSA = {".": 0.2, "?": 0.24, "!": 0.24, ",": 0.08, ";": 0.14, ":": 0.14, "…": 0.24}


_UNI = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete "
        "dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro veinticinco veintiséis veintisiete "
        "veintiocho veintinueve").split()
_DEC = "_ _ _ treinta cuarenta cincuenta sesenta setenta ochenta noventa".split()
_CEN = "_ ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos ochocientos novecientos".split()


def _menor_mil(n: int) -> str:
    if n == 100:
        return "cien"
    c, r = divmod(n, 100)
    partes = [_CEN[c]] if c else []
    if r:
        partes.append(_UNI[r] if r < 30 else _DEC[r // 10] + (f" y {_UNI[r % 10]}" if r % 10 else ""))
    return " ".join(partes)


def en_palabras(n: int) -> str:
    """1985 → «mil novecientos ochenta y cinco»; 9094 → «nueve mil noventa y cuatro»; 2000000 → «dos millones»."""
    if n < 1000:
        return _menor_mil(n) if n else "cero"
    if n < 1_000_000:
        miles, r = divmod(n, 1000)
        txt = "mil" if miles == 1 else _menor_mil(miles).replace("uno", "un").replace("veintiun", "veintiún") + " mil"
        return txt + (f" {_menor_mil(r)}" if r else "")
    if n < 10 ** 12:
        mill, r = divmod(n, 1_000_000)
        txt = "un millón" if mill == 1 else en_palabras(mill).replace("uno", "un").replace("veintiun", "veintiún") + " millones"
        return txt + (f" {en_palabras(r)}" if r else "")
    return str(n)


def numeros_a_palabras(texto: str) -> str:
    """El clonador lee mejor «mil novecientos ochenta y cinco» que «1985»: números, %, $ y miles con coma → palabras."""
    texto = re.sub(r"(?<=\d),(?=\d{3}\b)", "", texto)  # 9,094 → 9094
    texto = re.sub(r"(?:US)?\$\s?(\d+(?:\.\d+)?)(\s(?:mil millones|millones|millón|mil)\b)?",
                   lambda m: f"{m.group(1)}{m.group(2)} de dólares" if m.group(2) else f"{m.group(1)} dólares", texto)
    texto = re.sub(r"(\d)\s?%", r"\1 por ciento", texto)

    def palabra(m):
        entero, _, dec = m.group(0).partition(".")
        if len(entero) > 12:
            return m.group(0)
        return en_palabras(int(entero)) + (f" punto {' '.join(_UNI[int(x)] for x in dec)}" if dec else "")
    texto = re.sub(r"\d+(?:\.\d+)?", palabra, texto)
    return re.sub(r"\b(veinti)?uno(?= (?:mil|millones|millón|de dólares)\b)", lambda m: "veintiún" if m.group(1) else "un", texto)


def trozos(texto: str) -> list[str]:
    """Parte el texto en frases (y las largas, en comas) para que cada pedazo suene natural."""
    frases = [f.strip() for f in re.split(r"(?<=[.!?¿¡…])\s+", re.sub(r"\s+", " ", texto or "")) if f.strip()]
    salida = []
    for f in frases:
        while len(f) > MAX_TROZO:
            corte = max(f.rfind(", ", 0, MAX_TROZO), f.rfind("; ", 0, MAX_TROZO), f.rfind(" ", 0, MAX_TROZO))
            corte = corte if corte > 40 else MAX_TROZO
            salida.append(f[:corte + 1].strip())
            f = f[corte + 1:].strip()
        if f:
            salida.append(f)
    juntas = []  # 🔗 frases cortas seguidas van en el mismo pedazo para que fluya
    for f in salida:
        if juntas and len(juntas[-1]) + len(f) + 1 <= MAX_TROZO:
            juntas[-1] += " " + f
        else:
            juntas.append(f)
    return juntas


def recortar(wav, sr: int):
    """Quita el silencio del inicio y del final de cada pedazo (si no, se juntan pausas y suena lento)."""
    fuerza = wav.abs().squeeze(0)
    umbral = max(float(fuerza.max()) * 0.02, 1e-4)
    voz = (fuerza > umbral).nonzero()
    if not len(voz):
        return wav
    ini = max(0, int(voz[0]) - int(sr * 0.04))
    fin = min(wav.shape[-1], int(voz[-1]) + int(sr * 0.08))
    return wav[..., ini:fin]


def _normal(texto: str) -> list[str]:
    import unicodedata
    t = unicodedata.normalize("NFKD", numeros_a_palabras(texto).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.findall(r"[a-zñ]+", t)


def parecido(esperado: str, oido: str) -> float:
    """0–1: qué tanto lo que se oye coincide con el guion (palabra por palabra)."""
    import difflib
    a, b = _normal(esperado), _normal(oido)
    return difflib.SequenceMatcher(None, a, b).ratio() if a else 1.0


def hueco_mas_largo(wav, sr: int) -> float:
    """El silencio más largo DENTRO del pedazo (segundos): uno largo suena a que se trabó."""
    import torch
    x = wav.abs().squeeze(0)
    ventana = int(sr * 0.05)
    if x.numel() < ventana * 2:
        return 0.0
    energia = x[: x.numel() // ventana * ventana].reshape(-1, ventana).mean(dim=1)
    callado = (energia < max(float(energia.max()) * 0.03, 1e-4)).int().tolist()
    largo = actual = 0
    for c in callado:
        actual = actual + 1 if c else 0
        largo = max(largo, actual)
    return largo * 0.05


class Oido:
    """🎧 El «oído» que revisa cada pedazo: Whisper (en tu tarjeta) transcribe lo narrado y se compara con el guion.
    Si no se pudo cargar, se revisa solo ritmo y silencios."""

    def __init__(self, torch):
        self.asr = None
        try:
            from transformers import pipeline
            print("ETAPA Preparando el oído que revisa tu voz (la primera vez lo baja: ~1.6 GB)", flush=True)
            self.asr = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo",
                                dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                                device=0 if torch.cuda.is_available() else -1)
        except Exception as exc:  # noqa: BLE001
            print(f"ETAPA Sin oído para revisar ({type(exc).__name__}): reviso solo ritmo y silencios", flush=True)

    def calificar(self, frase: str, wav, sr: int) -> dict:
        dur = wav.shape[-1] / sr
        palabras = len(_normal(frase)) or 1
        r = {"ritmo": round(palabras / max(dur, 0.1), 2), "hueco": round(hueco_mas_largo(wav, sr), 2), "parecido": None}
        if self.asr:
            try:
                oido = self.asr({"raw": wav.squeeze(0).numpy(), "sampling_rate": sr},
                                generate_kwargs={"language": "spanish", "task": "transcribe"})["text"]
                r["parecido"], r["oido"] = round(parecido(frase, oido), 3), oido[:300]
            except Exception as exc:  # noqa: BLE001
                print(f"Error del oído: {exc}"[:200], flush=True)
        # puntos: lo que más pesa es que diga lo que dice el guion; luego que no se trabe ni vaya lento/acelerado
        malo_ritmo = 0 if 1.7 <= r["ritmo"] <= 4.3 else 0.3
        malo_hueco = 0 if r["hueco"] <= 0.9 else 0.3
        r["puntos"] = round((r["parecido"] if r["parecido"] is not None else 1.0) - malo_ritmo - malo_hueco, 3)
        r["bien"] = r["puntos"] >= 0.88
        return r


def guardar_wav(ruta: Path, wav, sr: int) -> None:
    """WAV de 16 bits con lo que trae Python (sin depender de la versión de torchaudio)."""
    import wave
    datos = (wav.squeeze(0).clamp(-1, 1) * 32767).to(dtype=__import__("torch").int16).numpy().tobytes()
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(datos)


class Narrador:
    """El modelo cargado una vez, y tu voz «aprendida» una vez por muestra (no en cada frase)."""

    def __init__(self):
        import torch
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        self.torch = torch
        dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
        tarjeta = torch.cuda.get_device_name(0) if dispositivo == "cuda" else "sin tarjeta (lento)"
        print(f"ETAPA Cargando el modelo de voz en {tarjeta} (la primera vez lo baja: ~3 GB)", flush=True)
        self.modelo = ChatterboxMultilingualTTS.from_pretrained(device=dispositivo)
        self.huella = None
        self.oido = Oido(torch)

    def _preparar(self, muestra: Path, exageracion: float) -> bool:
        import hashlib
        huella = (hashlib.md5(muestra.read_bytes()).hexdigest(), exageracion)
        if huella == self.huella:
            return True
        try:
            self.modelo.prepare_conditionals(str(muestra), exaggeration=exageracion)
            self.huella = huella
            return True
        except (AttributeError, TypeError):  # versión de Chatterbox sin esa función: se pasa la muestra en cada frase
            return False

    def narrar(self, muestra: Path, trabajos: list, salida: Path) -> None:
        torch, modelo = self.torch, self.modelo
        salida.mkdir(parents=True, exist_ok=True)
        total = sum(len(trozos(numeros_a_palabras(t["texto"]))) for t in trabajos) or 1
        hechos = 0
        informe = []
        print(f"AVANCE 0 {total}", flush=True)
        for t in trabajos:
            exa, cfg = float(t.get("exageracion", 0.5)), float(t.get("cfg", 0.5))
            lista = self._preparar(muestra, exa)
            partes = []
            for frase in trozos(numeros_a_palabras(t["texto"])):
                mejor = None
                for intento in range(INTENTOS):  # 🎧 si se oye mal (se comió palabras, se trabó), se vuelve a narrar
                    with torch.inference_mode():
                        wav = modelo.generate(frase, language_id="es", audio_prompt_path=None if lista else str(muestra),
                                              exaggeration=exa, cfg_weight=cfg, temperature=0.8 if intento == 0 else 0.7)
                    wav = recortar((wav if wav.dim() == 2 else wav.unsqueeze(0)).cpu(), modelo.sr)
                    nota = self.oido.calificar(frase, wav, modelo.sr)
                    if not mejor or nota["puntos"] > mejor[1]["puntos"]:
                        mejor = (wav, nota)
                    if nota["bien"]:
                        break
                wav, nota = mejor
                informe.append({"texto": t["nombre"], "frase": frase[:200], "intentos": intento + 1, **nota})
                if intento:
                    print(f"REHICE {t['nombre']} {intento + 1} {nota['puntos']}", flush=True)
                partes += [wav, torch.zeros(1, int(modelo.sr * PAUSA.get(frase[-1], 0.15)))]
                hechos += 1
                print(f"AVANCE {hechos} {total}", flush=True)
            if partes:
                guardar_wav(salida / f"{t['nombre']}.wav", torch.cat(partes, dim=1), modelo.sr)
        (salida / "calidad.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    if sys.argv[1:] == ["--servidor"]:
        narrador = Narrador()
        print("PRENDIDO", flush=True)
        for linea in sys.stdin:
            if not linea.strip():
                continue
            try:
                j = json.loads(linea)
                narrador.narrar(Path(j["muestra"]), j["trabajos"], Path(j["salida"]))
                print("LISTO", flush=True)
            except Exception as exc:  # noqa: BLE001 — avisa y sigue prendido para el siguiente
                print(f"FALLO {type(exc).__name__}: {str(exc)[:300]}".replace("\n", " "), flush=True)
        return
    muestra, trabajos, salida = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), Path(sys.argv[3])
    Narrador().narrar(muestra, trabajos, salida)
    print("LISTO", flush=True)


if __name__ == "__main__":
    main()
