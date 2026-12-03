"""🎞️ Clips REALES de la marca para ¿Quién MATÓ a…? (comerciales viejos, noticieros, tiendas…).

1) Internet Archive (archive.org): material de archivo, casi siempre de uso libre. Sin clave y sin costo.
2) Si ahí no hay suficientes: YouTube (búsqueda de Google Videos por Serper, ~0.1 centavos de dólar cada una).
   Solo cortes de ~6 s, SIN audio y con la fuente en pantalla; aun así un dueño puede reclamarlo (Miguel lo aceptó).

Cada clip se corta aquí en el servidor (ffmpeg / yt-dlp), se revisa que no sea negro ni una imagen fija, y se guarda
en <caso>/clips/ con su fuente. Nada inventado: solo videos cuyo título trae el nombre de la marca."""
from __future__ import annotations

import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from urllib.parse import quote

from . import buscar_web

DURACION = 6.5  # segundos por clip (un «tramo» del estilo documental dura hasta 6.5 s)
UA = {"User-Agent": "Mozilla/5.0 (AutoCanal clips)"}
ANUNCIO = re.compile(r"\b(?:commercial|advert|\bads?\b|anuncio|comercial|promo|spot|tv ad)", re.I)
NOTICIA = re.compile(r"\b(?:news|noticia|report|bankrupt|quiebra|closing|cierre|document|histor|inside|store|tienda|"
                     r"phone|tel[eé]fono|celular|camera|c[aá]mara|launch|lanzamiento|keynote|interview|entrevista)", re.I)
BASURA = re.compile(r"\b(rap|song|lyrics?|official (music )?video|music video|remix|ft\.|feat\.|reaction|reacci[oó]n|meme|"
                    r"unboxing|tutorial|gameplay|minecraft|roblox|fortnite|asmr|prank|broma|closing to|opening to|vhs rip)\b", re.I)


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _es_de_la_marca(titulo: str, marca: str) -> bool:
    """El título trae la marca completa (como palabra), dice que es comercial/noticia/tienda/historia y no es música ni memes."""
    m = _norm(re.sub(r"\(.*?\)", "", marca))  # «BlackBerry (Canadá)» → «blackberry»
    return (bool(m) and f" {m} " in f" {_norm(titulo)} " and not BASURA.search(titulo or "")
            and bool(ANUNCIO.search(titulo or "") or NOTICIA.search(titulo or "")))  # «Blackberry Blooms» (la fruta) no


def _segundos(valor) -> float:
    """«123.4», «02:03» o «1:02:03» → segundos."""
    try:
        partes = [float(x) for x in str(valor or "0").split(":")]
    except ValueError:
        return 0.0
    s = 0.0
    for p in partes:
        s = s * 60 + p
    return s


