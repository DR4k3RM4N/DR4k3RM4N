"""🕵️ Estilo documental de «¿Quién MATÓ a…?» para el kit de animación (sin Claude: lo arma el código).

Hecho con las referencias de Miguel (dic 2026, video tipo «la caída de una marca»): en vez de una foto oscura con
letras, cada frase se vuelve un TRAMO de 3 a 6 s con su propio fondo (estudio gris con luz, sala guinda, color de la
marca con su nombre repetido, o la foto completa) y encima:
  · fotos recortadas con borde blanco que entran de lado y se quedan como «protagonista» de la escena,
  · cifras gordas blancas con contorno rojo que cuentan, con su etiqueta roja («DÓLARES AL AÑO») y una gráfica que baja/sube,
  · el recorte del artículo con la cita REAL de la investigación, subrayada con marcatexto y su fuente abajo,
  · sellos de goma (QUIEBRA, CERRADO, DESPIDOS…), cinta amarilla de «NO PASAR» y cortinilla por capítulo,
  · clips REALES (comerciales viejos y noticieros de Internet Archive o pedacitos de YouTube) a pantalla completa,
    con «ARCHIVO · año» y su fuente en la esquina,
  · barridos rápidos entre tramos y la cámara empujando despacio. Sin subtítulos (como en la referencia).
Nada inventado: las cifras son las que dice la voz, las citas vienen de las fuentes y la gráfica no lleva números.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from estilo_lana import _sonido

ROJO = "#D7132A"
ANIO_RE = re.compile(r"^(?:1[89]\d\d|20[0-4]\d)$")
NUM_RE = re.compile(
    r"(\$\s?)?(\d[\d,.]*)\s*(%|por ciento|mil millones|millones|millón|mil)?\s*(?:de\s+)?"
    r"(dólares|dolares|pesos|tiendas|sucursales|empleados|trabajadores|plantas|fábricas|personas|clientes|unidades|"
    r"cámaras|productos|países|locales|restaurantes)?", re.I)
BAJA_RE = re.compile(r"\bcay|\bbaj[óoa]|perdi|despid|cerr[óoa]|quiebra|bancarrota|deuda|desplom|se hund|recort|fracas|menos de", re.I)
SUBE_RE = re.compile(r"creci|\bsubi|\bgan[óa]|vend[íi]a|lleg[óo] a|r[ée]cord|domin|l[íi]der|\babri[óo]|m[áa]s de", re.I)
SELLOS = [(re.compile(r"bancarrota|quiebra", re.I), "QUIEBRA"), (re.compile(r"\bcerr[óoa]|clausur", re.I), "CERRADO"),
          (re.compile(r"despid", re.I), "DESPIDOS"), (re.compile(r"fracas", re.I), "FRACASO"),
          (re.compile(r"\bdemand", re.I), "DEMANDA"), (re.compile(r"\bdeuda", re.I), "DEUDA")]
EDAD_RE = re.compile(r"\s*(?:años|meses|días|semanas|horas|minutos)\b", re.I)
MES_RE = re.compile(r"\s*de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)", re.I)
TACHE_RE = re.compile(r"dej[óo] de|abandon|cancel|ya no|desapareci", re.I)


def _r(x: float) -> float:
    return round(max(0.0, x), 2)


def _tam_foto(mesa: Path, archivo: str) -> tuple[int, int]:
    try:
        from PIL import Image
        with Image.open(mesa / archivo) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return (0, 0)


def _cifra(texto: str) -> dict | None:
    """La primera cifra dicha en el tramo (no años) → número para el contador + etiqueta con su unidad."""
    lista = _cifras(texto)
    return lista[0] if lista else None


def _cifras(texto: str) -> list[dict]:
    out = []
    for m in NUM_RE.finditer(texto):
        signo, crudo, escala, unidad = m.group(1) or "", m.group(2).rstrip(".,"), (m.group(3) or "").lower(), (m.group(4) or "")
        if not escala and not signo and not unidad and ANIO_RE.match(crudo):
            continue  # es un año, va aparte
        if MES_RE.match(texto[m.end(2):]) or (not signo and not escala and EDAD_RE.match(texto[m.end(2):])):
            continue  # «19 de enero» es una fecha y «25 años» una edad: no son cifras gigantes
        try:
            valor = float(crudo.replace(",", ""))
        except ValueError:
            continue
        if valor == 0 or (not escala and not signo and not unidad and valor < 3):
            continue  # «2 veces», «1 tienda»: no vale una cifra gigante
        dec = len(crudo.split(".")[1]) if "." in crudo and "," not in crudo else 0
        sufijo = {"%": "%", "por ciento": "%", "mil millones": " MIL MILLONES", "millones": " MILLONES", "millón": " MILLÓN",
                  "mil": " MIL"}.get(escala, "")
        etiqueta = unidad.upper()
        cola = texto[m.end():m.end() + 30].lower()
        if "al año" in cola or "anual" in cola:
            etiqueta = (etiqueta + " AL AÑO").strip()
        out.append({"numero": valor, "prefijo": "$" if signo else "", "sufijo": sufijo, "decimales": min(dec, 2),
                    "etiqueta": etiqueta, "clave": crudo.split(",")[0].split(".")[0]})
    return out[:2]


def _anio(texto: str) -> str | None:
    anios = _anios(texto)
    return anios[0] if anios else None


def _anios(texto: str) -> list[str]:
    return [w for w in re.findall(r"\b\d{4}\b", texto) if ANIO_RE.match(w)]


def _resaltar(cita: str) -> str:
    """Qué pedazo de la cita se subraya: la parte con cifras o fechas; si no, la cita completa si es corta."""
    partes = [p.strip() for p in re.split(r"(?<=[,;:])\s+|\s+(?=and |but |while |which |y |pero |aunque )", cita) if p.strip()]
    if len(cita.split()) <= 14 or not partes:
        return cita.strip()
    mejor = max(partes, key=lambda p: (bool(re.search(r"\d", p)), 4 <= len(p.split()) <= 16, len(p)))
    return mejor.rstrip(",;:")


def _corta_cita(cita: str, resalta: str, maximo: int = 42) -> str:
    palabras = cita.split()
    if len(palabras) <= maximo:
        return cita
    i = len(cita[:max(0, cita.find(resalta))].split())
    ini = max(0, min(i - 8, len(palabras) - maximo))
    return ("… " if ini else "") + " ".join(palabras[ini:ini + maximo]) + (" …" if ini + maximo < len(palabras) else "")


def _momento(palabras: list, desde: int, hasta: int, clave: str, defecto: float) -> float:
    for p in palabras[desde:hasta]:
        if clave and clave in p["w"]:
            return p["t"]
    return defecto


def _tramos(palabras: list, frases: list[int], dur: float) -> list[dict]:
    """Cada frase → 1 a 3 tramos de ~3.5-6.5 s (se parte en una coma o en medio)."""
    if not frases:
        frases = [len(palabras)] if palabras else [1]
    out, ini = [], 0
    for j, nw in enumerate(frases):
        fin = min(len(palabras), ini + nw)
        t0 = 0.0 if j == 0 else (palabras[ini]["t"] if ini < len(palabras) else dur)
        t1 = palabras[fin]["t"] if fin < len(palabras) and j < len(frases) - 1 else dur
        if t1 - t0 < 0.4:
            ini = fin
            continue
        partes = max(1, min(3, math.ceil((t1 - t0) / 6.5)))
        cortes, objetivo = [ini], ini
        for k in range(1, partes):
            objetivo = ini + round((fin - ini) * k / partes)
            cerca = [i for i in range(max(ini + 2, objetivo - 3), min(fin - 2, objetivo + 4)) if re.search(r"[,;:.]$", palabras[i - 1]["w"])]
            cortes.append(min(cerca, key=lambda i: abs(i - objetivo)) if cerca else objetivo)
        cortes.append(fin)
        for k in range(partes):
            a = t0 if k == 0 else palabras[min(cortes[k], len(palabras) - 1)]["t"]
            b = t1 if k == partes - 1 else palabras[min(cortes[k + 1], len(palabras) - 1)]["t"]
            if b - a < 0.4:
                continue
            texto = " ".join(p["w"] for p in palabras[cortes[k]:cortes[k + 1]])
            out.append({"t0": a, "t1": b, "j": j, "sub": k, "w0": cortes[k], "w1": cortes[k + 1], "texto": texto})
        ini = fin
    return out or [{"t0": 0.0, "t1": dur, "j": 0, "sub": 0, "w0": 0, "w1": len(palabras), "texto": ""}]


def _palabras_parejas(e: dict, dur: float) -> list:
    """Si no llegaron los tiempos de la voz, se reparten por el largo de cada palabra."""
    ws = (e.get("narracion") or "").split()
    pesos = [len(w) + 2 for w in ws]
    total, t, out = sum(pesos) or 1, 0.15, []
    for w, p in zip(ws, pesos):
        d = (dur - 0.3) * p / total
        out.append({"w": w, "t": round(t, 3), "d": round(d * 0.9, 3)})
        t += d
    return out


def armar(mesa: Path, m: dict, borrador: dict) -> dict:
    whoosh = _sonido(mesa, "whoosh", "swoosh", "swish")
    golpe = _sonido(mesa, "golpe", "impact", "boom")
    marca = str(m.get("marca") or "").strip()
    numero = str(m.get("numero") or "").strip()
    escenas_m = m.get("escenas") or []
    n = len(borrador["escenas"])
    tam = {}

    def amplia(f: str) -> bool:  # ¿se puede usar a pantalla completa sin verse pixeleada?
        if f not in tam:
            tam[f] = _tam_foto(mesa, f)
        w, h = tam[f]
        return w >= 1000 and h and w / h >= 1.25

    for k, esc in enumerate(borrador["escenas"]):
        e = escenas_m[k] if k < len(escenas_m) else {}
        dur = float(esc["duracion"])
        palabras = esc.get("palabras") or _palabras_parejas(e, dur)
        fotos = [f for f in e.get("fotos") or [] if (mesa / f).exists()]
        heroe = fotos[0] if fotos else None
        otras = fotos[1:] or fotos
        textos = e.get("texto_pantalla") or []
        citas = e.get("citas") or []
        clips = [x for x in e.get("clips") or [] if isinstance(x, dict) and (mesa / str(x.get("archivo", ""))).exists()]  # 🎞️ reales
        capas, sfx, cuenta = [], [], {"foto": 0, "tramo": 0, "sello": -99.0, "whoosh": -99.0, "cita": set(), "clip": 0}

        def foto_sig(evitar=None):
            if not otras:
                return None
            for _ in range(len(otras)):
                f = otras[cuenta["foto"] % len(otras)]
                cuenta["foto"] += 1
                if f != evitar:
                    return f
            return otras[0]

        def fondo(t0, t1, fo, barrido):
            capas.append({"tipo": "fondo", "fondo": fo, "estilo": "barrido" if barrido else "corte", "desde": _r(t0),
                          "hasta": _r(min(dur, t1 + 0.35))})
            if barrido and whoosh and t0 - cuenta["whoosh"] > 1.4:
                sfx.append({"archivo": whoosh, "desde": _r(t0), "volumen": 0.22})
                cuenta["whoosh"] = t0

        def sello(t, t1, texto, x, y, tamano=0.6):
            if t - cuenta["sello"] < 6 or t > t1 - 0.6:
                return
            capas.append({"tipo": "sello", "estilo": "goma", "texto": texto, "x": x, "y": y, "tamano": tamano, "angulo": -9,
                          "desde": _r(t), "hasta": _r(t1)})
            if golpe:
                sfx.append({"archivo": golpe, "desde": _r(t), "volumen": 0.4})
            cuenta["sello"] = t

        # 🎬 cortinilla del capítulo (menos en el gancho): sala oscura + cinta amarilla + título
        corte_cap = 0.0
        if k and (e.get("texto") or "").strip():
            corte_cap = round(min(1.8, dur * 0.35), 2)
            capas.append({"tipo": "capitulo", "desde": 0, "hasta": corte_cap, "titulo": e["texto"].strip()[:48],
                          "texto": (f"EXPEDIENTE #{numero} · " if numero else "") + f"PARTE {k + 1:02d}",
                          "nombre": f"NO PASAR · ¿QUIÉN MATÓ A {marca.upper()}?"})
            if whoosh:
                sfx.append({"archivo": whoosh, "desde": 0, "volumen": 0.3})

        # 🎯 en el gancho, el título cae cuando la voz dice «¿quién mató a…?» (o al empezar)
        t_titulo = None
        if k == 0 and marca:
            t_titulo = next((p["t"] for p in palabras if re.match(r"mat[óo]", p["w"], re.I)), None)
            t_titulo = max(0.0, t_titulo - 0.5) if t_titulo is not None else 0.0

        tramos = _tramos(palabras, e.get("frases") or [], dur)
        tipo_previo = None
        for i, tr in enumerate(tramos):
            t0, t1, j = tr["t0"], tr["t1"], tr["j"]
            if t1 <= corte_cap + 0.3:
                continue
            t0 = max(t0, corte_cap - 0.15 if corte_cap else t0)
            texto = tr["texto"]
            primera = tr["sub"] == 0
            tp = (textos[j] if j < len(textos) else "").strip() if primera else ""
            cita = citas[j] if j < len(citas) and isinstance(citas[j], dict) and citas[j].get("texto") else None
            cifra = _cifra(texto)
            anio = _anio(texto) if primera else None
            barrido = i > 0 and t0 > corte_cap + 0.2 and (cuenta["tramo"] % 2 == 0)
            cuenta["tramo"] += 1
            entra = t0 + (0.12 if barrido else 0.05)
            # ¿cae el título del gancho en este tramo?
            if t_titulo is not None and t0 - 0.3 <= t_titulo < t1:
                fin = min(dur, max(t_titulo + 3.2, t1))
                # las cintas y el «¿QUIÉN MATÓ A» entran desde el inicio del tramo (sin fondo vacío); el nombre cae con la voz
                t_marca = max(t_titulo + 0.45, entra + 0.6)
                fondo(t0, fin, {"tipo": "marca", "texto": marca}, barrido)
                capas.append({"tipo": "cinta", "texto": f"NO PASAR · EXPEDIENTE #{numero}" if numero else "NO PASAR", "y": 0.12, "angulo": -4,
                              "tamano": 0.8, "desde": _r(entra), "hasta": _r(fin)})
                capas.append({"tipo": "cinta", "texto": "NO PASAR", "y": 0.9, "angulo": 3, "tamano": 0.8, "desde": _r(entra + 0.15), "hasta": _r(fin)})
                capas.append({"tipo": "titular", "texto": "¿QUIÉN MATÓ A", "y": 0.33, "tamano": 0.9, "desde": _r(entra + 0.3), "hasta": _r(fin)})
                capas.append({"tipo": "cifra", "texto": f"{marca.upper()}?", "y": 0.56, "tamano": min(1.25, 9 / max(4, len(marca) + 1)),
                              "desde": _r(t_marca), "hasta": _r(fin)})
                if heroe:
                    capas.append({"tipo": "recorte", "archivo": heroe, "x": 0.9, "y": 0.74, "tamano": 0.3, "angulo": 5, "lado": "derecha",
                                  "desde": _r(t_marca + 0.35), "hasta": _r(fin)})
                if golpe:
                    sfx.append({"archivo": golpe, "desde": _r(t_marca), "volumen": 0.5})
                capas.append({"tipo": "camara", "desde": _r(t0), "hasta": _r(fin), "tamano": 0.04})
                t_titulo = None
                tipo_previo = "titulo"
                continue
            if cifra:
                tipo = "cifra"
            elif anio and primera and tipo_previo != "anio":
                tipo = "anio"
            elif cita and j not in cuenta["cita"] and tipo_previo != "articulo":
                tipo = "articulo"
            elif cuenta["clip"] < len(clips) and tipo_previo != "clip" and t1 - t0 <= 5.8:  # el clip dura 6.5 s
                tipo = "clip"
            elif heroe and amplia(otras[cuenta["foto"] % len(otras)] if otras else heroe) and tipo_previo != "amplia":
                tipo = "amplia"
            else:
                tipo = "tarjetas"
            sello_txt = next((s for rx, s in SELLOS if rx.search(texto)), None)
            t_sello = next((p["t"] for p in palabras[tr["w0"]:tr["w1"]] if any(rx.search(p["w"]) for rx, _ in SELLOS)), t0 + 0.8)

            if tipo == "cifra":
                baja = bool(BAJA_RE.search(texto))
                tendencia = baja or bool(SUBE_RE.search(texto))
                fondo(t0, t1, {"tipo": "sala"} if tendencia else {"tipo": "rayos"}, barrido)
                anios = _anios(texto)
                anio_txt = (f"{anios[0]}–{anios[-1]}" if len(anios) > 1 else anios[0]) if anios else None
                cifras = _cifras(texto)
                momentos = [max(entra, _momento(palabras, tr["w0"], tr["w1"], c["clave"], entra) - 0.15) for c in cifras]
                t_num = momentos[0]
                if t_num - entra > 0.9:
                    if anio_txt:
                        capas.append({"tipo": "cifra", "texto": anio_txt, "x": 0.5, "y": 0.3, "tamano": 0.75, "desde": _r(entra), "hasta": _r(t_num)})
                    elif tp and not re.search(r"\d", tp):
                        capas.append({"tipo": "titular", "texto": tp, "x": 0.5, "y": 0.3, "tamano": 0.9, "desde": _r(entra), "hasta": _r(t_num)})
                for q, (cf, tq) in enumerate(zip(cifras, momentos)):
                    hasta_q = momentos[q + 1] if q + 1 < len(momentos) and momentos[q + 1] - tq > 1.0 else t1
                    if q and tq - momentos[q - 1] <= 1.0:
                        continue
                    largo = len(f"{cf['prefijo']}{cf['numero']:,.0f}{cf['sufijo']}") + (len(anio_txt) * 0.45 if anio_txt else 0)
                    capas.append({"tipo": "cifra", "numero": cf["numero"], "prefijo": cf["prefijo"], "sufijo": cf["sufijo"],
                                  "decimales": cf["decimales"], "etiqueta": cf["etiqueta"] or None, "titulo": anio_txt,
                                  "x": 0.5, "y": 0.3, "tamano": round(min(1.0, 10.5 / max(4, largo)), 2), "desde": _r(tq), "hasta": _r(hasta_q)})
                if tendencia:
                    capas.append({"tipo": "grafica", "estilo": "baja" if baja else "sube", "x": 0.6, "y": 0.7, "tamano": 0.85,
                                  "desde": _r(t_num + 0.2), "hasta": _r(t1)})
                if heroe:
                    capas.append({"tipo": "recorte", "archivo": heroe, "x": 0.17, "y": 0.72, "tamano": 0.4, "lado": "izquierda",
                                  "desde": _r(entra), "hasta": _r(t1)})
                if golpe and t_num - cuenta["sello"] > 2:
                    sfx.append({"archivo": golpe, "desde": _r(t_num), "volumen": 0.25})
                if sello_txt:
                    sello(t_sello, t1, sello_txt, 0.8, 0.8, 0.42)
            elif tipo == "anio":
                fondo(t0, t1, {"tipo": "marca", "texto": marca}, barrido)
                capas.append({"tipo": "cifra", "numero": float(anio), "contar": False, "x": 0.25, "y": 0.25, "tamano": 0.8,
                              "desde": _r(entra), "hasta": _r(t1)})
                f = foto_sig()
                if f:
                    capas.append({"tipo": "recorte", "archivo": f, "x": 0.69, "y": 0.56, "tamano": 0.56, "lado": "derecha",
                                  "desde": _r(entra + 0.3), "hasta": _r(t1)})
                if tp:
                    capas.append({"tipo": "etiqueta", "texto": tp[:30], "x": 0.25, "y": 0.47, "tamano": 0.8, "angulo": -3,
                                  "desde": _r(entra + 0.6), "hasta": _r(t1)})
                if sello_txt:
                    sello(t_sello, t1, sello_txt, 0.69, 0.56)
            elif tipo == "articulo":
                cuenta["cita"].add(j)
                fondo(t0, t1, {"tipo": "estudio"}, barrido)
                resalta = _resaltar(cita["texto"])
                if heroe:
                    capas.append({"tipo": "recorte", "archivo": heroe, "x": 0.2, "y": 0.58, "tamano": 0.6, "lado": "izquierda",
                                  "desde": _r(entra), "hasta": _r(t1)})
                capas.append({"tipo": "articulo", "texto": _corta_cita(cita["texto"], resalta), "resaltar": resalta,
                              "titulo": cita.get("titulo") or cita.get("fuente"), "nombre": cita.get("fuente"),
                              "x": 0.63 if heroe else 0.5, "y": 0.5, "tamano": 0.95 if heroe else 1.1, "desde": _r(entra + 0.25), "hasta": _r(t1)})
                if tp:
                    capas.append({"tipo": "etiqueta", "texto": tp[:30], "x": 0.2, "y": 0.18, "tamano": 0.75, "desde": _r(entra + 0.5), "hasta": _r(t1)})
                if sello_txt and heroe:
                    sello(t_sello, t1, sello_txt, 0.2, 0.62, 0.5)
            elif tipo == "clip":  # 🎞️ pedazo de un comercial o noticiero de verdad, a pantalla completa, con su fuente
                cl = clips[cuenta["clip"]]
                cuenta["clip"] += 1
                viejo = (cl.get("ancho") or 16) / max(1, cl.get("alto") or 9) < 1.5  # 4:3 de los 80-90: completo, con orillas borrosas
                fondo(t0, t1, {"tipo": "video", "archivo": cl["archivo"], "desde": 0, "oscurecer": 0.1,
                               **({"ajuste": "contener", "movimiento": "fijo"} if viejo else {})}, barrido)
                anio_cl = str(cl.get("anio") or "").strip()
                capas.append({"tipo": "etiqueta", "texto": "ARCHIVO" + (f" · {anio_cl}" if anio_cl else ""), "x": 0.13, "y": 0.1,
                              "tamano": 0.6, "angulo": -3, "desde": _r(entra + 0.2), "hasta": _r(t1)})
                if cl.get("fuente"):
                    capas.append({"tipo": "etiqueta", "estilo": "blanca", "texto": str(cl["fuente"])[:34], "x": 0.84, "y": 0.93,
                                  "tamano": 0.42, "angulo": 0, "desde": _r(entra + 0.4), "hasta": _r(t1)})
                if tp:
                    capas.append({"tipo": "titular", "texto": tp, "x": 0.31 if i % 2 else 0.69, "y": 0.78, "tamano": 0.85,
                                  "desde": _r(entra + 0.3), "hasta": _r(t1)})
                if sello_txt:
                    sello(t_sello, t1, sello_txt, 0.5, 0.42, 0.75)
            elif tipo == "amplia":
                f = foto_sig() if otras and amplia(otras[cuenta["foto"] % len(otras)]) else heroe
                fondo(t0, t1, {"tipo": "imagen", "archivo": f, "movimiento": ("acercar", "izquierda", "alejar", "derecha")[i % 4],
                               "oscurecer": 0.12}, barrido)
                if tp:
                    capas.append({"tipo": "titular", "texto": tp, "x": 0.31 if i % 2 else 0.69, "y": 0.8, "tamano": 0.85,
                                  "desde": _r(entra + 0.3), "hasta": _r(t1)})
                if sello_txt:
                    sello(t_sello, t1, sello_txt, 0.5, 0.42, 0.75)
            else:  # tarjetas: la protagonista y otra foto, sobre estudio o el color de la marca
                fondo(t0, t1, {"tipo": "estudio"} if i % 2 else {"tipo": "marca", "texto": marca}, barrido)
                if heroe:
                    capas.append({"tipo": "recorte", "archivo": heroe, "x": 0.27, "y": 0.58, "tamano": 0.62, "lado": "izquierda",
                                  "desde": _r(entra), "hasta": _r(t1)})
                f = foto_sig(evitar=heroe)
                if f and f != heroe and t1 - t0 > 2.2:
                    capas.append({"tipo": "recorte", "archivo": f, "x": 0.72, "y": 0.52, "tamano": 0.5, "angulo": 4,
                                  "desde": _r(entra + min(1.2, (t1 - t0) / 3)), "hasta": _r(t1)})
                    if TACHE_RE.search(texto):
                        t_x = _momento(palabras, tr["w0"], tr["w1"], next((p["w"] for p in palabras[tr["w0"]:tr["w1"]]
                                                                          if TACHE_RE.search(p["w"] + " de")), ""), t0 + 1.4)
                        capas.append({"tipo": "tachar", "x": 0.72, "y": 0.52, "tamano": 1.0, "desde": _r(max(t_x, entra + 1.3)), "hasta": _r(t1)})
                letrero = tp or ("" if heroe else (e.get("texto") or "").strip()[:40])  # sin fotos: al menos el capítulo
                if letrero:
                    capas.append({"tipo": "titular", "texto": letrero, "estilo": "rojo" if i % 2 else None, "x": 0.5,
                                  "y": 0.13 if heroe else 0.45, "tamano": 0.8 if heroe else 1.0, "desde": _r(entra + 0.2), "hasta": _r(t1)})
                if sello_txt:
                    sello(t_sello, t1, sello_txt, 0.72, 0.6, 0.55)
            capas.append({"tipo": "camara", "desde": _r(t0), "hasta": _r(t1), "tamano": 0.05,
                          "x": (-1, 0, 1, 0)[i % 4], "y": (0, -1, 0, 1)[i % 4]})
            tipo_previo = tipo

        # 🔒 cierre: CASO CERRADO
        if k == n - 1:
            t = round(max(0.5, dur - 4.5), 2)
            for c in list(capas):
                if c["tipo"] in ("titular", "etiqueta", "sello", "cifra", "articulo", "tachar", "grafica") and c.get("hasta", dur) > t:
                    if c["desde"] < t - 0.8:
                        c["hasta"] = t
                    else:
                        capas.remove(c)
            capas.append({"tipo": "cinta", "texto": f"CASO CERRADO · ¿QUIÉN MATÓ A {marca.upper()}?", "y": 0.82, "angulo": -3,
                          "tamano": 0.8, "desde": t, "hasta": dur})
            capas.append({"tipo": "sello", "estilo": "goma", "texto": "CASO CERRADO", "x": 0.5, "y": 0.42, "angulo": -8,
                          "tamano": 0.95, "desde": round(t + 0.3, 2), "hasta": dur})
            if golpe:
                sfx.append({"archivo": golpe, "desde": round(t + 0.3, 2), "volumen": 0.6})

        esc["fondo"] = {"tipo": "sala"}
        esc.update(capas=capas, sfx=sfx, transicion="corte")
    borrador.update(acento="#FFD60A", peligro=ROJO, barra=False, subtitulos={"activar": False})
    if borrador.get("musica"):
        borrador["musica"]["volumen"] = 0.06
    return borrador
