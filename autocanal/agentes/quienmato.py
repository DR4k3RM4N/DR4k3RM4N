"""🕵️ ¿Quién MATÓ a…? — la oficina nueva, hecha desde cero para que SÍ termine videos.

Un caso a la vez, en línea recta. Cada paso deja su archivo; si algo se cae (o se reinicia el servidor), se sigue
desde el último paso terminado, nunca desde cero:

  1. investigacion.json  — Claude (Sonnet, tu plan) lee las fuentes y saca hechos con cita
  2. guion.json          — Claude (Opus, tu plan) escribe el guion con la estructura del canal
  3. voz/escena_XX.mp3   — Azure (en el servidor, gratis hasta 480 mil caracteres al mes), escena por escena
  4. material.json       — fotos de la marca (Google Imágenes + Wikimedia), sin gastar Claude
  5. video.mp4           — tus compus con el kit de animación (estilo noir, con la tarjeta de video); si no hay
                           compu lista en 5 min, el servidor arma una versión sencilla con ffmpeg
  6. miniatura.jpg       — plantilla del canal (foto oscura + letras gigantes), en el servidor
  7. YouTube             — se sube en PRIVADO con su fecha de la agenda (tú lo haces público)

Nada se queda «pensando» para siempre: cada paso tiene tiempo límite, todo lo que pasa se anota en la bitácora del
caso, y si un paso falla se reintenta solo (3 veces) o con el botón «Reintentar paso».
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import claude, config
from . import expedientes_fabrica as fb

DEMO = bool(__import__("os").environ.get("AUTOCANAL_DEMO"))
CARPETA = config.BASE / "salida" / ("quienmato_demo" if DEMO else "quienmato")  # la sala puede leer de salida/
ESTADO = CARPETA / "oficina.json"
SALA_URL = config.env("SALA_URL", "http://127.0.0.1:8767").rstrip("/")
PASOS = [("investigacion", "Investigación"), ("guion", "Guion"), ("voz", "Voz"), ("material", "Fotos"),
         ("video", "Video"), ("miniatura", "Miniatura"), ("revision", "Revisión del director"), ("youtube", "YouTube (privado)")]
VOZ, VELOCIDAD = "es-MX-JorgeNeural", "+12%"
AZURE_TOPE = int(config.env("AZURE_LIMITE_MES", "480000") or 480000)
_candado = threading.RLock()
_hilo: dict = {}


# ---------------------------------------------------------------- guardar y leer
def _leer(p: Path, defecto):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defecto


def _escribir(p: Path, datos) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def estado() -> dict:
    e = _leer(ESTADO, {})
    e.setdefault("activa", True)
    e.setdefault("casos", [])       # ids en orden (el primero sin terminar es el que va)
    e.setdefault("fechas", [])      # fechas de la agenda ya ocupadas por esta oficina
    e.setdefault("azure", {})
    return e


def _guardar_estado(e: dict) -> None:
    with _candado:
        _escribir(ESTADO, e)


def carpeta(cid: str) -> Path:
    return CARPETA / cid


def caso(cid: str) -> dict:
    return _leer(carpeta(cid) / "caso.json", {})


def _poner(cid: str, **campos) -> dict:
    with _candado:
        c = caso(cid)
        c.update(campos)
        _escribir(carpeta(cid) / "caso.json", c)
        return c


def _bitacora(cid: str, texto: str) -> None:
    with _candado:
        c = caso(cid)
        c["log"] = (c.get("log") or [])[-60:] + [{"t": time.time(), "texto": texto[:300]}]
        c["mov"] = time.time()
        _escribir(carpeta(cid) / "caso.json", c)
    print(f"  · quién mató #{caso(cid).get('numero')}: {texto[:160]}", flush=True)


def _paso(cid: str, clave: str, est: str, **extra) -> None:
    with _candado:
        c = caso(cid)
        p = (c.setdefault("pasos", {})).setdefault(clave, {})
        if est == "trabajando" and p.get("estado") != "trabajando":
            p["inicio"] = time.time()
        if est in ("listo", "error"):
            p["fin"] = time.time()
        p["estado"] = est
        p.update(extra)
        c["paso"], c["mov"] = clave, time.time()
        _escribir(carpeta(cid) / "caso.json", c)


# ---------------------------------------------------------------- casos y temas
def nuevo_caso(tema: dict, numero: str | None = None, desde: Path | None = None) -> str:
    if not numero:  # el siguiente número libre, contando la oficina vieja y esta
        usados = [int(fb._siguiente_numero()) - 1] + [int(x[:3]) for x in estado()["casos"] if x[:3].isdigit()]
        numero = f"{max(usados) + 1:03d}"
    tema = {**tema, "marca": fb._marca_limpia(tema["marca"]) or tema["marca"]}  # 🧹 «Aeroméxico? No: Aero California» → Aero California
    cid = f"{numero}-{re.sub(r'[^a-z0-9]+', '-', tema['marca'].lower()).strip('-')[:30]}"
    d = carpeta(cid)
    d.mkdir(parents=True, exist_ok=True)
    if desde:  # 📦 un caso de la oficina vieja: se aprovecha su investigación y su guion (ya costaron plan)
        for n in ("investigacion.json", "guion.json"):
            if (desde / n).exists():
                shutil.copyfile(desde / n, d / n)
    _escribir(d / "caso.json", {"id": cid, "numero": cid[:3], "marca": tema["marca"], "gancho": tema.get("gancho", ""),
                                "tema_id": tema.get("id"), "creado": time.time(), "pasos": {}, "log": [], "paso": None})
    with _candado:
        e = estado()
        e["casos"].append(cid)
        _guardar_estado(e)
    _bitacora(cid, f"Nuevo caso: ¿Quién MATÓ a {tema['marca']}?" + (" (con la investigación y el guion que ya había)" if desde else ""))
    return cid


def _migrar_viejos() -> None:
    """Una vez: lo que la oficina vieja dejó a medias con guion hecho pasa aquí (y su render viejo se cancela)."""
    e = estado()
    if e.get("migrado") or DEMO:
        return
    e["migrado"] = True
    _guardar_estado(e)
    try:
        from . import expedientes as ex
        import requests
        for x in ex.lista():
            f = ex.trabajo(x["id"]).get("fabrica") or {}
            if not f or f.get("subida") == "listo":
                continue
            if f.get("render_tid"):
                try:
                    requests.post(f"{SALA_URL}/interno/cancelar/{f['render_tid']}", json={}, timeout=5)
                except requests.RequestException:
                    pass
            fab_dir = ex.carpeta(x["id"]) / "fabrica"
            if (fab_dir / "guion.json").exists() and not any(caso(c).get("marca") == f.get("marca") for c in estado()["casos"]):
                nuevo_caso({"marca": f.get("marca") or x.get("marca"), "id": f.get("tema")}, str(f.get("numero") or "")[:3] or None, fab_dir)
        old = fb.estado()
        old["activa"] = False  # la fábrica vieja ya no arranca nada
        fb._guardar_estado(old)
    except Exception as exc:  # noqa: BLE001
        print(f"  · quién mató: no pude migrar lo viejo: {exc}", flush=True)


def _limpiar_marcas() -> None:
    """Una vez: los casos y temas en fila con la marca rota («Aeroméxico? No: Aero California», caso #026) quedan con la
    marca buena (sin cambiar id ni carpeta). La miniatura se rehace sola (mini_v=0, respetando la pausa de miniaturas)
    sin la foto de la marca descartada; si el video ya se subió y no ha salido, se le corrige el título en YouTube."""
    e = estado()
    if e.get("marcas_limpias"):
        return
    e["marcas_limpias"] = True
    _guardar_estado(e)
    try:
        for cid in e["casos"]:
            c = caso(cid)
            vieja = c.get("marca") or ""
            nueva = fb._marca_limpia(vieja)
            if not c or not nueva or nueva == vieja:
                continue
            gancho = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", " ", c.get("gancho") or "")).strip()
            c = _poner(cid, marca=nueva, gancho=gancho, marca_descartada=fb._marca_descartada(vieja), mini_v=0)
            _bitacora(cid, f"🧹 La marca era «{vieja}»: queda «{nueva}» (la miniatura se rehace)")
            if c.get("url") and _sin_publicar(c) and not DEMO and "demo-" not in c["url"]:
                try:
                    from . import youtube
                    titulo = (_canal().get("plantilla") or "¿Quién MATÓ a [Marca]?").replace("[Marca]", nueva)[:100]
                    youtube.editar_video(c["url"], titulo=titulo, canal=_canal().get("canal_youtube"))
                    _bitacora(cid, f"✏️ Título corregido en YouTube: {titulo}")
                except Exception as exc:  # noqa: BLE001
                    _bitacora(cid, f"⚠️ No pude corregir el título en YouTube (cámbialo a mano): {str(exc)[:160]}")
        with fb._candado:
            lista = fb.temas()
            for x in lista:
                if x.get("estado") in ("pendiente", "propuesto", "produciendo") and fb._marca_limpia(x["marca"]) not in ("", x["marca"]):
                    x["marca"] = fb._marca_limpia(x["marca"])  # el id se queda (así el caso lo sigue encontrando)
            fb._guardar_temas(lista)
    except Exception as exc:  # noqa: BLE001
        print(f"  · quién mató: no pude limpiar las marcas: {exc}", flush=True)


def _marcas_hechas() -> set[str]:
    """Las marcas que ya tienen caso aquí o que ya subió la fábrica vieja (para no hacer dos veces la misma)."""
    def limpia(m):
        return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", str(m or "")).lower())
    hechas = {limpia(caso(c).get("marca")) for c in estado()["casos"]}
    try:
        from . import expedientes as ex
        for x in ex.lista():
            f = ex.trabajo(x["id"]).get("fabrica") or {}
            if f.get("subida") == "listo":
                hechas.add(limpia(f.get("marca") or x.get("marca")))
    except Exception:  # noqa: BLE001
        pass
    return hechas - {""}


def _siguiente_tema() -> dict | None:
    hechas = _marcas_hechas()
    with fb._candado:
        lista = fb.temas()
        for x in lista:  # las ya hechas se marcan hechas (antes Kodak se produjo dos veces)
            if x["estado"] == "pendiente" and re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", x["marca"]).lower()) in hechas:
                x["estado"] = "hecho"
        t = next((x for x in lista if x["estado"] == "pendiente"), None)
        if t:
            t["estado"] = "produciendo"
            fb._guardar_temas(lista)
    return t


def _tema_hecho(c: dict, est: str = "hecho") -> None:
    with fb._candado:
        lista = fb.temas()
        for x in lista:
            if x["id"] == c.get("tema_id"):
                x["estado"] = est
        fb._guardar_temas(lista)


# ---------------------------------------------------------------- los pasos
def _plan() -> bool:
    return DEMO or fb._plan_disponible()


def paso_investigacion(cid: str, c: dict) -> None:
    if (carpeta(cid) / "investigacion.json").exists():
        return
    _bitacora(cid, "Investigando: busco y leo fuentes (Claude, tu plan)")
    inv = fb.investigar({"marca": c["marca"], "gancho": c.get("gancho", ""), "id": c.get("tema_id")})
    _escribir(carpeta(cid) / "investigacion.json", inv)
    _bitacora(cid, f"Investigación lista: {len(inv.get('hechos') or [])} hechos con cita")


def paso_guion(cid: str, c: dict) -> None:
    if (carpeta(cid) / "guion.json").exists():
        return
    inv = _leer(carpeta(cid) / "investigacion.json", {})
    siguiente = next((x["marca"] for x in fb.temas() if x["estado"] == "pendiente"), "otra marca")
    _bitacora(cid, "Escribiendo el guion (Claude Opus, tu plan)")
    from . import director
    instrucciones = director.guia("expedientes")  # 🎯 lo que el director aprendió de los videos anteriores
    if instrucciones:
        _bitacora(cid, "El director le pasó sus instrucciones a la guionista")
    g = fb.escribir_guion({"marca": c["marca"], "gancho": c.get("gancho", "")}, inv, c["numero"], siguiente, instrucciones)
    if len(g.get("escenas") or []) < 3:
        raise RuntimeError("El guion salió demasiado corto.")
    try:
        fb._arreglar_dudosas(g, inv, fb._revisar_cifras(g, inv))
    except Exception as exc:  # noqa: BLE001
        _bitacora(cid, f"No pude revisar las cifras ({exc}); sigo")
    _escribir(carpeta(cid) / "guion.json", g)
    _bitacora(cid, f"Guion listo: {len(g['escenas'])} escenas")


def _texto_escena(esc: dict) -> str:
    return " ".join(f["texto"].strip() for f in esc.get("frases") or [] if f.get("texto"))


def _duracion(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _tiempos(texto: str, dur: float) -> list[dict]:
    """Tiempo aproximado de cada palabra (por su largo) para los subtítulos y para que las capas caigan a tiempo."""
    palabras = texto.split()
    pesos = [len(w) + 2 for w in palabras]
    total, t, util = sum(pesos) or 1, 0.15, max(0.5, dur - 0.3)
    out = []
    for w, p in zip(palabras, pesos):
        d = util * p / total
        out.append({"w": w, "t": round(t, 3), "d": round(d * 0.92, 3)})
        t += d
    return out


def _azure_tts(texto: str, salida: Path) -> None:
    import urllib.error
    import urllib.request
    from xml.sax.saxutils import escape
    az = fb._azure()
    if not az:
        raise RuntimeError("Falta la clave de Azure en el servidor (AZURE_SPEECH_KEY en el .env).")
    ssml = (f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="es-MX"><voice name="{VOZ}">'
            f'<prosody rate="{VELOCIDAD}">{escape(texto)}</prosody></voice></speak>')
    url = f"https://{az['region']}.tts.speech.microsoft.com/cognitiveservices/v1"
    cab = {"Ocp-Apim-Subscription-Key": az["clave"], "Content-Type": "application/ssml+xml",
           "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3", "User-Agent": "QuienMato"}
    for intento in range(6):
        try:
            req = urllib.request.Request(url, data=ssml.encode("utf-8"), method="POST", headers=cab)
            with urllib.request.urlopen(req, timeout=120) as r:
                salida.write_bytes(r.read())
            time.sleep(3.2)  # el plan gratis aguanta ~20 por minuto
            return
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 503) and intento < 5:
                time.sleep(10 * (intento + 1))
                continue
            raise RuntimeError(f"Azure contestó {exc.code}") from exc
        except urllib.error.URLError as exc:
            if intento < 5:
                time.sleep(10)
                continue
            raise RuntimeError(f"No pude conectar con Azure ({exc})") from exc


# ---------- 🎙️ TU voz: la clona Chatterbox (licencia MIT) en tu compu con tarjeta NVIDIA ----------
MI_VOZ = CARPETA / "mi_voz"
EXT_GRABACION = (".webm", ".ogg", ".m4a", ".mp4", ".wav", ".mp3")
PRUEBA_FIJA = ("En los noventa, esta marca estaba en todas las casas de México. Nadie se imaginaba que, en menos de diez años, "
               "iba a desaparecer. ¿Qué pasó? ¿Quién la mató? Hoy te lo cuento.")


# 🎚️ las 3 versiones de la prueba (tú eliges cuál suena mejor). exageracion = energía; cfg bajo = más suelto y rápido
AJUSTES_VOZ = {  # 🔥 v3: más animadas (orden de Miguel)
    "a": {"nombre": "Natural", "exageracion": 0.6, "cfg": 0.35, "velocidad": 1.06},
    "b": {"nombre": "Fluida", "exageracion": 0.7, "cfg": 0.3, "velocidad": 1.08},
    "c": {"nombre": "Con más energía", "exageracion": 0.85, "cfg": 0.3, "velocidad": 1.1},
}
VOZ_MARCA = "miguel-v3"  # súbele cuando cambien los ajustes o la limpieza: lo narrado antes se vuelve a narrar


def _ajuste_voz() -> dict:
    v = estado().get("mi_voz") or {}
    a = AJUSTES_VOZ.get(v.get("elegida") or "b", AJUSTES_VOZ["b"])
    return {k: a[k] for k in ("exageracion", "cfg", "velocidad")}


def voz_activa() -> bool:
    return bool((estado().get("mi_voz") or {}).get("activa")) and (MI_VOZ / "muestra.wav").exists()


def _poner_mi_voz(**campos) -> dict:
    with _candado:
        e = estado()
        v = e.get("mi_voz") or {}
        v.update(campos)
        e["mi_voz"] = v
        _guardar_estado(e)
        return v


def mi_voz() -> dict:
    v = dict(estado().get("mi_voz") or {})
    v["grabada"] = (MI_VOZ / "muestra.wav").exists()
    v["versiones"] = [{"id": k, "nombre": a["nombre"]} for k, a in AJUSTES_VOZ.items() if (MI_VOZ / f"prueba_{k}.mp3").exists()]
    v["prueba"] = bool(v["versiones"]) or (MI_VOZ / "prueba.mp3").exists()
    v["activa"] = bool(v.get("activa")) and v["grabada"]
    return v


def _silencio(mp3: Path, dur: float) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", f"{dur:.2f}", "-q:a", "9", str(mp3)], check=True, timeout=60)


def guardar_grabacion(origen: Path) -> dict:
    """Tu grabación (la del navegador) → grabacion.wav completa + muestra.wav: ~15 s limpios, sin silencios largos,
    a volumen parejo (es lo que Chatterbox escucha para copiar tu voz). Luego hace solita el audio de prueba."""
    MI_VOZ.mkdir(parents=True, exist_ok=True)
    completa = MI_VOZ / "grabacion.wav"
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(origen), "-ac", "1", "-ar", "24000",
                        "-af", "highpass=f=70,loudnorm=I=-18:TP=-2", str(completa)], check=True, timeout=300)
    except subprocess.SubprocessError:
        return {"error": "No pude leer la grabación. Inténtalo otra vez (con Chrome o Edge)."}
    finally:
        origen.unlink(missing_ok=True)
    dur = _duracion(completa)
    if dur < 25:
        return {"error": f"La grabación quedó de {dur:.0f} s: lee los párrafos completos (mínimo 30 segundos)."}
    if not _hacer_muestra():
        return {"error": "Casi no se oye tu voz en la grabación: revisa que el micrófono sea el bueno y graba otra vez."}
    for f in MI_VOZ.glob("prueba*.mp3"):
        f.unlink(missing_ok=True)
    _poner_mi_voz(activa=False, error=None, grabada_en=time.time(), duracion=round(dur))
    probar_mi_voz()
    return {"ok": True, "duracion": round(dur)}


LIMPIEZA_MUESTRA = 2  # súbele si cambia cómo se limpia: la muestra se rehace sola desde tu grabación


def _hacer_muestra() -> bool:
    """🧽 De tu grabación completa → muestra.wav: sin ruido de fondo (zumbido, ventilador, calle), sin silencios
    largos, ~15 s. Lo que tenga de ruido la muestra, el clonador lo copia; por eso se limpia aquí primero."""
    completa, muestra = MI_VOZ / "grabacion.wav", MI_VOZ / "muestra.wav"
    filtro = ("highpass=f=80,lowpass=f=11000,afftdn=nr=14:nf=-32:tn=1,"
              "silenceremove=start_periods=1:start_threshold=-42dB:stop_periods=-1:stop_duration=0.5:stop_threshold=-42dB,"
              "loudnorm=I=-18:TP=-2")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "2", "-i", str(completa), "-af", filtro, "-t", "15",
                    "-ac", "1", "-ar", "24000", str(muestra)], check=True, timeout=300)
    if _duracion(muestra) < 8:
        return False
    _poner_mi_voz(limpieza=LIMPIEZA_MUESTRA)
    return True


def _limpiar_muestra_vieja() -> None:
    """Las grabaciones de antes de la limpieza: se rehace la muestra, la prueba y lo narrado con tu voz (solo una vez)."""
    v = estado().get("mi_voz") or {}
    if not (MI_VOZ / "grabacion.wav").exists() or (v.get("limpieza") or 0) >= LIMPIEZA_MUESTRA:
        return
    if not _hacer_muestra():
        return
    for cid in estado()["casos"]:
        if caso(cid).get("voz_de") == VOZ_MARCA:
            _poner(cid, voz_de="miguel-con-ruido")  # pasar_a_mi_voz lo vuelve a narrar ya limpio
    print("  · quién mató: tu muestra de voz quedó limpia; rehago la prueba", flush=True)
    probar_mi_voz()


def _texto_prueba() -> str:
    """Un pedazo de un guion de verdad (el más reciente), para oír cómo quedaría un video."""
    for cid in reversed(estado()["casos"]):
        for esc in (_leer(carpeta(cid) / "guion.json", {}).get("escenas") or [])[:1]:
            texto, out = _texto_escena(esc), ""
            for frase in re.split(r"(?<=[.!?…])\s+", texto):
                if len(out) + len(frase) > 380:
                    break
                out = f"{out} {frase}".strip()
            if len(out) > 60:
                return out
    return PRUEBA_FIJA


def probar_mi_voz(todas: bool = False) -> dict:
    """Audio de prueba: solo con la versión que elegiste (rápido) o con las 3 para comparar."""
    if not (MI_VOZ / "muestra.wav").exists():
        return {"error": "Primero graba tu voz."}
    v = estado().get("mi_voz") or {}
    if v.get("probando") and time.time() - (v.get("probando_desde") or 0) < 300:
        return {"error": "Ya estoy haciendo el audio de prueba."}
    if v.get("probando") and v.get("tid"):  # 🔁 la de antes se atoró: se cancela y va otra
        import requests
        try:
            requests.post(f"{SALA_URL}/interno/cancelar/{v['tid']}", json={}, timeout=5)
        except requests.RequestException:
            pass
    texto = _texto_prueba()
    turno = uuid.uuid4().hex[:8]
    elegida = v.get("elegida")
    versiones = AJUSTES_VOZ if todas or elegida not in AJUSTES_VOZ else {elegida: AJUSTES_VOZ[elegida]}
    _poner_mi_voz(probando=True, probando_desde=time.time(), error=None, texto_prueba=texto, avance=0, detalle="", turno=turno, tid=None)

    def mio() -> bool:
        return (estado().get("mi_voz") or {}).get("turno") == turno

    def hacer():
        try:
            if DEMO:
                for k in versiones:
                    _silencio(MI_VOZ / f"prueba_{k}.mp3", 6)
            else:
                salida = MI_VOZ / f"prueba-{turno}"
                trabajos = [{"nombre": f"prueba_{k}", "texto": texto, **{x: a[x] for x in ("exageracion", "cfg", "velocidad")}}
                            for k, a in versiones.items()]
                audios = _voz_compu(trabajos, salida, f"🎙️ Prueba de tu voz ({len(trabajos)} versión(es))",
                                    lambda txt, a: mio() and _poner_mi_voz(detalle=txt, avance=a),
                                    lambda tid: _poner_mi_voz(tid=tid))
                for nombre, f in audios.items():
                    f.replace(MI_VOZ / f"{nombre}.mp3")
                q = _resumen_calidad(salida / "calidad.json")
                if q and mio():
                    _poner_mi_voz(calidad=q, calidad_texto=_texto_calidad(q))
                shutil.rmtree(salida, ignore_errors=True)
            if mio():
                for k in AJUSTES_VOZ:  # las versiones que no se rehicieron ya son viejas
                    if k not in versiones:
                        (MI_VOZ / f"prueba_{k}.mp3").unlink(missing_ok=True)
                _poner_mi_voz(probando=False, error=None, prueba_en=time.time(), tid=None)
        except InterruptedError:
            shutil.rmtree(MI_VOZ / f"prueba-{turno}", ignore_errors=True)
        except Exception as exc:  # noqa: BLE001
            shutil.rmtree(MI_VOZ / f"prueba-{turno}", ignore_errors=True)
            if mio():
                _poner_mi_voz(probando=False, error=str(exc)[:300], tid=None)
    threading.Thread(target=hacer, daemon=True).start()
    return {"ok": True}


def _resumen_calidad(f: Path) -> dict | None:
    """🎧 Lo que oyó el revisor de tu compu: cuántos pedazos, cuántos rehizo y qué tan parecido quedó al guion."""
    datos = _leer(f, None)
    if not isinstance(datos, list) or not datos:
        return None
    par = [x["parecido"] for x in datos if isinstance(x.get("parecido"), (int, float))]
    flojos = [x for x in datos if not x.get("bien")]
    return {"pedazos": len(datos), "rehechos": sum(1 for x in datos if (x.get("intentos") or 1) > 1),
            "parecido": round(sum(par) / len(par) * 100) if par else None, "flojos": len(flojos),
            "ritmo": round(sum(x.get("ritmo") or 0 for x in datos) / len(datos), 2),
            "peores": [{"frase": x.get("frase"), "oido": x.get("oido"), "puntos": x.get("puntos")}
                       for x in sorted(flojos, key=lambda x: x.get("puntos") or 0)[:3]]}


def _texto_calidad(q: dict | None) -> str:
    if not q:
        return ""
    return (f"🎧 Revisé tu voz: {q['pedazos']} pedazos"
            + (f", se entiende {q['parecido']} % igual al guion" if q.get("parecido") is not None else "")
            + (f", rehice {q['rehechos']}" if q["rehechos"] else "")
            + (f"; ⚠️ {q['flojos']} quedaron flojos" if q["flojos"] else " ✔"))


def _voz_compu(textos: list[dict], salida: Path, etiqueta: str, avance=None, al_mandar=None, seguir=None) -> dict:
    """Manda los textos a tu compu con tarjeta NVIDIA (trabajo «voz_clon» de la sala) y espera los .mp3."""
    import requests
    if seguir and _voz_detenida():  # ⏸ la voz de un caso no se manda con la oficina o «expedientes» en pausa
        raise Esperar(f"⏸ En pausa: {_voz_detenida()}")
    if not _compus("voz_clon"):
        raise Esperar("Esperando tu compu con tarjeta NVIDIA prendida para narrar con tu voz (sigo sola en cuanto esté)")
    shutil.rmtree(salida, ignore_errors=True)
    salida.mkdir(parents=True)
    r = requests.post(f"{SALA_URL}/interno/trabajo", timeout=15, json={
        "tipo": "voz_clon", "origen": "expedientes", "categoria": "expedientes", "etiqueta": etiqueta[:80],
        "parametros": {"textos": textos}, "entradas": [str(MI_VOZ / "muestra.wav")], "salida": str(salida)}).json()
    if not r.get("id"):
        raise RuntimeError(f"La sala no aceptó la voz ({r.get('error')})")
    tid, desde = r["id"], time.time()
    mov, visto = desde, None
    if al_mandar:
        al_mandar(tid)
    while True:
        try:
            e = requests.get(f"{SALA_URL}/interno/trabajo/{tid}", timeout=8).json()
        except (requests.RequestException, ValueError):
            e = {"estado": "?"}
        est = e.get("estado")
        if est == "listo":
            audios = {x["nombre"]: salida / f"{x['nombre']}.mp3" for x in textos}
            falta = [n for n, f in audios.items() if not f.exists()]
            if falta:
                raise RuntimeError(f"La compu terminó pero no llegó el audio de {', '.join(falta)}")
            return audios
        if (e.get("paso"), e.get("avance")) != visto:
            visto, mov = (e.get("paso"), e.get("avance")), time.time()
            if avance and e.get("paso"):
                avance(f"{e.get('compu') or 'Tu compu'}: {e['paso']}", e.get("avance") or 0)
        sin_tomar = est == "en_cola" and time.time() - desde > 600
        if al_mandar and (estado().get("mi_voz") or {}).get("tid") != tid:
            raise InterruptedError("Se pidió otra prueba")
        if seguir and (not seguir() or _voz_detenida()):  # 🛑 voz apagada u oficina en pausa: se cancela y se libera la tarjeta
            try:
                requests.post(f"{SALA_URL}/interno/cancelar/{tid}", json={}, timeout=5)
            except requests.RequestException:
                pass
            raise Esperar(f"⏸ En pausa: {_voz_detenida() or 'tu voz está apagada'}")
        if est in ("error", "cancelado") or sin_tomar or time.time() - mov > 3600:
            if est not in ("error", "cancelado"):
                try:
                    requests.post(f"{SALA_URL}/interno/cancelar/{tid}", json={}, timeout=5)
                except requests.RequestException:
                    pass
            if sin_tomar:
                raise Esperar("Ninguna compu tomó la voz: espero a que tu compu con tarjeta esté libre")
            raise RuntimeError(f"La voz falló en tu compu: {e.get('error') or 'no avanzó en 1 hora'}"[:300])
        time.sleep(10)


def _voz_detenida() -> str | None:
    """Por qué la voz clonada de los casos NO debe correr ahorita (None = sí puede)."""
    if not voz_activa():
        return "tu voz está apagada"
    if estado().get("activa") is False:
        return "la oficina está apagada"
    try:
        from . import director
        d = director.estado()
        if d.get("pausa") or "expedientes" in (d.get("pausadas") or []):
            return "«¿Quién MATÓ a…?» está en pausa"
    except Exception:  # noqa: BLE001
        pass
    return None


def limpiar_disco() -> int:
    """🧹 Borra del servidor los videos que ya están en YouTube (subidos y sin fecha futura) y lo que sobra de cada caso:
    respaldos video-v1, render a medias y el audio limpio de tu narración. Se quedan guion, voz, fotos y miniatura
    (pesan poco y sirven si se reedita). Regresa los bytes liberados."""
    libre = 0

    def quitar(f: Path) -> None:
        nonlocal libre
        try:
            if f.is_dir():
                libre += sum(x.stat().st_size for x in f.rglob("*") if x.is_file())
                shutil.rmtree(f, ignore_errors=True)
            elif f.exists():
                libre += f.stat().st_size
                f.unlink()
        except OSError:
            pass

    for cid in estado()["casos"]:
        c = caso(cid)
        if not c or not c.get("url") or not c.get("hecho") or (c.get("reeditar") and not c.get("hecho")):
            continue
        if any((x or {}).get("estado") == "trabajando" for x in (c.get("pasos") or {}).values()):
            continue
        t = _hora_programada(c.get("programado"))
        if t and t - time.time() > MARGEN_REEDITAR:
            continue  # programado a futuro: se queda por si se reedita
        d = carpeta(cid)
        for nombre in ("video.mp4", "video-v1.mp4", "render-servidor", "narracion/limpia.wav"):
            quitar(d / nombre)
    if libre:
        print(f"  · quién mató: 🧹 liberé {round(libre / 1024 ** 3, 2)} GB de videos que ya están en YouTube", flush=True)
    return libre


def _limpiar_voces_huerfanas() -> int:
    """🛑 Con la voz apagada o la oficina en pausa, cancela en la sala los «voz_clon» que sigan vivos (aunque el hilo que
    los esperaba haya muerto en un reinicio) y deja en «pendiente» la voz de los casos que se quedaron en «trabajando».
    No vuelve a mandar nada: todo queda en pausa hasta que Miguel diga."""
    motivo = _voz_detenida()
    if DEMO or not motivo:
        return 0
    import requests
    v = estado().get("mi_voz") or {}
    prueba = v.get("tid") if v.get("probando") else None  # la prueba que pediste con el botón se respeta
    n = 0
    try:
        vivos = requests.get(f"{SALA_URL}/interno/trabajos", timeout=8, params={
            "tipo": "voz_clon", "origen": "expedientes", "estado": "en_cola,asignado,trabajando"}).json()["trabajos"]
        for t in vivos:
            if t.get("id") and t["id"] != prueba:
                requests.post(f"{SALA_URL}/interno/cancelar/{t['id']}", json={}, timeout=5)
                n += 1
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        if voz_activa():  # sala sin la lista nueva: solo se cancela todo si tu voz está apagada
            print(f"  · quién mató (voces huérfanas): {exc}", flush=True)
            return 0
        try:
            n = requests.post(f"{SALA_URL}/interno/cancelar_tipo/voz_clon", json={}, timeout=8).json().get("cancelados") or 0
        except (requests.RequestException, ValueError) as exc2:
            print(f"  · quién mató (voces huérfanas): {exc2}", flush=True)
            return 0
    if n:
        print(f"  · quién mató: cancelé {n} narración(es) con la voz clonada ({motivo})", flush=True)
    h = _hilo.get("trabajo")
    if not (h and h.is_alive()):  # nadie está narrando ahorita: lo que dice «trabajando» se quedó huérfano
        for cid in estado()["casos"]:
            if ((caso(cid).get("pasos") or {}).get("voz") or {}).get("estado") == "trabajando":
                _paso(cid, "voz", "pendiente", detalle=f"⏸ En pausa: {motivo}", avance=0, error=None)
                _bitacora(cid, f"⏸ La voz se quedó a medias y la paré: {motivo}")
    return n


def _guardar_voz_vieja(cid: str) -> None:
    vdir, vieja = carpeta(cid) / "voz", carpeta(cid) / "voz-v1"
    if not vdir.exists():
        return
    if vieja.exists():
        shutil.rmtree(vdir, ignore_errors=True)
    else:
        vdir.replace(vieja)


def _rehacer_con_mi_voz(cid: str) -> None:
    """Un caso que no se ha subido: voz otra vez (con la tuya) y video otra vez; fotos, guion y miniatura se quedan."""
    _guardar_voz_vieja(cid)
    f = carpeta(cid) / "video.mp4"
    if f.exists():
        f.replace(carpeta(cid) / "video-v1.mp4")
    _poner(cid, tid=None, servidor=False)
    for clave in ("voz", "video", "youtube"):
        _paso(cid, clave, "pendiente", error=None, intentos=0, detalle="")
    _bitacora(cid, "🎙️ Lo rehago con TU voz")


def pasar_a_mi_voz() -> list[str]:
    """Con tu voz prendida: lo que no se ha publicado y salió con la de Jorge se rehace con la tuya (los programados,
    con la misma fecha). Se puede llamar seguido: solo toca lo que falta."""
    if not voz_activa():
        return []
    hechos = []
    for cid in estado()["casos"]:
        c = caso(cid)
        pasos = (c or {}).get("pasos") or {}
        if (not c or c.get("saltado") or c.get("hecho") or c.get("url") or c.get("voz_de") == VOZ_MARCA
                or (pasos.get("voz") or {}).get("estado") != "listo"
                or any((p or {}).get("estado") == "trabajando" for p in pasos.values())):
            continue  # los ya subidos van por la reedición; los que no tienen voz todavía la harán con la tuya
        _rehacer_con_mi_voz(cid)
        hechos.append(f"#{c.get('numero')} {c.get('marca')}")
    hechos += [f"#{x['numero']} {x['marca']}" for x in reeditables() if marcar_reedicion(x["id"])]
    return hechos


# ---------- 🎙️ TU voz, grabada por ti: subes UN audio con todo el guion y aquí se corta por escenas ----------
MAX_ESPERANDO_GRABACION = 3  # guiones listos esperando tu audio: con estos, la oficina no empieza más
EXT_NARRACION = (".m4a", ".mp3", ".wav", ".ogg", ".webm", ".aac", ".flac", ".mp4", ".mov", ".opus")
# 🧽 limpia el ruido de fondo, recorta silencios largos (más de 0.7 s quedan en 0.35 s: más ritmo) y empareja el volumen
FILTRO_NARRACION = ("highpass=f=80,lowpass=f=12000,afftdn=nr=10:nf=-40:tn=1,"
                    "silenceremove=start_periods=1:start_threshold=-50dB:stop_periods=-1:stop_duration=0.7:"
                    "stop_threshold=-50dB:stop_silence=0.35,loudnorm=I=-16:TP=-1.5:LRA=11")
_oido_servidor: dict = {}


def voz_modo() -> str:
    """«grabo»: tú grabas la voz de cada caso; «jorge»: la voz de Azure (automática)."""
    return estado().get("voz_modo") or "jorge"


def _normalizador():
    """Las mismas reglas de números a palabras que la voz («1985» → «mil novecientos ochenta y cinco»)."""
    if "norm" not in _oido_servidor:
        import importlib.util
        spec = importlib.util.spec_from_file_location("voz_clon", config.BASE.parent / "salaedicion" / "voz_clon.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _oido_servidor["norm"] = mod._normal
    return _oido_servidor["norm"]


def _oir(wav: Path, pista: str) -> list[dict]:
    """Whisper (el del servidor, en el procesador): cada palabra con su inicio y fin."""
    import os
    from faster_whisper import WhisperModel
    if "modelo" not in _oido_servidor:
        _oido_servidor["modelo"] = WhisperModel(config.env("WHISPER_MODELO", "small") or "small", device="cpu",
                                                compute_type="int8", cpu_threads=max(2, (os.cpu_count() or 4) // 2))
    segs, _ = _oido_servidor["modelo"].transcribe(str(wav), language="es", word_timestamps=True, beam_size=2,
                                                  initial_prompt=pista[:600] or None, condition_on_previous_text=False)
    return [{"w": w.word.strip(), "t": float(w.start), "f": float(w.end)} for sg in segs for w in (sg.words or []) if w.word.strip()]


def alinear(escenas: list[str], oidas: list[dict], dur: float) -> dict:
    """Empata palabra por palabra el guion con lo que se oyó → dónde empieza cada escena y el tiempo de cada palabra."""
    import difflib
    norm = _normalizador()
    guion, gtok = [], []
    for k, txt in enumerate(escenas):
        for w in txt.split():
            toks = norm(w)
            guion.append((k, w, list(range(len(gtok), len(gtok) + len(toks)))))
            gtok += toks
    otok, dueno = [], []
    for j, w in enumerate(oidas):
        for tk in norm(w["w"]):
            otok.append(tk)
            dueno.append(j)
    mapa = {}
    for a, b, n in difflib.SequenceMatcher(None, gtok, otok, autojunk=False).get_matching_blocks():
        for i in range(n):
            mapa[a + i] = dueno[b + i]
    tiempos = []
    for _, _, idx in guion:
        js = [mapa[i] for i in idx if i in mapa]
        tiempos.append([oidas[min(js)]["t"], oidas[max(js)]["f"]] if js else None)
    i = 0  # las palabras que no se oyeron claro: se reparten entre las vecinas
    while i < len(tiempos):
        if tiempos[i] is not None:
            i += 1
            continue
        j = i
        while j < len(tiempos) and tiempos[j] is None:
            j += 1
        ini = tiempos[i - 1][1] if i else 0.0
        fin = tiempos[j][0] if j < len(tiempos) else dur
        paso = max(0.0, fin - ini) / (j - i)
        for k in range(i, j):
            tiempos[k] = [ini + paso * (k - i), ini + paso * (k - i + 1)]
        i = j
    cubierto = [0] * len(escenas)
    total = [0] * len(escenas)
    for (k, _, idx) in guion:
        total[k] += len(idx)
        cubierto[k] += sum(1 for i in idx if i in mapa)
    primero = {}
    ultimo = {}
    for n, (k, _, _) in enumerate(guion):
        primero.setdefault(k, n)
        ultimo[k] = n
    cortes = [0.0]
    for k in range(1, len(escenas)):
        if k not in primero:
            cortes.append(cortes[-1])
            continue
        ini, fin_ant = tiempos[primero[k]][0], tiempos[ultimo[k - 1]][1] if (k - 1) in ultimo else cortes[-1]
        corte = (fin_ant + ini) / 2 if ini > fin_ant else ini
        cortes.append(max(corte, cortes[-1] + 0.3))
    cortes.append(dur)
    return {"guion": guion, "tiempos": tiempos, "cortes": cortes,
            "cobertura": round(len(mapa) / max(1, len(gtok)), 3),
            "por_escena": [round(c / t, 3) if t else 1.0 for c, t in zip(cubierto, total)]}


def guardar_narracion(cid: str, origen: Path) -> dict:
    c = caso(cid)
    if not c or c.get("hecho") or not (carpeta(cid) / "guion.json").exists():
        origen.unlink(missing_ok=True)
        return {"error": "Ese caso no existe, ya se publicó o todavía no tiene guion."}
    if (c.get("narracion") or {}).get("estado") == "procesando":
        origen.unlink(missing_ok=True)
        return {"error": "Ya estoy procesando un audio de este caso."}
    _poner(cid, narracion={"estado": "procesando", "desde": time.time(), "detalle": "Limpiando tu audio"})
    threading.Thread(target=_procesar_narracion, args=(cid, origen), daemon=True).start()
    return {"ok": True}


def _procesar_narracion(cid: str, origen: Path) -> None:
    ndir = carpeta(cid) / "narracion"
    try:
        limpia = ndir / "limpia.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(origen), "-vn", "-ac", "1", "-ar", "44100",
                        "-af", FILTRO_NARRACION, str(limpia)], check=True, timeout=1800)
        dur = _duracion(limpia)
        if dur < 20:
            raise ValueError(f"Tu audio quedó de {dur:.0f} s: sube la lectura completa del guion.")
        escenas = [_texto_escena(e) for e in (_leer(carpeta(cid) / "guion.json", {}).get("escenas") or [])]
        _poner(cid, narracion={**(caso(cid).get("narracion") or {}), "detalle": f"Escuchando tu audio ({round(dur / 60, 1)} min)…"})
        oidas = [{"w": "…", "t": 0.0, "f": 0.0}] if DEMO else _oir(limpia, " ".join(escenas))
        if DEMO:  # sin Whisper: cada palabra del guion a ritmo parejo
            palabras = " ".join(escenas).split()
            paso = dur / max(1, len(palabras))
            oidas = [{"w": w, "t": i * paso, "f": (i + 0.9) * paso} for i, w in enumerate(palabras)]
        al = alinear(escenas, oidas, dur)
        flojas = [str(k + 1) for k, x in enumerate(al["por_escena"]) if x < 0.4]
        if al["cobertura"] < 0.7 or flojas:
            raise ValueError(f"Tu audio coincide {round(al['cobertura'] * 100)} % con el guion"
                             + (f" y no encontré la(s) escena(s) {', '.join(flojas)}" if flojas else "")
                             + ". ¿Es el guion de este caso? Léelo completo, en orden.")
        _guardar_voz_vieja(cid)
        vdir = carpeta(cid) / "voz"
        vdir.mkdir(parents=True, exist_ok=True)
        cortes = al["cortes"]
        for k in range(len(escenas)):
            a, b = cortes[k], cortes[k + 1]
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(limpia),
                            "-ac", "1", "-ar", "44100", "-b:a", "160k", str(vdir / f"escena_{k + 1:02d}.mp3")], check=True, timeout=600)
            pal = [{"w": w, "t": round(max(0.0, t[0] - a), 3), "d": round(max(0.05, t[1] - t[0]), 3)}
                   for (kk, w, _), t in zip(al["guion"], al["tiempos"]) if kk == k]
            _escribir(vdir / f"escena_{k + 1:02d}.palabras.json", pal)
        video = carpeta(cid) / "video.mp4"
        claves = ["voz"]
        if video.exists():  # ya tenía video con otra voz: se rehace
            video.replace(carpeta(cid) / "video-v1.mp4")
            claves += ["video", "youtube"]
            _poner(cid, tid=None, servidor=False)
        _poner(cid, voz_de="miguel-real", espera_grabacion=False, voz_jorge=False,
               narracion={"estado": "listo", "fin": time.time(), "cobertura": round(al["cobertura"] * 100),
                          "duracion": round(dur), "escenas": len(escenas)})
        for clave in claves:
            _paso(cid, clave, "pendiente", error=None, intentos=0, detalle="")
        _bitacora(cid, f"🎙️ Tu audio quedó: {round(dur / 60, 1)} min, coincide {round(al['cobertura'] * 100)} % con el guion, "
                       f"cortado en {len(escenas)} escenas (sin ruido y sin pausas largas)")
        vuelta()
    except Exception as exc:  # noqa: BLE001
        _poner(cid, narracion={"estado": "error", "fin": time.time(), "error": str(exc)[:300]})
        _bitacora(cid, f"⚠️ No pude usar tu audio: {str(exc)[:200]}")
    finally:
        origen.unlink(missing_ok=True)
        (ndir / "limpia.wav").unlink(missing_ok=True)  # ya quedó cortado por escenas; pesa mucho


def _guion_txt(cid: str) -> Path | None:
    g = _leer(carpeta(cid) / "guion.json", {})
    if not g.get("escenas"):
        return None
    c = caso(cid)
    f = carpeta(cid) / "guion.txt"
    f.write_text(f"¿Quién MATÓ a {c.get('marca')}? (#{c.get('numero')})\n\n"
                 + "\n\n".join(_texto_escena(e) for e in g["escenas"]) + "\n", encoding="utf-8")
    return f


def paso_voz(cid: str, c: dict) -> None:
    g = _leer(carpeta(cid) / "guion.json", {})
    vdir = carpeta(cid) / "voz"
    escenas = g.get("escenas") or []
    completo = all((vdir / f"escena_{i:02d}.mp3").exists() and (vdir / f"escena_{i:02d}.palabras.json").exists()
                   for i in range(1, len(escenas) + 1))
    if voz_modo() == "grabo" and not c.get("voz_jorge"):
        if completo:
            return
        _poner(cid, espera_grabacion=True)  # 🎙️ mientras, la oficina sigue con otro caso
        raise Esperar("🎙️ Esperando tu grabación: en la tarjeta «Tu voz» está el guion y el botón para subir tu audio")
    mia = voz_activa()
    if mia and c.get("voz_de") != VOZ_MARCA and vdir.exists():
        _guardar_voz_vieja(cid)  # 🎙️ lo que hubiera con la voz de Jorge se aparta: todo el video va con tu voz
    vdir.mkdir(exist_ok=True)
    if mia:
        faltan = [(i, esc) for i, esc in enumerate(escenas, 1)
                  if not ((vdir / f"escena_{i:02d}.mp3").exists() and (vdir / f"escena_{i:02d}.palabras.json").exists())]
        if faltan:
            textos = [{"nombre": f"escena_{i:02d}", "texto": _texto_escena(esc), **_ajuste_voz()} for i, esc in faltan]
            if DEMO:
                audios = {}
                for x in textos:
                    audios[x["nombre"]] = vdir / f"{x['nombre']}.mp3"
                    _silencio(audios[x["nombre"]], max(2.0, len(x["texto"].split()) / 2.7))
            else:
                audios = _voz_compu(textos, carpeta(cid) / "voz-salida", f"🎙️ #{c.get('numero')} {c.get('marca')} con tu voz",
                                    lambda txt, a: _paso(cid, "voz", "trabajando", detalle=txt, avance=a), seguir=voz_activa)
            for i, esc in faltan:
                mp3 = vdir / f"escena_{i:02d}.mp3"
                if audios[f"escena_{i:02d}"] != mp3:
                    audios[f"escena_{i:02d}"].replace(mp3)
                _escribir(vdir / f"escena_{i:02d}.palabras.json", _tiempos(_texto_escena(esc), _duracion(mp3)))
            q = None if DEMO else _resumen_calidad(carpeta(cid) / "voz-salida" / "calidad.json")
            if q:
                _escribir(vdir / "calidad.json", q)
            shutil.rmtree(carpeta(cid) / "voz-salida", ignore_errors=True)
            _bitacora(cid, f"🎙️ Narrado con TU voz ({len(faltan)} escenas)")
            if q:
                _bitacora(cid, _texto_calidad(q))
        _poner(cid, voz_de=VOZ_MARCA)
        return
    hice = False
    for i, esc in enumerate(escenas, 1):
        mp3, tiempos = vdir / f"escena_{i:02d}.mp3", vdir / f"escena_{i:02d}.palabras.json"
        if mp3.exists() and tiempos.exists():
            continue  # ♻️ ya estaba
        texto = _texto_escena(esc)
        if DEMO:
            dur = max(2.0, len(texto.split()) / 2.7)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                            "-t", f"{dur:.2f}", "-q:a", "9", str(mp3)], check=True, timeout=60)
        else:
            mes = dt.date.today().strftime("%Y-%m")
            with _candado:
                e = estado()
                uso = e["azure"] if e["azure"].get("mes") == mes else {"mes": mes, "chars": 0}
                if uso["chars"] + len(texto) > AZURE_TOPE:
                    raise RuntimeError(f"Se acabó la voz gratis de Azure este mes ({uso['chars']:,} caracteres): sigue el día 1.")
                uso["chars"] += len(texto)
                e["azure"] = uso
                _guardar_estado(e)
            _azure_tts(texto, mp3)
        _escribir(tiempos, _tiempos(texto, _duracion(mp3)))
        hice = True
        _bitacora(cid, f"Voz escena {i} de {len(escenas)} lista")
    if hice:
        _poner(cid, voz_de="jorge")


def paso_material(cid: str, c: dict) -> None:
    if (carpeta(cid) / "material.json").exists():
        return
    g = _leer(carpeta(cid) / "guion.json", {})
    _bitacora(cid, "Buscando fotos de la marca en Google (sin gastar Claude)")
    m = fb.buscar_material({"marca": c["marca"]}, g, carpeta(cid), con_stock=False)  # nada de bancos de stock
    fotos = [x for x in m.get("lista") or [] if not x.get("video") and (carpeta(cid) / x["archivo"]).exists()]
    antes = _leer(carpeta(cid) / "material-v1.json", {}).get("fotos") or []
    antes = [x for x in antes if (carpeta(cid) / x["archivo"]).exists()]
    if len(fotos) < 3 and len(antes) > len(fotos):  # 🔁 reedición: si Google no dio nada, se quedan las de antes
        _bitacora(cid, f"La búsqueda nueva dio {len(fotos)} fotos: uso las {len(antes)} de antes")
        fotos = antes
    clips = []
    if not DEMO:
        _bitacora(cid, "Buscando clips reales de la marca (Internet Archive primero; si no, pedacitos de YouTube)")
        try:
            from . import clips_archivo
            clips = clips_archivo.buscar(c["marca"], carpeta(cid), n=6)
        except Exception as exc:  # noqa: BLE001 — sin clips el video sale solo con fotos, como antes
            _bitacora(cid, f"⚠️ No pude bajar clips ({str(exc)[:120]}): va solo con fotos")
    _escribir(carpeta(cid) / "material.json", {"fotos": fotos, "clips": clips})
    _bitacora(cid, f"{len(fotos)} fotos listas" + ("" if fotos else " (el video usará fondos oscuros con texto)"))
    if clips:
        de_yt = sum(1 for x in clips if x["fuente"].startswith("YOUTUBE"))
        _bitacora(cid, f"🎞️ {len(clips)} clips reales: {len(clips) - de_yt} de Internet Archive, {de_yt} de YouTube")


# ---------- 5. el video ----------
def _fotos_por_escena(cid: str, n: int) -> list[list[str]]:
    fotos = _leer(carpeta(cid) / "material.json", {}).get("fotos") or []
    por = [[] for _ in range(n)]
    sobrantes = []
    for f in fotos:
        es = [e for e in f.get("escenas") or [] if 1 <= e <= n]
        if es:
            por[es[0] - 1].append(f["archivo"])
        else:
            sobrantes.append(f["archivo"])
    todas = [f["archivo"] for f in fotos]
    for i in range(n):  # que ninguna escena se quede sin foto (si hay fotos)
        if not por[i] and todas:
            por[i] = [todas[(i * 2) % len(todas)], todas[(i * 2 + 1) % len(todas)]]
    return por


def _clips_por_escena(cid: str, n: int) -> list[list[dict]]:
    """Los clips repartidos parejo entre las escenas (el primero, en el gancho)."""
    clips = [x for x in _leer(carpeta(cid) / "material.json", {}).get("clips") or [] if (carpeta(cid) / x["archivo"]).exists()]
    por = [[] for _ in range(n)]
    for j, x in enumerate(clips):
        if n:
            por[min(n - 1, j * n // len(clips))].append(x)
    return por


def _fuente_corta(url: str) -> str:
    """«https://www.forbes.com.mx/…» → «FORBES»; «en.wikipedia.org» → «WIKIPEDIA» (la etiqueta del recorte)."""
    dominio = re.sub(r"^www\.", "", (url.split("/") + ["", "", ""])[2].lower())
    partes = [x for x in dominio.split(".") if x not in ("com", "org", "net", "mx", "es", "gob", "edu", "co", "uk", "en", "m", "amp")]
    return (partes[0] if partes else dominio).upper()[:20]


def _citas_escena(esc: dict, hechos: dict) -> list:
    """Por cada frase, la cita REAL de su primer hecho (para el recorte de artículo subrayado del estilo noir)."""
    out = []
    for f in esc.get("frases") or []:
        h = next((hechos[x] for x in f.get("hechos") or [] if x in hechos and len(hechos[x].get("cita") or "") > 15), None)
        out.append({"texto": h["cita"].strip(), "fuente": _fuente_corta(h.get("url") or ""),
                    "titulo": (h.get("titulo_fuente") or "").strip()[:80]} if h else None)
    return out


def _manifiesto(cid: str, c: dict) -> tuple[list[str], dict]:
    """El paquete para tu compu: audios con sus tiempos, fotos, las citas de las fuentes y el guion (estilo noir)."""
    g = _leer(carpeta(cid) / "guion.json", {})
    escenas = g.get("escenas") or []
    por = _fotos_por_escena(cid, len(escenas))
    clips = _clips_por_escena(cid, len(escenas))
    hechos = {h.get("id"): h for h in _leer(carpeta(cid) / "investigacion.json", {}).get("hechos") or [] if h.get("id")}
    entradas, mapa = [], {}

    def poner(origen: Path, relativa: str) -> str:
        nombre = f"f{len(entradas):03d}_{Path(relativa).name}"
        entradas.append(str(origen))
        mapa[nombre] = relativa
        return relativa

    esc_m = []
    for i, esc in enumerate(escenas, 1):
        audio = poner(carpeta(cid) / "voz" / f"escena_{i:02d}.mp3", f"audio/escena_{i:02d}.mp3")
        poner(carpeta(cid) / "voz" / f"escena_{i:02d}.palabras.json", f"audio/escena_{i:02d}.palabras.json")
        fotos = [poner(carpeta(cid) / f, f"img/e{i:02d}_{k}{Path(f).suffix}") for k, f in enumerate(por[i - 1][:4])]
        esc_m.append({"audio": audio, "narracion": _texto_escena(esc), "momento": "gancho" if i == 1 else "cierre" if i == len(escenas) else "desarrollo",
                      "visual": "imagen", "texto": esc.get("capitulo") or esc.get("titulo", ""), "fotos": fotos,
                      "frases": [len(f["texto"].split()) for f in esc.get("frases") or []],
                      "texto_pantalla": esc.get("texto_pantalla") or [], "citas": _citas_escena(esc, hechos),
                      "clips": [{"archivo": poner(carpeta(cid) / x["archivo"], f"vid/e{i:02d}_{k}.mp4"), "fuente": x.get("fuente", ""),
                                 "anio": x.get("anio", ""), "ancho": x.get("ancho"), "alto": x.get("alto")}
                                for k, x in enumerate(clips[i - 1][:3])]})
    sfx = config.BASE / "estilo" / "sfx"
    for f in sorted(sfx.glob("*")) if sfx.exists() else []:
        poner(f, f"estilo/sfx/{f.name}")
    m = {"escenas": esc_m, "mapa": mapa, "estilo_edicion": "noir", "cerebro": "claude",  # 🧠 Claude dirige (Opus) "acento": "#FFD60A",
         "ctx": {"ficha": {"title": f"¿Quién MATÓ a {c['marca']}?"}}, "marca": c["marca"], "numero": c["numero"]}
    return entradas, m


def _compus(tipo: str = "edu_estilo") -> int:
    import requests
    try:
        return int(requests.get(f"{SALA_URL}/interno/disponible", params={"tipo": tipo}, timeout=4).json().get("compus") or 0)
    except (requests.RequestException, ValueError):
        return 0


def _compus_noir() -> int:
    return _compus("edu_estilo")


class Esperar(Exception):
    """No es una falla: falta algo que llega solo (una compu prendida, la cuota de YouTube). No cuenta como intento."""


def paso_video(cid: str, c: dict) -> None:
    import requests
    final = carpeta(cid) / "video.mp4"
    if final.exists():
        return
    salida = carpeta(cid) / "render-salida"
    tid = c.get("tid")
    reed = bool(c.get("reeditar")) and not DEMO  # 🔁 una reedición SIEMPRE en tu compu (el servidor no hace el estilo nuevo)
    if reed and not tid and not _compus_noir():
        raise Esperar("Esperando una compu prendida con el kit: la reedición no la hace el servidor (sigo sola en cuanto haya una)")
    if not tid and not c.get("servidor") and not DEMO and _compus_noir():
        entradas, m = _manifiesto(cid, c)
        shutil.rmtree(salida, ignore_errors=True)
        salida.mkdir(parents=True)
        r = requests.post(f"{SALA_URL}/interno/trabajo", timeout=15, json={
            "tipo": "edu_estilo", "origen": "expedientes", "categoria": "expedientes",
            "etiqueta": f"🕵️ #{c['numero']} ¿Quién MATÓ a {c['marca']}?"[:80],
            "parametros": {"manifiesto": m}, "entradas": entradas, "salida": str(salida)}).json()
        if not r.get("id"):
            if reed:
                raise RuntimeError(f"La sala no lo aceptó ({r.get('error')})")
            _bitacora(cid, f"La sala no lo aceptó ({r.get('error')}): lo hace el servidor")
            _poner(cid, servidor=True)
        else:
            tid = r["id"]
            _poner(cid, tid=tid, tid_desde=time.time(), tid_mov=time.time(), tid_avance=0)
            _bitacora(cid, "Mandado a la sala de edición: lo toma la primera compu libre (con la tarjeta de video)")
    if tid:  # esperar a la compu, con vigilante
        desde = c.get("tid_desde") or time.time()
        while True:
            try:
                e = requests.get(f"{SALA_URL}/interno/trabajo/{tid}", timeout=8).json()
            except (requests.RequestException, ValueError):
                e = {"estado": "?"}
            c = caso(cid)
            est = e.get("estado")
            if est == "listo":
                v = next(iter(sorted(salida.glob("*.mp4"))), None)
                if not v:
                    raise RuntimeError("La compu terminó pero no llegó el video.")
                v.replace(final)
                _bitacora(cid, f"Video listo en {e.get('compu') or 'tu compu'} ({round(final.stat().st_size / 1e6)} MB)")
                _poner(cid, tid=None)
                return
            if e.get("avance") != c.get("tid_avance") or e.get("paso") != c.get("tid_paso"):
                _poner(cid, tid_avance=e.get("avance"), tid_paso=e.get("paso"), tid_mov=time.time(), tid_compu=e.get("compu"))
                _paso(cid, "video", "trabajando", detalle=f"{e.get('compu') or 'Compu'}: {e.get('paso') or ''}", avance=e.get("avance") or 0)
            quieto = time.time() - (caso(cid).get("tid_mov") or desde)
            sin_tomar = est == "en_cola" and time.time() - desde > 300
            if est in ("error", "cancelado") or sin_tomar or quieto > 1500:
                motivo = ("ninguna compu lo tomó en 5 min" if sin_tomar else f"la compu no avanzó en 25 min" if quieto > 1500
                          else f"la compu falló: {e.get('error') or est}")
                try:
                    requests.post(f"{SALA_URL}/interno/cancelar/{tid}", json={}, timeout=5)
                except requests.RequestException:
                    pass
                if reed:
                    _poner(cid, tid=None)
                    if sin_tomar:
                        raise Esperar("Ninguna compu tomó la reedición: espero a que haya una libre")
                    raise RuntimeError(motivo[:200])
                _bitacora(cid, f"{motivo[:200]} → lo hace el servidor")
                _poner(cid, tid=None, servidor=True)
                break
            time.sleep(15)
    _render_servidor(cid)


def _fuente() -> str:
    for f in ("/usr/share/fonts/truetype/roboto/unhinted/RobotoCondensed-Bold.ttf", "/usr/share/fonts/truetype/roboto/hinted/RobotoCondensed-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if Path(f).exists():
            return f
    return ""


def _render_servidor(cid: str) -> None:
    """🖥️ Versión sencilla en el servidor (ffmpeg): por escena, fotos con movimiento lento y oscurecidas, el capítulo en
    grande al inicio y la voz. Más ligera que el kit de animación, pero nunca deja el caso sin video."""
    c = caso(cid)
    g = _leer(carpeta(cid) / "guion.json", {})
    escenas = g.get("escenas") or []
    por = _fotos_por_escena(cid, len(escenas))
    tmp = carpeta(cid) / "render-servidor"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    fuente = _fuente()
    partes = []
    for i, esc in enumerate(escenas, 1):
        _paso(cid, "video", "trabajando", detalle=f"Servidor: escena {i} de {len(escenas)}", avance=(i - 1) / max(1, len(escenas)))
        audio = carpeta(cid) / "voz" / f"escena_{i:02d}.mp3"
        dur = max(1.0, _duracion(audio))
        titulo = tmp / f"t{i}.txt"
        titulo.write_text((esc.get("capitulo") or esc.get("titulo") or "").upper()[:40], encoding="utf-8")
        texto = (f",drawtext=fontfile='{fuente}':textfile='{titulo}':fontsize=82:fontcolor=0xFFD60A:x=80:y=h-220:"
                 f"box=1:boxcolor=0x000000@0.55:boxborderw=24:enable='lt(t,3.5)'") if fuente else ""
        fotos = [carpeta(cid) / f for f in por[i - 1] if (carpeta(cid) / f).exists()][:3]
        seg = tmp / f"s{i:02d}.mp4"
        if fotos:
            cada = dur / len(fotos)
            ins, filtros = [], []
            for k, f in enumerate(fotos):
                ins += ["-loop", "1", "-t", f"{cada:.3f}", "-i", str(f)]
                filtros.append(f"[{k}:v]scale=2112:1188:force_original_aspect_ratio=increase,crop=2112:1188,"
                               f"zoompan=z='min(zoom+0.0006,1.1)':d={int(cada * 30) + 1}:s=1920x1080:fps=30,"
                               f"eq=brightness=-0.12:saturation=0.75,setsar=1[v{k}]")
            filtro = ";".join(filtros) + ";" + "".join(f"[v{k}]" for k in range(len(fotos))) + f"concat=n={len(fotos)}:v=1:a=0[base];[base]null{texto}[v]"
            cmd = ["ffmpeg", "-y", "-loglevel", "error", *ins, "-i", str(audio), "-filter_complex", filtro,
                   "-map", "[v]", "-map", f"{len(fotos)}:a"]
        else:
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x121212:s=1920x1080:r=30:d={dur:.3f}",
                   "-i", str(audio), "-filter_complex", f"[0:v]null{texto}[v]", "-map", "[v]", "-map", "1:a"]
        subprocess.run([*cmd, "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", str(seg)], check=True, capture_output=True, timeout=1800)
        partes.append(seg)
    lista = tmp / "lista.txt"
    lista.write_text("".join(f"file '{p.name}'\n" for p in partes), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-c", "copy",
                    "-movflags", "+faststart", str(carpeta(cid) / "video.mp4")], check=True, capture_output=True, timeout=900, cwd=tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    _bitacora(cid, "Video listo (hecho en el servidor)")


# ---------- 6. miniatura ----------
MINI_VERSION = 3  # 🖼️ v3: logos y fotos muy anchas/altas completas (sin recortar), foto de la marca mejor elegida, gancho sin cortar palabras
_CLAVES_FOTO = ("logo", "store", "tienda", "fachada", "storefront", "sign", "letrero", "building", "headquarters", "sucursal")
_LUGAR_FOTO = ("fachada", "storefront", "store", "tienda", "sucursal", "building", "edificio", "sign", "letrero", "headquarters",
               "avion", "aircraft", "airplane", "airliner", "plane", "boeing", "airbus", "producto", "product", "camera", "camara")
_CONECTORES = {"A", "AL", "DE", "DEL", "EN", "Y", "O", "LA", "EL", "LOS", "LAS", "SU", "SUS", "QUE", "CON", "POR", "PARA",
               "UN", "UNA", "SIN", "MÁS", "MAS"}


def _llano(t: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


def _tiene_marca(texto: str, marca: str) -> bool:
    """¿El título/descripción de la foto dice el nombre de la marca? (sin acentos; «Toys R Us» = «ToysRUs»)."""
    nombre, t = _llano(re.sub(r"\(.*?\)", "", marca)).strip(), _llano(texto)
    if not nombre:
        return False
    if nombre in t or nombre.replace(" ", "") in t.replace(" ", ""):
        return True
    primera = nombre.split()[0]
    return len(primera) >= 4 and bool(re.search(rf"\b{re.escape(primera)}\b", t))


def _mejor_foto(fotos: list, marca: str, solo_marca: bool = False) -> tuple | None:
    """De [(ruta, datos)], la que mejor dice qué marca es: su nombre + fachada/tienda/avión/producto gana; las chicas
    (menos de 600 px de ancho) pierden. Con `solo_marca`, solo las que de verdad dicen la marca (si no, None)."""
    from PIL import Image
    fotos = [(p, f) for p, f in fotos if p.exists()]
    if solo_marca:
        fotos = [(p, f) for p, f in fotos if _tiene_marca(f"{f.get('describe', '')} {f.get('titulo', '')}", marca)]
    if not fotos:
        return None

    def puntos(x):
        p, f = x
        texto = f"{f.get('describe', '')} {f.get('titulo', '')}"
        llano = _llano(f"{texto} {f.get('archivo', '')}")
        marca_ok, lugar = _tiene_marca(texto, marca), any(k in llano for k in _LUGAR_FOTO)
        try:
            ancho = Image.open(p).size[0]
        except Exception:  # noqa: BLE001
            ancho = 0
        return ((3 if marca_ok else 0) + 2 * any(k in llano for k in _CLAVES_FOTO) + (3 if marca_ok and lugar else 0)
                - (4 if ancho < 600 else 0), p.stat().st_size)
    return max(fotos, key=puntos)


def _foto_heroe(cid: str, marca: str) -> tuple | None:
    """La foto que mejor dice qué marca es (ruta, datos): fachada, tienda, logo o letrero con su nombre; si no, la más grande."""
    fotos = [(carpeta(cid) / f["archivo"], f) for f in _leer(carpeta(cid) / "material.json", {}).get("fotos") or []]
    no_es = caso(cid).get("marca_descartada")  # 🧹 #026: nada de fotos de Aeroméxico en la miniatura de Aero California
    if no_es:
        fotos = [(p, f) for p, f in fotos if _tiene_marca(f"{f.get('describe', '')} {f.get('titulo', '')}", marca)
                 or not _tiene_marca(f"{f.get('describe', '')} {f.get('titulo', '')} {f.get('archivo', '')}", no_es)]
    return _mejor_foto(fotos, marca)


def _gancho_corto(texto: str, maximo: int = 30) -> str:
    """Corta el gancho en una palabra completa (nunca a media palabra) y sin dejar colgando «EN», «DE», «Y»…"""
    salida = []
    for p in (texto or "").strip().upper().split():
        if len(" ".join(salida + [p])) > maximo:
            break
        salida.append(p)
    while salida and salida[-1].strip("¿?¡!,.;:-/") in _CONECTORES:
        salida.pop()
    return " ".join(salida).rstrip(",;:-/ ")


def _ajustar(d, texto: str, fuente: str, ancho: int, maximo: int, minimo: int, renglones: int = 2):
    """El tamaño de letra más grande con el que `texto` cabe en `ancho` (en 1 o 2 renglones)."""
    from PIL import ImageFont
    palabras = texto.split()
    for tam in range(maximo, minimo - 1, -6):
        f = ImageFont.truetype(fuente, tam) if fuente else ImageFont.load_default()
        opciones = [[texto]] + ([[" ".join(palabras[:i]), " ".join(palabras[i:])] for i in range(1, len(palabras))]
                                if len(palabras) > 1 and renglones > 1 else [])
        for lineas in opciones:
            if all(d.textlength(ln, font=f) <= ancho for ln in lineas):
                return f, lineas
    f = ImageFont.truetype(fuente, minimo) if fuente else ImageFont.load_default()
    return f, [texto]


def dibujar_miniatura(marca: str, foto: Path | None, gancho: str, numero, destino: Path, describe: str = "") -> None:
    """🖼️ El diseño del canal: franja «¿QUIÉN MATÓ A…?», la MARCA enorme en amarillo a la izquierda, su foto a la derecha
    y el gancho en franja roja. Los logos y las fotos muy anchas o muy altas van completas (sin recortar)."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
    marca = re.sub(r"\s*\(.*?\)", "", marca).strip().upper()
    lienzo = Image.new("RGB", (1280, 720), "#111111")
    if foto:
        im = Image.open(foto).convert("RGB")
        # fondo: la misma foto, borrosa y oscura, para que no queden huecos
        fondo = im.resize((1280, max(720, int(im.height * 1280 / im.width)))).crop((0, 0, 1280, 720)).filter(ImageFilter.GaussianBlur(18))
        lienzo.paste(ImageEnhance.Brightness(fondo).enhance(0.35))
        relacion = im.width / im.height
        if relacion > 1.9 or relacion < 0.8 or "logo" in _llano(f"{describe} {Path(foto).name}"):
            # logo o foto muy ancha/alta: completa en la mitad derecha (recortada se perdía el nombre, p. ej. «car»)
            caja_w, caja_h = 640 - 80, 720 - 62 - 18 - 80
            esc = min(caja_w / im.width, caja_h / im.height)
            im = im.resize((max(1, int(im.width * esc)), max(1, int(im.height * esc))))
            lienzo.paste(im, (640 + 40 + (caja_w - im.width) // 2, 62 + 40 + (caja_h - im.height) // 2))
        else:
            # la foto héroe a la derecha, bien visible (a color, apenas oscurecida)
            alto = 720
            anch = int(im.width * alto / im.height)
            if anch < 760:
                anch, alto = 760, int(im.height * 760 / im.width)
            im = ImageEnhance.Brightness(ImageEnhance.Color(im.resize((anch, alto))).enhance(0.9)).enhance(0.85)
            im = im.crop(((anch - 760) // 2, (alto - 720) // 2, (anch - 760) // 2 + 760, (alto - 720) // 2 + 720))
            mascara = Image.linear_gradient("L").rotate(90, expand=True).resize((760, 720))  # se desvanece hacia la izquierda
            mascara = mascara.point(lambda v: min(255, int(v * 2.2)))
            lienzo.paste(im, (520, 0), mascara)
    d = ImageDraw.Draw(lienzo)
    fuente = _fuente()
    chica = ImageFont.truetype(fuente, 44) if fuente else ImageFont.load_default()
    d.rectangle([0, 0, 1280, 62], fill="#E63946")
    d.text((36, 6), "¿QUIÉN MATÓ A…?", font=chica, fill="#F5F5F5")
    numero = str(numero or "").zfill(3)
    if numero.strip("0"):
        d.text((1280 - 36 - d.textlength(f"EXPEDIENTE #{numero}", font=chica), 6), f"EXPEDIENTE #{numero}", font=chica, fill="#F5F5F5")
    # la MARCA, enorme, en la mitad izquierda
    f_marca, lineas = _ajustar(d, marca, fuente, 600, 170, 70)
    alto_linea = int(f_marca.size * 1.05)
    gancho = _gancho_corto(gancho) if gancho and gancho.strip().upper() != marca else ""
    total = alto_linea * len(lineas) + (90 if gancho else 0)
    y = max(110, (720 - total) // 2 + 20)
    for ln in lineas:
        d.text((52 + 6, y + 6), ln, font=f_marca, fill="#000")
        d.text((52, y), ln, font=f_marca, fill="#FFD60A")
        y += alto_linea
    if gancho:  # una frase corta (la cifra o el gancho), completa en un renglón, en una franja roja
        f_g, (g1, *_) = _ajustar(d, gancho, fuente, 580, 58, 28, renglones=1)
        ancho_g = int(d.textlength(g1, font=f_g))
        d.rectangle([44, y + 12, 44 + ancho_g + 28, y + 12 + int(f_g.size * 1.25)], fill="#E63946")
        d.text((58, y + 14), g1, font=f_g, fill="#FFFFFF")
    d.rectangle([0, 702, 1280, 720], fill="#FFD60A")
    Path(destino).parent.mkdir(parents=True, exist_ok=True)
    lienzo.save(destino, quality=92)


def _gancho_de(g: dict, marca: str) -> str:
    """Los renglones de miniatura_a (sin el de la marca) juntos, para que la frase se entienda completa."""
    marca = re.sub(r"\s*\(.*?\)", "", marca).strip().upper()
    return " ".join(x.strip() for x in g.get("miniatura_a") or [] if x and x.strip() and x.strip().upper() != marca
                    and fb._marca_limpia(x).upper() != marca)  # 🧹 tampoco el renglón «AEROMÉXICO? NO: AERO CALIFORNIA»


def paso_miniatura(cid: str, c: dict) -> None:
    destino = carpeta(cid) / "miniatura.jpg"
    if destino.exists():
        return
    g = _leer(carpeta(cid) / "guion.json", {})
    heroe = _foto_heroe(cid, c["marca"])
    dibujar_miniatura(c["marca"], heroe[0] if heroe else None, _gancho_de(g, c["marca"]), c.get("numero"), destino,
                      describe=heroe[1].get("describe", "") if heroe else "")
    _poner(cid, mini_v=MINI_VERSION)
    _bitacora(cid, "Miniatura lista (con la marca grande)")


# ---------- 🎨 tu miniatura hecha en Gemini (tu plan Plus, sin API): prompt listo + subirla ----------
EXT_MINIATURA = (".jpg", ".jpeg", ".png", ".webp")


def prompt_gemini(cid: str) -> str:
    """El prompt que ya probaste en Gemini (Kodak), con la marca, el expediente y el gancho de este caso."""
    c = caso(cid)
    marca = re.sub(r"\s*\(.*?\)", "", c.get("marca") or "").strip()
    g = _leer(carpeta(cid) / "guion.json", {})
    gancho = _gancho_corto(_gancho_de(g, c.get("marca") or ""), 34)
    if gancho.endswith("?") and "¿" not in gancho:
        gancho = "¿" + gancho
    if gancho.endswith("!") and "¡" not in gancho:
        gancho = "¡" + gancho
    numero = str(c.get("numero") or "").zfill(3)
    return (f"Crea una miniatura de YouTube en formato horizontal 16:9 (1280x720) para un documental llamado "
            f"\"¿Quién MATÓ a {marca}?\". Estilo: documental de crimen, oscuro, cinematográfico y de alto contraste, "
            "que llame la atención en el celular.\n\nComposición:\n"
            f"- Arriba, una franja horizontal roja (#E63946) de lado a lado con el texto blanco en negritas \"¿QUIÉN MATÓ A…?\" "
            f"a la izquierda y \"EXPEDIENTE #{numero}\" a la derecha.\n"
            f"- Mitad izquierda: la palabra \"{marca.upper()}\" enorme, en letras amarillas (#FFD60A) gruesas con sombra negra."
            + (f" Debajo, una franja roja con el texto blanco \"{gancho}\"." if gancho else "") + "\n"
            f"- Mitad derecha: el producto u objeto más icónico de {marca} (el que todos reconocen), viejo y gastado, tirado "
            "en el piso de una escena del crimen, con cinta amarilla de \"NO PASAR\", luz roja y azul de patrulla y un "
            f"marcador de evidencia con el número 1. Al fondo, desenfocado, un local o edificio de {marca} abandonado.\n"
            "- Abajo, una línea delgada amarilla de lado a lado.\n"
            "- Fondo general negro y gris oscuro, con viñeta en las orillas.\n\n"
            "Todos los textos en español y escritos EXACTAMENTE así, sin faltas ni letras de más. Sin marcas de agua.")


def guardar_miniatura(cid: str, origen: Path) -> dict:
    """Tu miniatura → 1280x720 (recorte al centro si no viene en 16:9), JPG de menos de 2 MB (lo que pide YouTube).
    Reemplaza la automática (que queda de respaldo) y, si el video ya está en YouTube, se la pone."""
    from PIL import Image, ImageOps
    c = caso(cid)
    try:
        if not c:
            return {"error": "No existe ese caso."}
        try:
            im = ImageOps.exif_transpose(Image.open(origen)).convert("RGB")
        except Exception:  # noqa: BLE001
            return {"error": "No pude abrir la imagen: súbela en JPG o PNG."}
        if im.width < 640:
            return {"error": f"La imagen es muy chica ({im.width} px de ancho): bájala en tamaño completo."}
        im = ImageOps.fit(im, (1280, 720), Image.LANCZOS)
        mini, auto = carpeta(cid) / "miniatura.jpg", carpeta(cid) / "miniatura-auto.jpg"
        if mini.exists() and not c.get("mini_propia"):
            mini.replace(auto)  # la del canal queda de respaldo
        for calidad in (92, 85, 75):
            im.save(mini, quality=calidad, optimize=True)
            if mini.stat().st_size < 1_900_000:
                break
        _poner(cid, mini_propia=True, mini_v=MINI_VERSION, miniatura_puesta=None, miniatura_intento=0, miniatura_error=None)
        _bitacora(cid, "🎨 Tu miniatura (Gemini) reemplazó a la automática" + ("; la pongo en YouTube" if c.get("url") else ""))
        if c.get("url"):
            threading.Thread(target=_poner_miniatura, args=(cid,), daemon=True).start()
        return {"ok": True}
    finally:
        origen.unlink(missing_ok=True)


# ---------- 7. YouTube ----------
def _canal() -> dict:
    return next((x for x in fb.agenda.lista() if x["id"] == "quien_mato"), {})


def _capitulos(cid: str, g: dict) -> str:
    t, lineas = 0.0, []
    for i, esc in enumerate(g.get("escenas") or [], 1):
        lineas.append(f"{int(t // 60):02d}:{int(t % 60):02d} {esc.get('capitulo') or esc.get('titulo') or f'Parte {i}'}")
        t += _duracion(carpeta(cid) / "voz" / f"escena_{i:02d}.mp3")
    return "\n".join(lineas)


def _creditos(cid: str) -> str:
    cr = _leer(carpeta(cid) / "material" / "fotos" / "creditos.json", {})
    lineas = [f"- {v.get('fuente') or v.get('pagina') or k}" for k, v in list(cr.items())[:30] if isinstance(v, dict)]
    for x in _leer(carpeta(cid) / "material.json", {}).get("clips") or []:  # 🎞️ de dónde salió cada clip
        lineas.append(f"- Video: {x.get('titulo', '')[:80]} ({x.get('url', '')})")
    return "\n".join(lineas)


def paso_youtube(cid: str, c: dict) -> None:
    rd = c.get("reeditar") or {}
    if c.get("url"):
        if rd.get("borrar"):  # 🔁 quedó pendiente borrar la versión vieja
            _borrar_viejo(cid)
        return
    from . import youtube
    g = _leer(carpeta(cid) / "guion.json", {})
    canal = _canal()
    titulo = (canal.get("plantilla") or "¿Quién MATÓ a [Marca]?").replace("[Marca]", c["marca"])[:100]
    desc = (g.get("descripcion", "").strip() + "\n\n⏱️ CAPÍTULOS\n" + _capitulos(cid, g)
            + ("\n\n📷 CRÉDITOS DEL MATERIAL\n" + _creditos(cid) if _creditos(cid) else "")
            + "\n\nEste video es de análisis y opinión; no está patrocinado ni afiliado a ninguna de las marcas mencionadas. "
              "Las cifras vienen de las fuentes citadas.")[:4900]
    e = estado()
    if rd:  # 🔁 reedición: la misma fecha que ya tenía (si todavía no llega)
        t = _hora_programada(rd.get("programado"))
        fecha = ({"fecha": rd["programado"][:10], "hora": rd["programado"][11:16]}
                 if t and t - time.time() > 15 * 60 else None)
        if rd.get("programado") and not fecha:
            _bitacora(cid, "⚠️ Ya no da tiempo para su fecha: la versión nueva queda en PRIVADO sin fecha y la vieja no se toca")
    else:
        libres = [f for f in fb._fechas_libres("quien_mato") if f"{f['fecha']} {f['hora']}" not in e["fechas"]]
        fecha = libres[0] if libres else None
    publicar_en = None
    if fecha:
        from zoneinfo import ZoneInfo
        local = dt.datetime.fromisoformat(f"{fecha['fecha']}T{fecha['hora']}:00").replace(tzinfo=fb.agenda.ZONA)
        publicar_en = local.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
    if DEMO:
        vid = "demo-" + uuid.uuid4().hex[:6]
    else:
        if not canal.get("canal_youtube"):
            raise RuntimeError("Falta elegir el canal de YouTube de la serie (pestaña Canales de Expedientes).")
        _bitacora(cid, "Subiendo a YouTube en privado…")
        vid = youtube.subir(carpeta(cid) / "video.mp4", carpeta(cid) / "miniatura.jpg", titulo, desc, (g.get("etiquetas") or [])[:30],
                            sintetico=True, privacidad="private", publicar_en=publicar_en, canal=canal["canal_youtube"])
    with _candado:
        e = estado()
        if fecha and not rd:
            e["fechas"].append(f"{fecha['fecha']} {fecha['hora']}")
        _guardar_estado(e)
    _poner(cid, url=_url(vid), programado=f"{fecha['fecha']} {fecha['hora']}" if fecha else "", hecho=time.time(),
           miniatura_puesta=None)
    _bitacora(cid, f"✔ Subido en PRIVADO" + (f", se publica solo el {fecha['fecha']} a las {fecha['hora']}" if fecha else ""))
    if rd.get("url") and fecha:  # 🔁 la nueva ya está arriba con su fecha: ahora sí se borra la vieja
        _poner(cid, reeditar={**rd, "borrar": True})
        _poner_miniatura(cid)
        _borrar_viejo(cid)
        return
    _poner_miniatura(cid)


# ---------- 🔁 reeditar con el estilo nuevo lo que todavía no se publica ----------
MARGEN_REEDITAR = 6 * 3600  # si sale en menos de 6 h no da tiempo de rehacerlo: se deja como está
ESTILO_VIDEO = "documental-2026-12-claude"  # 🧠 Claude dirige la edición  # súbele cuando cambie el estilo y quieras rehacer lo que no ha salido


def _hora_programada(programado: str | None) -> float | None:
    """«2026-12-08 18:00» (hora de la agenda) → segundos; None si no hay fecha."""
    try:
        return dt.datetime.strptime(programado or "", "%Y-%m-%d %H:%M").replace(tzinfo=fb.agenda.ZONA).timestamp()
    except ValueError:
        return None


def reeditables() -> list[dict]:
    """Casos con video hecho que todavía NO se publican: sin subir, o programados con más de 6 h por delante.
    Los privados sin fecha no entran (pudiste haberlos publicado a mano en YouTube Studio)."""
    out = []
    for cid in estado()["casos"]:
        c = caso(cid)
        if not c or (c.get("reeditar") and not c.get("hecho")) or c.get("saltado") or not (carpeta(cid) / "video.mp4").exists():
            continue
        if c.get("estilo_video") == ESTILO_VIDEO and (c.get("voz_de") == VOZ_MARCA or not voz_activa()):
            continue  # ya está hecho con el estilo de hoy (y con tu voz, si está prendida)
        if any((p or {}).get("estado") == "trabajando" for p in (c.get("pasos") or {}).values()):
            continue  # está a media chamba: se reedita cuando acabe
        if c.get("url"):
            t = _hora_programada(c.get("programado"))
            if not t or t - time.time() < MARGEN_REEDITAR:
                continue
        out.append({"id": cid, "numero": c.get("numero"), "marca": c.get("marca"), "programado": c.get("programado") or ""})
    return out


def marcar_reedicion(cid: str) -> bool:
    """Vuelve a hacer fotos (Google primero) y video con el estilo de hoy; se sube con la misma fecha y se borra el viejo.
    El guion, la voz, la miniatura y la revisión se quedan como estaban (no gasta plan)."""
    if cid not in [x["id"] for x in reeditables()]:
        return False
    c = caso(cid)
    solo_voz = c.get("estilo_video") == ESTILO_VIDEO  # ya tiene el estilo de hoy: solo cambia la voz (las fotos se quedan)
    for nombre in ("video.mp4",) if solo_voz else ("video.mp4", "material.json"):  # respaldo de lo de antes
        f = carpeta(cid) / nombre
        if f.exists():
            f.replace(carpeta(cid) / f"{f.stem}-v1{f.suffix}")
    _poner(cid, reeditar={"url": c.get("url") or "", "programado": c.get("programado") or "", "desde": time.time()},
           url=None, hecho=None, tid=None, servidor=False)
    claves = ["video", "youtube"] if solo_voz else ["material", "video", "youtube"]
    if voz_activa() and c.get("voz_de") != VOZ_MARCA:  # 🎙️ y con tu voz
        _guardar_voz_vieja(cid)
        claves.append("voz")
    for clave in claves:
        _paso(cid, clave, "pendiente", error=None, intentos=0, detalle="")
    _bitacora(cid, ("🎙️ Lo rehago con TU voz" if solo_voz else "🔁 Reedición con el estilo nuevo: fotos de Google y video otra vez"
                    + (" y con TU voz" if "voz" in claves else ""))
              + (f"; se sube con la misma fecha ({c.get('programado')}) y se borra el viejo" if c.get("url") else ""))
    return True


def _marca_llave(m) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", str(m or "")).lower())


def importar_programados_viejos() -> list[str]:
    """🔁 Los videos que la oficina VIEJA dejó programados (más de 6 h por delante) pasan aquí para reeditarse con el
    estilo nuevo: se aprovechan su investigación, su guion y su miniatura (no gasta plan); se rehacen voz, fotos, clips
    y video, se sube con la MISMA fecha y se borra el viejo. Si la marca ya tiene caso aquí, no se duplica (se avisa)."""
    from . import expedientes as ex
    hechos = []
    aqui = {_marca_llave(caso(c).get("marca")): c for c in estado()["casos"]}
    for x in ex.lista():
        t = ex.trabajo(x["id"])
        f, prog = t.get("fabrica") or {}, t.get("programado") or {}
        if f.get("subida") != "listo" or not f.get("url") or f.get("reeditado_en") or not prog.get("fecha"):
            continue
        programado = f"{prog['fecha']} {prog.get('hora') or '00:00'}"
        h = _hora_programada(programado)
        if not h or h - time.time() < MARGEN_REEDITAR:
            continue
        marca = f.get("marca") or x.get("marca") or ""
        fab_dir = ex.carpeta(x["id"]) / "fabrica"
        if not marca or not (fab_dir / "guion.json").exists():
            continue
        if _marca_llave(marca) in aqui:  # ya hay un caso de esa marca en esta oficina: no se hace otro
            fb._poner(x["id"], reeditado_en="duplicado")
            _bitacora(aqui[_marca_llave(marca)], f"⚠️ La oficina vieja también tiene programado «{marca}» ({programado}, {f['url']}): "
                      "no lo dupliqué. Revisa en YouTube Studio cuál dejas.")
            continue
        num = str(f.get("numero") or "")
        cid = nuevo_caso({"marca": marca, "id": f.get("tema")}, f"{int(num):03d}" if num.isdigit() else None, fab_dir)
        mini = ex.carpeta(x["id"]) / "render" / "miniatura-A.jpg"
        if mini.exists():
            shutil.copyfile(mini, carpeta(cid) / "miniatura.jpg")
        _poner(cid, reeditar={"url": f["url"], "programado": programado, "desde": time.time(), "vieja": x["id"]})
        _bitacora(cid, f"🔁 Venía de la oficina vieja (programado {programado}): lo rehago con el estilo nuevo y clips reales, "
                  "con la misma fecha, y borro el viejo")
        fb._poner(x["id"], reeditado_en=cid)
        aqui[_marca_llave(marca)] = cid
        hechos.append(cid)
    return hechos


ORDEN_DESPROGRAMAR = "2026-12-05-quitar-fechas"  # 🗓️ Miguel: los programados de Quién mató quedan privados sin fecha
ORDEN_GRABO = "2026-12-03-miguel-graba-su-voz"  # 🎙️ Miguel graba él mismo la voz de cada caso
ORDEN_PAUSA_CLON = "2026-12-03-apagar-voz-clonada"  # 🛑 Miguel: la voz clonada es lenta; él grabará su voz
ORDEN_PRENDER = "2026-12-03-noche-voz-animada"  # 🌙 Miguel se fue a dormir: que siga sola con todo
ORDEN_REEDITAR = "2026-12-03-todo-lo-programado"  # 🔁 orden de Miguel: reeditar TODO lo programado de Quién mató (una sola vez)


def _orden_prender() -> None:
    """Una sola vez: prende la oficina y rehace la prueba de voz con los ajustes nuevos (lo demás lo hace el ciclo)."""
    e = estado()
    if DEMO or e.get("orden_prender") == ORDEN_PRENDER:
        return
    e["orden_prender"], e["activa"] = ORDEN_PRENDER, True
    _guardar_estado(e)
    print("  · quién mató: orden de Miguel → oficina prendida; todo lo programado se rehace con estilo nuevo y tu voz", flush=True)
    if (MI_VOZ / "muestra.wav").exists():
        probar_mi_voz()


def _orden_pausa_clon() -> None:
    """Una sola vez: apaga la voz clonada, cancela su prueba y pausa la oficina (no más videos hasta que Miguel diga)."""
    e = estado()
    if DEMO or e.get("orden_pausa_clon") == ORDEN_PAUSA_CLON:
        return
    v = e.get("mi_voz") or {}
    e["orden_pausa_clon"], e["activa"] = ORDEN_PAUSA_CLON, False
    e["orden_prender"] = ORDEN_PRENDER  # que la orden de anoche ya no la vuelva a prender
    e["mi_voz"] = {**v, "activa": False, "probando": False, "tid": None, "turno": None}
    _guardar_estado(e)
    if v.get("tid"):
        import requests
        try:
            requests.post(f"{SALA_URL}/interno/cancelar/{v['tid']}", json={}, timeout=5)
        except requests.RequestException:
            pass
    print("  · quién mató: orden de Miguel → voz clonada apagada y oficina en pausa", flush=True)
    _limpiar_voces_huerfanas()  # y lo que haya quedado vivo en la sala, también


def _vid(url: str) -> str:
    return (url or "").rstrip("/").rsplit("/", 1)[-1].split("=")[-1]


def _orden_desprogramar() -> None:
    """🗓️ Orden de Miguel (una vez, reintenta lo que falle cada 10 min): a TODOS los videos de ¿Quién MATÓ a…? que están
    programados y todavía no salen se les quita la fecha (quedan PRIVADOS, no se borran), también a la versión vieja de
    los que se estaban reeditando. La oficina queda en pausa hasta que él la prenda."""
    e = estado()
    o = e.get("desprogramar") or {}
    if DEMO or (o.get("orden") == ORDEN_DESPROGRAMAR and o.get("listo")):
        return
    if o.get("orden") != ORDEN_DESPROGRAMAR:
        o = {"orden": ORDEN_DESPROGRAMAR, "desde": time.time(), "hechos": []}
        e["activa"] = False
        e["desprogramar"] = o
        _guardar_estado(e)
        print("  · quién mató: orden de Miguel → quito la fecha a todo lo programado y la oficina queda en pausa", flush=True)
    from . import youtube
    from . import expedientes as ex
    canal = _canal().get("canal_youtube")
    if not canal:
        return
    nuestros = {}  # id del video → (caso, es la versión vieja de una reedición)
    for cid in estado()["casos"]:
        c = caso(cid)
        if c.get("url"):
            nuestros[_vid(c["url"])] = (cid, False)
        if (c.get("reeditar") or {}).get("url"):
            nuestros[_vid(c["reeditar"]["url"])] = (cid, True)
    try:
        for x in ex.lista():  # los de la oficina vieja (mismo canal)
            u = (ex.trabajo(x["id"]).get("fabrica") or {}).get("url") or ""
            if u:
                nuestros.setdefault(_vid(u), (None, False))
    except Exception:  # noqa: BLE001
        pass
    ahora = dt.datetime.now(dt.timezone.utc)
    errores, hechos = [], list(o.get("hechos") or [])
    for v in youtube.videos_del_canal(canal, n=300):
        try:
            cuando = dt.datetime.fromisoformat(v["programado"].replace("Z", "+00:00")) if v.get("programado") else None
        except ValueError:
            cuando = None
        es_serie = v["id"] in nuestros or re.search(r"qui[eé]n\s+mat[oó]", v.get("titulo") or "", re.I)
        if not cuando or cuando <= ahora or not es_serie:
            continue
        try:
            youtube.desprogramar(v["url"], canal=canal)
        except Exception as exc:  # noqa: BLE001
            errores.append(f"{v['titulo'][:40]}: {str(exc)[:120]}")
            continue
        hechos.append(v["id"])
        cid, vieja = nuestros.get(v["id"], (None, False))
        if cid:
            c = caso(cid)
            if vieja:  # la versión vieja de una reedición: la nueva tampoco llevará fecha
                _poner(cid, reeditar={**(c.get("reeditar") or {}), "programado": "", "desprogramado": c["reeditar"].get("programado")})
            else:
                with _candado:
                    e = estado()
                    e["fechas"] = [f for f in e["fechas"] if f != c.get("programado")]
                    _guardar_estado(e)
                _poner(cid, programado="", desprogramado=c.get("programado"))
            _bitacora(cid, f"🗓️ Le quité la fecha en YouTube{' (versión vieja)' if vieja else ''}: queda PRIVADO sin fecha")
        print(f"  · quién mató: sin fecha → {v['titulo'][:60]}", flush=True)
    for cid in estado()["casos"]:  # las reediciones a medias tampoco se suben con fecha
        rd = caso(cid).get("reeditar") or {}
        if rd.get("programado") and not caso(cid).get("hecho"):
            _poner(cid, reeditar={**rd, "programado": "", "desprogramado": rd["programado"]})
    with _candado:
        e = estado()
        e["desprogramar"] = {**(e.get("desprogramar") or {}), "hechos": hechos, "errores": errores, "revisado": time.time(),
                             "listo": not errores}
        _guardar_estado(e)
    if errores:
        print(f"  · quién mató: {len(errores)} video(s) no se pudieron desprogramar (reintento en 10 min): {errores[0]}", flush=True)


def _orden_grabo() -> None:
    e = estado()
    if e.get("orden_grabo") == ORDEN_GRABO:
        return
    e["orden_grabo"], e["voz_modo"] = ORDEN_GRABO, "grabo"
    _guardar_estado(e)


def _orden_reeditar() -> None:
    e = estado()
    if DEMO or e.get("orden_reeditar") == ORDEN_REEDITAR:
        return
    e["orden_reeditar"] = ORDEN_REEDITAR
    e["activa"] = True  # que empiece ya
    _guardar_estado(e)
    try:
        viejos = importar_programados_viejos()
        r = accion({"accion": "reeditar_no_publicados"})
        print(f"  · quién mató: orden de reeditar lo programado → {len(viejos)} de la oficina vieja, "
              f"{len(r.get('reeditar') or [])} de esta", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"  · quién mató: no pude dar la orden de reeditar: {exc}", flush=True)


def _borrar_viejo(cid: str) -> None:
    """Borra de YouTube la versión vieja SOLO si todavía no se publica. Si falla, el paso se reintenta (la nueva ya
    quedó guardada y no se vuelve a subir)."""
    c = caso(cid)
    rd = c.get("reeditar") or {}
    if not rd.get("url") or not rd.get("borrar"):
        return
    t = _hora_programada(rd.get("programado"))
    if not t or t <= time.time():
        _poner(cid, reeditar={**rd, "borrar": False})
        _bitacora(cid, "⚠️ La versión vieja ya se publicó: no la borro. Revisa en YouTube Studio cuál dejas.")
        return
    if not DEMO:
        from . import youtube
        youtube.borrar_video(rd["url"], canal=_canal().get("canal_youtube"))
    _poner(cid, reeditar={**rd, "borrar": False, "borrado": time.time()})
    _bitacora(cid, "🗑️ Borré de YouTube la versión vieja")


def _url(vid: str) -> str:
    """youtube.subir ya regresa el enlace completo; antes se guardaba doble (https://youtu.be/https://youtu.be/…)."""
    vid = str(vid or "")
    return vid[vid.rfind("https://"):] if vid.startswith("http") else f"https://youtu.be/{vid}"


def _poner_miniatura(cid: str) -> bool:
    """🖼️ Sube miniatura.jpg al video ya subido. Si falla, queda anotado y se reintenta después (no frena nada)."""
    c = caso(cid)
    mini = carpeta(cid) / "miniatura.jpg"
    if not c or not c.get("url") or c.get("miniatura_puesta"):
        return bool(c and c.get("miniatura_puesta"))
    if (c.get("mini_v") or 1) < MINI_VERSION and not c.get("mini_propia"):  # 🖼️ nunca sube el diseño viejo: se rehace antes
        try:
            mini.unlink(missing_ok=True)
            paso_miniatura(cid, c)
        except Exception as exc:  # noqa: BLE001
            _bitacora(cid, f"⚠️ No pude rehacer la miniatura: {str(exc)[:160]}")
        c = caso(cid)
    if not mini.exists():
        return False
    if DEMO or "demo-" in c["url"]:
        _poner(cid, miniatura_puesta=True, miniatura_error=None)
        return True
    if _mini_en_pausa():  # YouTube dijo «demasiadas miniaturas»: ni se intenta hasta que pase la pausa
        return False
    from . import youtube
    try:
        youtube.poner_miniatura(c["url"], mini, canal=_canal().get("canal_youtube"))
    except Exception as exc:  # noqa: BLE001
        _poner(cid, miniatura_error=str(exc)[:300], miniatura_intento=time.time())
        if _es_limite(exc):
            _pausar_miniaturas(str(exc))
        _bitacora(cid, f"⚠️ No se pudo poner la miniatura en YouTube: {str(exc)[:160]}")
        return False
    _poner(cid, miniatura_puesta=True, miniatura_error=None)
    _bitacora(cid, "🖼️ Miniatura puesta en YouTube")
    return True


def _sin_publicar(c: dict) -> bool:
    """¿Todavía no se hace público? (programado en el futuro, o ni subido)."""
    if not c.get("url"):
        return True
    try:
        return dt.datetime.strptime(c.get("programado") or "", "%Y-%m-%d %H:%M") > dt.datetime.now()
    except ValueError:
        return False


# 🛑 YouTube topa cuántas miniaturas se suben (HttpError 429 «too many thumbnails recently»): pocas por tanda, una tanda
# por hora como mucho, y si sale el 429 se corta todo y nada de miniaturas en 24 h (ni con `forzar`).
MINI_POR_VUELTA = 3
MINI_ENTRE_TANDAS = 3600
MINI_PAUSA = 24 * 3600


def _es_limite(exc) -> bool:
    """¿Es el tope de miniaturas de YouTube? (sirve con la excepción o con el texto del error guardado)."""
    status = getattr(getattr(exc, "resp", None), "status", None)
    t = str(exc or "").lower()
    return str(status) == "429" or "too many thumbnails" in t or "httperror 429" in t


def _mini_en_pausa() -> float:
    """Hasta cuándo no se suben miniaturas (0 si ya se puede)."""
    hasta = estado().get("mini_pausa_hasta") or 0
    return hasta if hasta > time.time() else 0


def _pausar_miniaturas(motivo: str) -> None:
    with _candado:
        e = estado()
        e["mini_pausa_hasta"], e["mini_pausa_motivo"] = time.time() + MINI_PAUSA, motivo[:200]
        _guardar_estado(e)
    print("  · quién mató (miniaturas): YouTube dijo «demasiadas miniaturas»; pauso 24 h", flush=True)


def _publico_vieja(f: dict) -> bool:
    """¿El video de la fábrica vieja ya es público? (su `publicar_en` en UTC ya pasó, o no tenía fecha)."""
    try:
        return dt.datetime.strptime((f.get("publicar_en") or "")[:16], "%Y-%m-%dT%H:%M") <= \
            dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    except ValueError:
        return True


def _miniatura_marca_vieja(eid: str, f: dict, marca: str) -> Path:
    """🖼️ Miniatura nueva para un caso de la fábrica vieja (la miniatura-A solo traía cifras, sin la marca), con el mismo
    diseño que paso_miniatura: render/miniatura-marca.jpg. La foto TIENE que decir la marca: primero las que ya bajó la
    fábrica; si ninguna, se buscan con el buscador del paso «Fotos». Si no hay ninguna de la marca, va sin foto."""
    from . import expedientes as ex
    base = ex.carpeta(eid)
    fab_dir = base / "fabrica"
    fotos_dir = fab_dir / "material" / "fotos"
    creditos = _leer(fotos_dir / "creditos.json", {})
    datos = {k: {"archivo": k, "titulo": v.get("titulo") or ""}
             for k, v in (creditos if isinstance(creditos, dict) else {}).items() if isinstance(v, dict)}
    manifiesto = _leer(fab_dir / "manifiesto-fotos.json", [])
    for m in manifiesto if isinstance(manifiesto, list) else []:
        if isinstance(m, dict) and m.get("nombre"):
            datos.setdefault(m["nombre"], {"archivo": m["nombre"], "titulo": m.get("titulo") or ""})["describe"] = m.get("describe") or ""
    heroe = _mejor_foto([(fotos_dir / k, v) for k, v in datos.items()], marca, solo_marca=True)
    if not heroe:
        busca = base / "render" / "mini-marca"
        m = fb.buscar_material({"marca": marca}, {"escenas": [{"titulo": "tienda"}, {"titulo": "store"}]}, busca)
        heroe = _mejor_foto([(busca / x["archivo"], x) for x in m.get("lista") or [] if not x.get("video")], marca, solo_marca=True)
    gancho = _gancho_de(_leer(fab_dir / "guion.json", {}), marca)
    for md in ([] if gancho else [fab_dir / "03-publicacion.md", base / "03-publicacion.md"]):
        try:
            r = re.search(r"^- A: (.+)$", md.read_text(encoding="utf-8"), re.M)
        except OSError:
            continue
        if r:
            gancho = _gancho_de({"miniatura_a": r.group(1).split(" / ")}, marca)
            break
    destino = base / "render" / "miniatura-marca.jpg"
    dibujar_miniatura(marca, heroe[0] if heroe else None, gancho, f.get("numero"), destino,
                      describe=f"{heroe[1].get('describe', '')} {heroe[1].get('titulo', '')}" if heroe else "")
    return destino


def _subir_vieja(eid: str, f: dict) -> tuple[bool, str]:
    from . import expedientes as ex
    from . import youtube
    mini = ex.carpeta(eid) / "render" / "miniatura-marca.jpg"
    if not mini.exists():
        fb._poner(eid, miniatura_intento=time.time(), miniatura_error="no tiene miniatura guardada")
        return False, "no tiene miniatura guardada"
    try:
        youtube.poner_miniatura(_url(f["url"]), mini, canal=_canal().get("canal_youtube"))
    except Exception as exc:  # noqa: BLE001
        fb._poner(eid, url=_url(f["url"]), miniatura_intento=time.time(), miniatura_error=str(exc)[:300])
        if _es_limite(exc):
            _pausar_miniaturas(str(exc))
        return False, str(exc)[:160]
    fb._poner(eid, url=_url(f["url"]), miniatura_puesta=True, miniatura_error=None)
    return True, ""


def _pendientes_fabrica_vieja(forzar: bool) -> list[dict]:
    """Los casos que subió la fábrica vieja (Blockbuster, Toys R Us, Forever 21, RadioShack, Kodak…) también."""
    if DEMO:
        return []
    from . import expedientes as ex
    salida = []
    for x in ex.lista():
        eid = x["id"]
        f = ex.trabajo(eid).get("fabrica") or {}
        if f.get("subida") != "listo" or not f.get("url"):
            continue
        marca = f.get("marca") or x.get("marca") or eid
        if (f.get("mini_v") or 1) < MINI_VERSION:  # 🖼️ la nueva con la marca, y se vuelve a subir aunque ya estuviera
            if time.time() - (f.get("mini_gen_intento") or 0) < 6 * 3600:
                continue
            try:
                _miniatura_marca_vieja(eid, {**f, "numero": f.get("numero") or x.get("numero")}, marca)
            except Exception as exc:  # noqa: BLE001
                fb._poner(eid, mini_gen_intento=time.time(), miniatura_error=f"no pude hacer la miniatura nueva: {str(exc)[:200]}")
                continue
            fb._poner(eid, mini_v=MINI_VERSION, miniatura_puesta=False, miniatura_intento=0)
            f = ex.trabajo(eid).get("fabrica") or {}
        if f.get("miniatura_puesta"):
            continue
        if not forzar and time.time() - (f.get("miniatura_intento") or 0) < 6 * 3600:
            continue
        salida.append({"marca": marca, "orden": (0 if _publico_vieja(f) else 1, (f.get("publicar_en") or "").replace("T", " ")[:16]),
                       "subir": lambda eid=eid, f=f: _subir_vieja(eid, f)})
    return salida


def _pendientes_casos(forzar: bool) -> list[dict]:
    salida = []
    for cid in estado()["casos"]:
        c = caso(cid)
        if not c:
            continue
        if c.get("url") and c["url"] != _url(c["url"]):
            c = _poner(cid, url=_url(c["url"]))
        mini = carpeta(cid) / "miniatura.jpg"
        # 🖼️ diseño nuevo para lo que aún no sale, también lo que todavía no se sube (p. ej. Gigante traía la v1)
        if (c.get("mini_v") or 1) < MINI_VERSION and not c.get("mini_propia") and _sin_publicar(c) and (c.get("url") or mini.exists()):
            try:
                mini.unlink(missing_ok=True)
                paso_miniatura(cid, c)
            except Exception as exc:  # noqa: BLE001
                print(f"  · quién mató (miniatura de {c.get('marca')}): {exc}", flush=True)
                continue
            c = _poner(cid, miniatura_puesta=False, miniatura_intento=0) if c.get("url") else caso(cid)
        if not c.get("url") or c.get("miniatura_puesta"):
            continue
        if not forzar and time.time() - (c.get("miniatura_intento") or 0) < 6 * 3600:
            continue
        salida.append({"marca": c["marca"], "orden": (1 if _sin_publicar(c) else 0, c.get("programado") or ""),
                       "subir": lambda cid=cid: (_poner_miniatura(cid), (caso(cid).get("miniatura_error") or "")[:160])})
    return salida


def poner_miniaturas_faltantes(forzar: bool = False) -> dict:
    """Todos los casos ya subidos sin miniatura: se la pone (y arregla los enlaces que quedaron dobles).
    Máximo 3 por tanda: primero los videos ya públicos, luego por fecha de publicación más cercana. Si YouTube dice
    429 se corta la tanda y se pausa 24 h. Sin `forzar`, una tanda por hora y a los que fallaron cada 6 h."""
    bien, mal = [], {}
    pendientes = _pendientes_casos(forzar)
    try:
        pendientes += _pendientes_fabrica_vieja(forzar)
    except Exception as exc:  # noqa: BLE001
        mal["fábrica vieja"] = str(exc)[:160]
    if not pendientes:
        return {"puestas": bien, "fallaron": mal}
    pausa = _mini_en_pausa()
    if pausa:
        mal["YouTube"] = f"tope de miniaturas de YouTube (429): sigo el {time.strftime('%d/%m %H:%M', time.localtime(pausa))}"
        return {"puestas": bien, "fallaron": mal, "pausa_hasta": pausa}
    with _candado:
        e = estado()
        if not forzar and time.time() - (e.get("mini_tanda") or 0) < MINI_ENTRE_TANDAS:
            return {"puestas": bien, "fallaron": mal}
        e["mini_tanda"] = time.time()
        _guardar_estado(e)
    for p in sorted(pendientes, key=lambda p: p["orden"])[:MINI_POR_VUELTA]:
        ok, error = p["subir"]()
        if ok:
            bien.append(p["marca"])
            continue
        mal[p["marca"]] = error
        if _es_limite(error) or _mini_en_pausa():
            break  # 🛑 YouTube ya dijo «demasiadas»: se corta la tanda completa (la pausa de 24 h ya quedó guardada)
    return {"puestas": bien, "fallaron": mal}


def paso_revision(cid: str, c: dict) -> None:
    """🔍 El director revisa el video antes de subirlo: lo técnico siempre; el contenido con su cerebro si hay plan.
    Si lo técnico salió mal, se rehace el video (una vez); lo creativo se anota para que el siguiente salga mejor."""
    if c.get("revision"):
        return
    from . import director
    g = _leer(carpeta(cid) / "guion.json", {})
    video = carpeta(cid) / "video.mp4"
    voz = sum(_duracion(p) for p in sorted((carpeta(cid) / "voz").glob("escena_*.mp3")))
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True, timeout=60)
    tecnico = {"duracion": round(_duracion(video), 1), "voz": round(voz, 1), "audio": bool(r.stdout.strip()) or DEMO,
               "mb": round(video.stat().st_size / 1e6, 1) if video.exists() else 0, "escenas": len(g.get("escenas") or []),
               "fotos": len(_leer(carpeta(cid) / "material.json", {}).get("fotos") or [])}
    if DEMO:
        tecnico["mb"] = max(tecnico["mb"], 2)
    guion = "\n\n".join(f"## {e.get('capitulo') or e.get('titulo')}\n{_texto_escena(e)}" for e in g.get("escenas") or [])
    rev = director.revisar_video("expedientes", f"¿Quién MATÓ a {c['marca']}?", guion, tecnico)
    if rev.get("rehacer") and not c.get("rehecho"):
        video.unlink(missing_ok=True)
        _poner(cid, rehecho=True, tid=None, servidor=False)
        _paso(cid, "video", "pendiente", error=None, intentos=0)
        raise RuntimeError("El director pidió rehacer el video: " + "; ".join(rev.get("problemas") or [])[:200])
    _poner(cid, revision={"nota": rev.get("nota"), "problemas": rev.get("problemas"), "aciertos": rev.get("aciertos")})
    _bitacora(cid, f"🔍 Revisión del director: nota {rev.get('nota') if rev.get('nota') is not None else 'técnica ✔'}"
                   + (f" · a mejorar: {'; '.join(rev.get('problemas') or [])[:160]}" if rev.get("problemas") else ""))


FUNCIONES = {"investigacion": paso_investigacion, "guion": paso_guion, "voz": paso_voz, "material": paso_material,
             "video": paso_video, "miniatura": paso_miniatura, "revision": paso_revision, "youtube": paso_youtube}
NECESITA_PLAN = {"investigacion", "guion"}


# ---------------------------------------------------------------- el trabajador: un caso, paso por paso
def _esperando_grabacion() -> list[str]:
    if voz_modo() != "grabo":
        return []
    return [x for x in estado()["casos"] if caso(x).get("espera_grabacion") and not caso(x).get("hecho")
            and not caso(x).get("saltado") and not caso(x).get("voz_jorge")]


def _caso_actual() -> str | None:
    espera = set(_esperando_grabacion())
    pend = [x for x in estado()["casos"] if not caso(x).get("hecho") and not caso(x).get("saltado") and x not in espera]
    reed = [x for x in pend if caso(x).get("reeditar")]
    if reed:  # 🔁 primero las reediciones, la que sale más pronto antes (para que ninguna se pase de su fecha)
        return min(reed, key=lambda x: _hora_programada((caso(x).get("reeditar") or {}).get("programado")) or 9e12)
    return pend[0] if pend else None


def _trabajar() -> None:
    """Hace los pasos del caso que va, en orden; si un paso falla se anota y se reintenta solo (3 veces)."""
    while True:
        e = estado()
        if not e["activa"]:
            return
        cid = _caso_actual()
        if not cid and len(_esperando_grabacion()) >= MAX_ESPERANDO_GRABACION:
            return  # 🎙️ ya hay guiones esperando tu audio: no empiezo más hasta que grabes
        if not cid:
            from . import director
            if not director.permitido("expedientes") or not _plan():
                return
            t = _siguiente_tema()
            if not t:
                return
            cid = nuevo_caso(t)
        c = caso(cid)
        for clave, nombre in PASOS:
            p = (c.get("pasos") or {}).get(clave) or {}
            if p.get("estado") == "listo":
                continue
            if p.get("estado") == "error" and (p.get("intentos") or 0) >= 3:
                return  # espera a que le des «Reintentar paso»
            if p.get("estado") == "error" and time.time() - (p.get("fin") or 0) < 600:
                return  # se reintenta solo en 10 min
            if clave in NECESITA_PLAN and not _plan():
                _paso(cid, clave, "esperando", detalle="Esperando a que se restablezca tu plan de Claude")
                return
            _paso(cid, clave, "trabajando", detalle=nombre)
            try:
                FUNCIONES[clave](cid, caso(cid))
                _paso(cid, clave, "listo", detalle="", error=None, intentos=0)
                if clave == "video" and not caso(cid).get("servidor"):
                    _poner(cid, estilo_video=ESTILO_VIDEO)  # hecho en tu compu con el estilo de hoy: no hace falta reeditarlo
            except Exception as exc:  # noqa: BLE001 — se anota y se reintenta
                espera = (str(exc) if isinstance(exc, Esperar) else
                          # 📈 se acabó la cuota diaria de YouTube (≈6 subidas): sigue solo cuando se renueve
                          "Se acabó la cuota de subidas de YouTube de hoy: lo subo solo cuando se renueve (sin que hagas nada)"
                          if clave == "youtube" and re.search(r"quota|cuota", str(exc), re.I) else None)
                if espera:  # no cuenta como intento: se revisa solo cada 10 min
                    if (p.get("error") or "") != espera:
                        _bitacora(cid, f"⏳ {espera}")
                    _paso(cid, clave, "error", error=espera, intentos=0)
                    return
                n = (p.get("intentos") or 0) + 1
                _paso(cid, clave, "error", error=str(exc)[:300], intentos=n)
                _bitacora(cid, f"⚠️ {nombre} falló ({n}/3): {str(exc)[:200]}")
                return
            c = caso(cid)
        _tema_hecho(caso(cid))
        _bitacora(cid, "🎉 Caso cerrado: listo y programado")


def vuelta() -> None:
    h = _hilo.get("trabajo")
    if h and h.is_alive():
        return
    _hilo["trabajo"] = threading.Thread(target=_trabajar, daemon=True)
    _hilo["trabajo"].start()


def iniciar() -> None:
    if _hilo.get("ciclo"):
        return
    CARPETA.mkdir(parents=True, exist_ok=True)

    def ciclo():
        time.sleep(15)
        try:  # 🛑 al arrancar: la voz clonada que un reinicio dejó huérfana en tu compu se cancela ya
            _hilo["voces_huerfanas"] = time.time()
            _limpiar_voces_huerfanas()
        except Exception as exc:  # noqa: BLE001
            print(f"  · quién mató (voces huérfanas): {exc}", flush=True)
        _migrar_viejos()
        _limpiar_marcas()
        _orden_pausa_clon()
        _orden_grabo()
        _orden_reeditar()
        _orden_prender()
        try:
            _limpiar_muestra_vieja()
        except Exception as exc:  # noqa: BLE001
            print(f"  · quién mató (limpiar tu voz): {exc}", flush=True)
        while True:
            if time.time() - _hilo.get("voces_huerfanas", 0) > 60:  # 🛑 voz apagada / oficina en pausa: nada vivo en la sala
                _hilo["voces_huerfanas"] = time.time()
                try:
                    _limpiar_voces_huerfanas()
                except Exception as exc:  # noqa: BLE001
                    print(f"  · quién mató (voces huérfanas): {exc}", flush=True)
            try:  # 🖼️ las miniaturas que no se subieron (se revisan cada vuelta; reintenta c/6 h las que fallan)
                poner_miniaturas_faltantes()
            except Exception as exc:  # noqa: BLE001
                print(f"  · quién mató (miniaturas): {exc}", flush=True)
            if time.time() - _hilo.get("mi_voz_revision", 0) > 600:  # 🎙️ lo que falte pasar a tu voz
                _hilo["mi_voz_revision"] = time.time()
                try:  # 🧹 que el disco del servidor no se llene con videos que ya están en YouTube
                    limpiar_disco()
                except Exception as exc:  # noqa: BLE001
                    print(f"  · quién mató (limpiar disco): {exc}", flush=True)
                try:
                    _orden_desprogramar()
                except Exception as exc:  # noqa: BLE001
                    print(f"  · quién mató (quitar fechas): {exc}", flush=True)
                try:  # (lo que quedó en la sala con la voz apagada lo cancela _limpiar_voces_huerfanas, arriba)
                    pasar_a_mi_voz()
                except Exception as exc:  # noqa: BLE001
                    print(f"  · quién mató (tu voz): {exc}", flush=True)
            try:
                vuelta()
            except Exception as exc:  # noqa: BLE001
                print(f"  · quién mató: {exc}", flush=True)
            time.sleep(30)
    _hilo["ciclo"] = threading.Thread(target=ciclo, daemon=True)
    _hilo["ciclo"].start()


# ---------------------------------------------------------------- acciones y resumen para la página
def accion(d: dict) -> dict:
    a = d.get("accion")
    cid = str(d.get("caso") or _caso_actual() or "")
    if a in ("prender", "pausar"):
        e = estado()
        e["activa"] = a == "prender"
        _guardar_estado(e)
        if a == "pausar":  # ⏸ la voz que iba en tu compu también se para (sin esperar al ciclo)
            threading.Thread(target=_limpiar_voces_huerfanas, daemon=True).start()
    elif a == "reintentar" and cid:  # vuelve a intentar el paso que falló, ya (sin esperar)
        c = caso(cid)
        for clave, _ in PASOS:
            p = (c.get("pasos") or {}).get(clave) or {}
            if p.get("estado") in ("error", "esperando"):
                _paso(cid, clave, "pendiente", error=None, intentos=0)
        _bitacora(cid, "▶ Reintentar: sigo desde el paso que iba")
    elif a == "rehacer_video" and cid:
        for n in ("video.mp4",):
            (carpeta(cid) / n).unlink(missing_ok=True)
        _poner(cid, tid=None, servidor=False)
        _paso(cid, "video", "pendiente", error=None, intentos=0)
        _bitacora(cid, "🔁 Rehago el video")
    elif a == "reeditar" and cid:
        if not marcar_reedicion(cid):
            return {"error": "Ese caso ya se publicó, sale en menos de 6 horas o no tiene video."}
    elif a == "reeditar_no_publicados":
        hechos = [x for x in reeditables() if marcar_reedicion(x["id"])]
        if not hechos:
            return {"error": "No hay videos sin publicar que dé tiempo de reeditar."}
        vuelta()
        return {"ok": True, "reeditar": [f"#{x['numero']} {x['marca']}" for x in hechos]}
    elif a == "voz_modo":
        modo = d.get("modo")
        if modo not in ("grabo", "jorge"):
            return {"error": "¿Quién narra?"}
        e = estado()
        e["voz_modo"] = modo
        _guardar_estado(e)
        if modo == "jorge":  # lo que esperaba tu audio sigue con Jorge
            for x in estado()["casos"]:
                if caso(x).get("espera_grabacion"):
                    _poner(x, espera_grabacion=False)
                    _paso(x, "voz", "pendiente", error=None, intentos=0, detalle="")
    elif a == "narrar_jorge" and cid:  # este caso, sin tu grabación: su voz de Jorge de antes o una nueva
        vieja = carpeta(cid) / "voz-v1"
        if vieja.exists() and not (carpeta(cid) / "voz").exists():
            vieja.replace(carpeta(cid) / "voz")
        _poner(cid, voz_jorge=True, espera_grabacion=False)
        _paso(cid, "voz", "pendiente", error=None, intentos=0, detalle="")
        _bitacora(cid, "🤖 Este caso va con la voz de Jorge (sin tu grabación)")
    elif a == "prompt_gemini" and cid:
        return {"ok": True, "prompt": prompt_gemini(cid)}
    elif a == "voz_prueba":
        return probar_mi_voz(todas=bool(d.get("todas")))
    elif a == "voz_usar":
        if not mi_voz()["prueba"]:
            return {"error": "Primero oye el audio de prueba."}
        elegida = str(d.get("version") or "")
        if elegida and elegida not in AJUSTES_VOZ:
            return {"error": "¿Cuál versión?"}
        antes = estado().get("mi_voz") or {}
        if antes.get("activa") and elegida and elegida != antes.get("elegida"):  # cambió de versión: rehacer con la nueva
            for cid in estado()["casos"]:
                if caso(cid).get("voz_de") == VOZ_MARCA:
                    _poner(cid, voz_de="miguel-" + str(antes.get("elegida") or "b"))
        _poner_mi_voz(activa=True, **({"elegida": elegida} if elegida else {}))
        hechos = pasar_a_mi_voz()
        vuelta()
        return {"ok": True, "rehacer": hechos}
    elif a == "voz_no_usar":
        _poner_mi_voz(activa=False)
        return {"ok": True}
    elif a == "saltar" and cid:
        c = _poner(cid, saltado=True)
        _tema_hecho(c, "saltado")
        _bitacora(cid, "⏭ Saltado por el jefe")
    else:
        return {"error": "¿Qué hago?"}
    vuelta()
    return {"ok": True}


def continuar() -> dict:
    """▶ Para la sala central y el director: reintenta lo que falló y prende la oficina."""
    e = estado()
    e["activa"] = True
    _guardar_estado(e)
    cid = _caso_actual()
    if cid:
        accion({"accion": "reintentar", "caso": cid})
    else:
        vuelta()
    return {"ok": True, "reintentos": 1 if cid else 0}


def resumen() -> dict:
    e = estado()
    casos = []
    for cid in reversed(e["casos"][-30:]):
        c = caso(cid)
        if not c:
            continue
        pasos = []
        for clave, nombre in PASOS:
            p = (c.get("pasos") or {}).get(clave) or {}
            pasos.append({"clave": clave, "nombre": nombre, "estado": p.get("estado") or "pendiente", "detalle": p.get("detalle"),
                          "error": p.get("error"), "inicio": p.get("inicio"), "fin": p.get("fin"), "avance": p.get("avance"),
                          "intentos": p.get("intentos")})
        casos.append({"id": cid, "numero": c.get("numero"), "marca": c.get("marca"), "paso": c.get("paso"), "pasos": pasos,
                      "log": (c.get("log") or [])[-25:], "mov": c.get("mov"), "url": c.get("url"), "programado": c.get("programado"),
                      "hecho": c.get("hecho"), "saltado": c.get("saltado"), "mini_propia": bool(c.get("mini_propia")), "publicado": not _sin_publicar(c),
                      "mini_t": int((carpeta(cid) / "miniatura.jpg").stat().st_mtime) if (carpeta(cid) / "miniatura.jpg").exists() else 0,
                      "video": (carpeta(cid) / "video.mp4").exists(), "miniatura": (carpeta(cid) / "miniatura.jpg").exists()})
    temas = [{"marca": x["marca"], "gancho": x.get("gancho", ""), "estado": x["estado"]} for x in fb.temas()
             if x["estado"] in ("pendiente", "produciendo")][:12]
    actual = _caso_actual()
    return {"activa": e["activa"], "actual": actual, "casos": casos, "temas": temas, "ahora": time.time(),
            "trabajando": bool(_hilo.get("trabajo") and _hilo["trabajo"].is_alive()), "plan": _plan(),
            "azure": bool(fb._azure()) or DEMO, "canal": bool(_canal().get("canal_youtube")) or DEMO,
            "compus": _compus_noir(), "reeditables": reeditables(), "mi_voz": mi_voz(), "compus_voz": _compus("voz_clon"),
            "voz_modo": voz_modo(), "por_grabar": _por_grabar(),
            "reeditando": [f"#{caso(x).get('numero')} {caso(x).get('marca')}" for x in e["casos"]
                           if caso(x).get("reeditar") and not caso(x).get("hecho")]}


def _por_grabar() -> list[dict]:
    """Los casos que esperan tu audio (o que lo están procesando) con su guion, para la tarjeta «Tu voz»."""
    out = []
    for cid in estado()["casos"]:
        c = caso(cid)
        n = c.get("narracion") or {}
        if c.get("hecho") or c.get("saltado") or not (c.get("espera_grabacion") or n.get("estado") in ("procesando", "error")
                                                        or (n.get("estado") == "listo" and time.time() - (n.get("fin") or 0) < 3600)):
            continue
        g = _leer(carpeta(cid) / "guion.json", {})
        out.append({"id": cid, "numero": c.get("numero"), "marca": c.get("marca"), "narracion": n,
                    "programado": (c.get("reeditar") or {}).get("programado") or c.get("programado") or "",
                    "escenas": [_texto_escena(e) for e in g.get("escenas") or []],
                    "palabras": sum(len(_texto_escena(e).split()) for e in g.get("escenas") or [])})
    return out


def archivo(cid: str, nombre: str) -> Path | None:
    if nombre == "guion.txt" and "/" not in cid and ".." not in cid and cid in estado()["casos"]:
        return _guion_txt(cid)
    if cid == "mi_voz" and re.fullmatch(r"prueba(_[abc])?\.mp3", nombre):
        p = MI_VOZ / nombre
        return p if p.exists() else None
    if nombre not in ("video.mp4", "miniatura.jpg") or "/" in cid or ".." in cid:
        return None
    p = carpeta(cid) / nombre
    return p if p.exists() else None
