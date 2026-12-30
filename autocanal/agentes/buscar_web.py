"""Búsqueda en internet barata: Serper (resultados de Google) y/o Tavily (texto de las páginas).

Solo traen resultados; quien los lee y resume es Claude Haiku (fracciones de centavo).
Claves en .env: SERPER_API_KEY y/o TAVILY_API_KEY. Con las dos, se combinan.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import config

SERPER = config.env("SERPER_API_KEY")
TAVILY = config.env("TAVILY_API_KEY")
# Costo aproximado por búsqueda para el contador (Tavily trae 1,000 gratis al mes; Serper ~$0.001 después de las gratis).
# Mientras uses las búsquedas gratis cuentan $0; cuando se acaben pon PRECIO_SERPER=0.001 en .env.
PRECIO = {"serper": float(config.env("PRECIO_SERPER", "0") or 0), "tavily": float(config.env("PRECIO_TAVILY", "0") or 0)}


def disponible() -> bool:
    return bool(SERPER or TAVILY)


def proveedores() -> list[str]:
    return [n for n, k in (("serper", SERPER), ("tavily", TAVILY)) if k]


# 😴 Un proveedor sin cuota descansa 6 h (en memoria): {proveedor: (hasta cuándo, por qué)}
DESCANSO = 6 * 3600
_descanso: dict[str, tuple[float, str]] = {}


def sin_cuota() -> bool:
    """¿Todos los buscadores que hay están descansando por falta de cuota o créditos?"""
    provs = proveedores()
    return bool(provs) and all(time.time() < _descanso.get(p, (0.0, ""))[0] for p in provs)


def _pedir(prov: str, url: str, cuerpo: dict, espera: int = 30) -> requests.Response:
    """POST a Serper o Tavily. Si contesta con error, el mensaje trae lo que dijo (sin claves); si es por falta de
    cuota o créditos, ese proveedor descansa y no se le vuelve a llamar en ese rato."""
    hasta, motivo = _descanso.get(prov, (0.0, ""))
    if time.time() < hasta:
        raise requests.RequestException(f"en descanso hasta las {time.strftime('%H:%M', time.localtime(hasta))} ({motivo})")
    clave = SERPER if prov == "serper" else TAVILY
    acceso = {"X-API-KEY": clave} if prov == "serper" else {"Authorization": f"Bearer {clave}"}
    r = requests.post(url, timeout=espera, headers={**acceso, "Content-Type": "application/json"}, json=cuerpo)
    if r.status_code >= 400:
        dijo = " ".join((r.text or "").replace(clave, "***").split())
        motivo = f"{r.status_code}: {dijo[:150]}"
        if (r.status_code in (432, 433) if prov == "tavily"
                else r.status_code in (400, 402, 403) and "credits" in dijo.lower()):
            _descanso[prov] = (time.time() + DESCANSO, motivo)
        raise requests.HTTPError(motivo, response=r)
    return r


def _serper(consulta: str, n: int, reciente: str = "") -> list[dict]:
    cuerpo = {"q": consulta, "gl": config.CANAL_PAIS, "hl": config.CANAL_IDIOMA, "num": n}
    if reciente:  # "d" día, "w" semana, "m" mes, "y" año
        cuerpo["tbs"] = f"qdr:{reciente}"
    datos = _pedir("serper", "https://google.serper.dev/search", cuerpo).json()
    salida = [{"titulo": x.get("title", ""), "url": x.get("link", ""), "texto": x.get("snippet", ""),
               "fecha": x.get("date", ""), "de": "google"} for x in datos.get("organic", [])[:n]]
    for p in datos.get("peopleAlsoAsk", [])[:3]:  # "La gente también pregunta" suele traer justo la duda
        if p.get("link"):
            salida.append({"titulo": p.get("question", ""), "url": p["link"], "texto": p.get("snippet", ""), "de": "google"})
    return salida


_RANGO_TAVILY = {"d": "day", "w": "week", "m": "month", "y": "year"}


def _tavily(consulta: str, n: int, reciente: str = "") -> list[dict]:
    cuerpo = {"query": consulta, "max_results": n, "search_depth": "basic", "include_answer": False}
    if reciente in _RANGO_TAVILY:
        cuerpo["time_range"] = _RANGO_TAVILY[reciente]
    r = _pedir("tavily", "https://api.tavily.com/search", cuerpo, 40)
    return [{"titulo": x.get("title", ""), "url": x.get("url", ""), "texto": x.get("content", ""),
             "fecha": x.get("published_date", ""), "de": "tavily"} for x in r.json().get("results", [])[:n]]


def buscar(consultas: list[str], por_consulta: int = 6, max_texto: int = 700,
           reciente: str = "", respaldo: bool = False) -> tuple[list[dict], dict]:
    """Corre todas las consultas en paralelo con los proveedores que haya. Devuelve (resultados sin
    repetir, cuántas búsquedas hizo cada proveedor). Un proveedor que falla no detiene a los demás.
    `reciente`: "d", "w", "m" o "y" para traer solo lo del último día/semana/mes/año.
    `respaldo`: si todos fallan, busca con tu plan de Claude (esos resultados traen de="plan" y su texto es un
    resumen, no una cita literal). Solo para lo importante: gasta límite del plan."""
    trabajos = [(p, c) for c in consultas for p in proveedores()]
    conteo = {p: 0 for p in proveedores()}
    errores = []

    def correr(trabajo):
        prov, consulta = trabajo
        try:
            res = (_serper if prov == "serper" else _tavily)(consulta, por_consulta, reciente)
            conteo[prov] += 1
            for x in res:
                x["consulta"] = consulta
            return res
        except (requests.RequestException, ValueError) as exc:
            errores.append(f"{prov}: {exc}")
            return []

    with ThreadPoolExecutor(max_workers=6) as pool:
        listas = list(pool.map(correr, trabajos))
    errores = list({e.split(":")[0]: e for e in reversed(errores)}.values())  # el primer error de cada proveedor
    if errores and not any(listas) and respaldo:
        from . import claude  # aquí adentro para no hacer un ciclo de imports
        if claude.usar_suscripcion():
            print("  · los buscadores no contestan: busco con tu plan de Claude", flush=True)
            try:
                listas = [claude.buscar_con_plan(consultas, por_consulta, reciente)]
                conteo["plan"] = min(len(consultas), claude.MAX_BUSQUEDAS_PLAN)  # sin precio: no suma gasto
            except (claude.ErrorIA, OSError) as exc:
                errores.append(f"plan de Claude: {exc}")
    vistos, salida = set(), []
    for lista in listas:
        for x in lista:
            url = (x.get("url") or "").split("#")[0].rstrip("/")
            if not url or url in vistos:
                continue
            vistos.add(url)
            x["texto"] = (x.get("texto") or "")[:max_texto]
            salida.append(x)
    if errores and not salida:
        raise RuntimeError("La búsqueda en internet falló: " + "; ".join(errores[:3]))
    for e in errores[:3]:
        print(f"    aviso búsqueda: {e}", flush=True)
    return salida, conteo


def noticias(consultas: list[str], reciente: str = "m", n: int = 8) -> tuple[list[dict], dict]:
    """Google Noticias (Serper) de la última semana/mes: lo que está pasando AHORA."""
    if not SERPER:
        return [], {}
    salida, conteo, vistos = [], {"serper": 0}, set()
    for q in consultas:
        try:
            r = _pedir("serper", "https://google.serper.dev/news",
                       {"q": q, "gl": config.CANAL_PAIS, "hl": config.CANAL_IDIOMA, "num": n, "tbs": f"qdr:{reciente}"})
            conteo["serper"] += 1
        except (requests.RequestException, ValueError) as exc:
            print(f"    aviso noticias: {exc}", flush=True)
            continue
        for x in r.json().get("news", [])[:n]:
            url = x.get("link", "")
            if url and url not in vistos:
                vistos.add(url)
                salida.append({"titulo": x.get("title", ""), "url": url, "texto": (x.get("snippet") or "")[:300],
                               "fecha": x.get("date", ""), "fuente": x.get("source", ""), "consulta": q})
    return salida, conteo


def sugerencias(semillas: list[str]) -> dict:
    """Lo que la gente está tecleando en Google y en YouTube (el autocompletado). Gratis, sin clave.
    {"google": {semilla: [..]}, "youtube": {semilla: [..]}}"""
    salida = {"google": {}, "youtube": {}}

    def una(trabajo):
        donde, semilla = trabajo
        params = {"client": "firefox", "hl": config.CANAL_IDIOMA, "gl": config.CANAL_PAIS, "q": semilla}
        if donde == "youtube":
            params["ds"] = "yt"
        try:
            r = requests.get("https://suggestqueries.google.com/complete/search", params=params, timeout=10,
                             headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            datos = json.loads(r.content.decode(r.encoding or "utf-8", errors="replace"))
            return donde, semilla, [x for x in datos[1] if isinstance(x, str) and x.lower() != semilla.lower()][:10]
        except (requests.RequestException, ValueError, IndexError, TypeError):
            return donde, semilla, []

    with ThreadPoolExecutor(max_workers=6) as pool:
        for donde, semilla, lista in pool.map(una, [(d, s) for s in semillas[:6] for d in ("google", "youtube")]):
            if lista:
                salida[donde][semilla] = lista
    return salida


def seo(consulta: str) -> dict:
    """Para el blog: qué pregunta la gente, búsquedas relacionadas y quién sale arriba en Google."""
    salida = {"preguntas": [], "relacionadas": [], "competencia": [], "busquedas": 0}
    if SERPER:
        try:
            r = _pedir("serper", "https://google.serper.dev/search",
                       {"q": consulta, "gl": config.CANAL_PAIS, "hl": config.CANAL_IDIOMA, "num": 10})
            d = r.json()
            salida["busquedas"] += 1
            salida["preguntas"] = [p.get("question", "") for p in d.get("peopleAlsoAsk", []) if p.get("question")][:8]
            salida["relacionadas"] = [x.get("query", "") for x in d.get("relatedSearches", []) if x.get("query")][:10]
            salida["competencia"] = [{"titulo": x.get("title", ""), "url": x.get("link", "")} for x in d.get("organic", [])[:6]]
        except (requests.RequestException, ValueError) as exc:
            print(f"    aviso SEO: {exc}", flush=True)
    elif TAVILY:
        try:
            res = _tavily(consulta, 6)
            salida["busquedas"] += 1
            salida["competencia"] = [{"titulo": x["titulo"], "url": x["url"]} for x in res]
        except (requests.RequestException, ValueError) as exc:
            print(f"    aviso SEO: {exc}", flush=True)
    return salida


def imagenes(consulta: str, n: int = 8) -> list[dict]:
    """Imágenes de Google (Serper) o, si no hay Serper, de Tavily."""
    salida = []
    if SERPER:
        try:
            r = _pedir("serper", "https://google.serper.dev/images",
                       {"q": consulta, "gl": config.CANAL_PAIS, "hl": config.CANAL_IDIOMA, "num": n})
            salida = [{"url": x.get("imageUrl"), "titulo": x.get("title", ""), "fuente": x.get("link", ""),
                       "ancho": x.get("imageWidth", 0), "alto": x.get("imageHeight", 0)}
                      for x in r.json().get("images", []) if x.get("imageUrl")]
        except (requests.RequestException, ValueError) as exc:
            print(f"    aviso imágenes: {exc}", flush=True)
    if not salida and TAVILY:
        try:
            r = _pedir("tavily", "https://api.tavily.com/search",
                       {"query": consulta, "max_results": 5, "include_images": True}, 40)
            salida = [{"url": u if isinstance(u, str) else u.get("url"), "titulo": "", "fuente": "", "ancho": 0, "alto": 0}
                      for u in r.json().get("images", [])]
        except (requests.RequestException, ValueError) as exc:
            print(f"    aviso imágenes: {exc}", flush=True)
    return [x for x in salida if x["url"]][:n]


def ids_play_store(nombre: str) -> list[str]:
    """Busca en Google el enlace de Play Store de una app (cuando la búsqueda de Play Store no la encuentra)."""
    import re as _re

    if not disponible():
        return []
    resultados, _ = buscar([f"{nombre} app play.google.com", f"{nombre} google play store"], por_consulta=8)
    ids = []
    for r in resultados:
        m = _re.search(r"play\.google\.com/store/apps/details\?(?:[^#]*&)?id=([\w.]+)", r.get("url", ""))
        if m and m.group(1) not in ids:
            ids.append(m.group(1))
    return ids


def costo(conteo: dict) -> float:
    return sum(PRECIO.get(p, 0) * n for p, n in conteo.items())