def _cortar(origen: str, inicio: float, destino: Path) -> bool:
    """Corta DURACION s desde `inicio`, sin audio, a 720p/30 fps, y revisa que se vea algo (ni negro ni congelado)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{max(0.0, inicio):.2f}", "-i", origen, "-t", f"{DURACION}",
                        "-an", "-vf", "scale=-2:720:force_divisible_by=2,fps=30", "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destino)],
                       check=True, timeout=180, capture_output=True)
    except (subprocess.SubprocessError, OSError):
        destino.unlink(missing_ok=True)
        return False
    if _revisar(destino):
        return True
    destino.unlink(missing_ok=True)
    return False


def _revisar(clip: Path) -> bool:
    """Que dure ≥ 4 s, que no sea negro y que se mueva (dos cuadros distintos)."""
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clip)],
                                   capture_output=True, text=True, timeout=30).stdout.strip() or 0)
        if dur < 4:
            return False
        cuadros = []
        for t in (1.0, dur - 1.0):
            raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.2f}", "-i", str(clip), "-frames:v", "1",
                                  "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, timeout=30).stdout
            if len(raw) != 64 * 36:
                return False
            cuadros.append(raw)
    except (subprocess.SubprocessError, OSError, ValueError):
        return False
    a, b = cuadros
    brillo = sum(a) / len(a)
    variedad = max(a) - min(a)
    cambio = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
    return brillo > 18 and variedad > 40 and cambio > 2


def _anio_titulo(titulo: str) -> str:
    """El año solo si viene en el título («Toys R Us Commercial From 1978» → 1978); el del archivo suele ser el de subida."""
    m = re.search(r"\b(19[2-9]\d|20[0-2]\d)\b", titulo or "")
    return m.group(1) if m else ""


def _medidas(clip: Path) -> tuple[int, int]:
    try:
        w, h = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                               "-of", "csv=p=0:s=x", str(clip)], capture_output=True, text=True, timeout=30).stdout.strip().split("x")
        return int(w), int(h)
    except (subprocess.SubprocessError, OSError, ValueError):
        return 1280, 720


def _momentos(largo: float, cuantos: int) -> list[float]:
    """Dónde cortar: lejos de los créditos del inicio y del final."""
    if not largo:  # no se sabe cuánto dura: un poco adelante (los comerciales duran 30-60 s)
        return [12.0]
    if largo <= DURACION + 1:
        return [0.0]
    if largo < 40:
        return [max(0.5, largo * 0.3 - DURACION / 2)]
    return [largo * p for p in (0.3, 0.6, 0.45)[:cuantos]]


# ---------------------------------------------------------------- 1) Internet Archive
def _archive(marca: str, n: int) -> list[dict]:
    import requests
    nombre = re.sub(r"\s+", " ", re.sub(r"\(.*?\)|[\"“”']", " ", marca)).strip()  # «Toys "R" Us» → «Toys R Us»
    q = f'title:("{nombre}") AND mediatype:(movies) AND NOT collection:(tvnews) AND NOT collection:(tvarchive)'
    try:
        r = requests.get("https://archive.org/advancedsearch.php", timeout=30, headers=UA,
                         params={"q": q, "fl[]": ["identifier", "title", "year"], "rows": 40, "sort[]": "downloads desc", "output": "json"})
        docs = r.json().get("response", {}).get("docs", []) if r.status_code == 200 else []
    except (requests.RequestException, ValueError):
        return []
    docs = [d for d in docs if _es_de_la_marca(str(d.get("title") or ""), marca)]
    docs.sort(key=lambda d: (not ANUNCIO.search(str(d.get("title"))), not NOTICIA.search(str(d.get("title")))))
    salida = []
    for d in docs[:12]:
        if len(salida) >= n:
            break
        ident = d["identifier"]
        try:
            meta = requests.get(f"https://archive.org/metadata/{quote(ident)}", timeout=30, headers=UA).json()
        except (requests.RequestException, ValueError):
            continue
        if meta.get("is_dark") or (meta.get("metadata") or {}).get("access-restricted-item"):
            continue
        videos = [f for f in meta.get("files") or [] if str(f.get("name", "")).lower().endswith((".mp4", ".m4v", ".mpeg4"))
                  and not f.get("private")]
        if not videos:
            continue
        videos.sort(key=lambda f: (str(f.get("source")) != "original", -int(f.get("size") or 0)))
        f = videos[0]
        largo = _segundos(f.get("length"))
        if largo > 300:  # programas largos (noticieros de una hora, DVDs): el pedazo casi nunca es de la marca
            continue
        url = f"https://archive.org/download/{quote(ident)}/{quote(f['name'])}"
        directo = (f"https://{meta['d1']}{meta['dir']}/{quote(f['name'])}"  # el servidor del archivo, sin redirección
                   if meta.get("d1") and str(meta.get("dir", "")).startswith("/") else url)
        for k, t in enumerate(_momentos(largo, 2 if largo > 120 else 1)):
            if len(salida) >= n:
                break
            salida.append({"origen": directo, "respaldo": url, "inicio": t, "fuente": "INTERNET ARCHIVE", "titulo": str(d.get("title"))[:120],
                           "url": f"https://archive.org/details/{ident}", "anio": _anio_titulo(str(d.get("title")))})
    return salida


# ---------------------------------------------------------------- 2) YouTube (por Google Videos)
def _youtube(marca: str, n: int) -> list[dict]:
    import requests
    if not buscar_web.SERPER:
        return []
    nombre = re.sub(r"\(.*?\)", "", marca).strip()
    vistos, cand = set(), []
    for q in (f"{nombre} comercial", f"{nombre} commercial", f"{nombre} noticias cierre"):
        try:
            r = requests.post("https://google.serper.dev/videos", timeout=30, json={"q": q, "gl": "mx", "hl": "es", "num": 10},
                              headers={"X-API-KEY": buscar_web.SERPER, "Content-Type": "application/json"})
            lista = r.json().get("videos", []) if r.status_code == 200 else []
        except (requests.RequestException, ValueError):
            continue
        for x in lista:
            link = x.get("link") or ""
            if "youtube.com/watch" not in link and "youtu.be/" not in link or link in vistos:
                continue
            largo = _segundos(x.get("duration"))
            if not _es_de_la_marca(x.get("title") or "", marca) or (largo and largo > 3600):
                continue
            vistos.add(link)
            cand.append({"link": link, "titulo": (x.get("title") or "")[:120], "canal": (x.get("channel") or "")[:40], "largo": largo})
    cand.sort(key=lambda x: (not ANUNCIO.search(x["titulo"]), not NOTICIA.search(x["titulo"])))
    return [{"origen": x["link"], "inicio": t, "fuente": "YOUTUBE" + (f" · {x['canal'].upper()}" if x["canal"] else ""),
             "titulo": x["titulo"], "url": x["link"], "anio": "", "youtube": True}
            for x in cand[:n] for t in _momentos(x["largo"] or 120, 1)][:n]


def _bajar_youtube(c: dict, destino: Path) -> bool:
    """Solo el pedacito (yt-dlp con rango), luego se normaliza igual que los demás."""
    import yt_dlp
    temporal = destino.with_suffix(".yt")
    temporal.mkdir(parents=True, exist_ok=True)
    opciones = {"format": "bv*[height<=720][ext=mp4]/bv*[height<=720]/b[height<=720]/b", "outtmpl": str(temporal / "v.%(ext)s"),
                "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True, "socket_timeout": 30,
                "max_filesize": 400 * 1024 * 1024,
                "download_ranges": yt_dlp.utils.download_range_func(None, [(c["inicio"], c["inicio"] + DURACION + 0.5)]),
                "force_keyframes_at_cuts": True}
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            ydl.download([c["origen"]])
        bajado = next(iter(sorted(temporal.glob("v.*"))), None)
        return bool(bajado) and _cortar(str(bajado), 0, destino)
    except Exception:  # noqa: BLE001 — YouTube a veces bloquea servidores: se sigue sin ese clip
        return False
    finally:
        shutil.rmtree(temporal, ignore_errors=True)


def buscar(marca: str, carpeta: Path, n: int = 6) -> list[dict]:
    """Regresa [{archivo, fuente, titulo, url, anio, ancho, alto}] con los clips que sí quedaron (puede ser [])."""
    hechos: list[dict] = []
    for origen, lista in (("archive", _archive(marca, n)), ("youtube", None)):
        if origen == "youtube":
            if len(hechos) >= 3:
                break
            lista = _youtube(marca, n - len(hechos))
        for c in lista:
            if len(hechos) >= n:
                break
            destino = carpeta / "clips" / f"c{len(hechos):02d}.mp4"
            ok = _bajar_youtube(c, destino) if c.get("youtube") else (
                _cortar(c["origen"], c["inicio"], destino)
                or (c.get("respaldo", c["origen"]) != c["origen"] and _cortar(c["respaldo"], c["inicio"], destino)))
            if ok:
                w, h = _medidas(destino)
                hechos.append({"archivo": f"clips/{destino.name}", "fuente": c["fuente"], "titulo": c["titulo"], "url": c["url"],
                               "anio": c["anio"], "ancho": w, "alto": h})
    return hechos
