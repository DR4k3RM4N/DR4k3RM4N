"""🎯 Director de producción: decide qué va primero en todas las oficinas y te informa.

- **Prioridades** (las cambias en /director): por defecto Cuida Tu Lana → ¿Quién MATÓ a…? → Apps que sí pagan →
  tus videos personales (sala de edición) → TikTok Shop → Tampiqueando. La sala de edición reparte las compus y el
  servidor en ese orden (lee este mismo archivo), y el piloto del edificio arranca primero los videos del canal que va
  más arriba.
- **Enfoque**: eliges UNA categoría y solo esa usa las máquinas y arranca videos nuevos; lo demás espera (no se pierde).
- **Cerebro**: cada pocas horas revisa los pendientes de todas las oficinas y te deja un informe corto (qué está
  atorado, qué conviene hacer). Usa tu plan de Claude (Sonnet) y aprende de tus correcciones («notas»).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import claude, config

ARCHIVO = config.BASE / "director.json"  # la sala de edición también lo lee (mismo servidor)
CATEGORIAS = {
    "fraudes": "🐑 Cuida Tu Lana", "expedientes": "🕵️ ¿Quién MATÓ a…?", "apps": "▶ Apps que sí pagan",
    "personal": "🎞️ Tus videos personales", "tiktok": "🛒 TikTok Shop", "tampico": "🌮 Tampiqueando",
}
ORDEN_BASE = ["fraudes", "expedientes", "apps", "personal", "tiktok", "tampico"]
# 🖥️ dónde se edita cada categoría de YouTube: «servidor», «compu» (las de Miguel) o sin regla (cualquiera).
# La sala de edición tiene este mismo valor inicial (salaedicion/sala.py).
MAQUINAS_BASE = {"fraudes": "servidor", "apps": "compu"}
_candado = threading.Lock()


def estado() -> dict:
    try:
        e = json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        e = {}
    existia = bool(e)
    orden = [c for c in e.get("orden") or [] if c in CATEGORIAS]
    e["orden"] = orden + [c for c in ORDEN_BASE if c not in orden]
    e.setdefault("enfoque", None)
    e.setdefault("notas", [])
    e.setdefault("informes", [])
    e.setdefault("autonomo", True)   # 🟢 luz verde: el director ejecuta sus órdenes él solo
    e.setdefault("guias", {})        # 📘 instrucciones por canal que él escribe y mejora (las recibe el guionista)
    e.setdefault("revisiones", [])   # 🔍 lo que encontró al revisar cada video (de aquí aprende)
    e.setdefault("uso_ia", {})       # 💳 cuántas llamadas propias lleva hoy (cuida tu plan)
    e.setdefault("chat", [])         # 💬 la plática con Miguel (WhatsApp, Telegram o su página)
    e.setdefault("memoria", [])      # 🧠 lo que aprendió de Miguel platicando
    e.setdefault("fallas", [])       # 🛠️ errores del programa diagnosticados, para pasárselos a Claude Code
    e.setdefault("con_quien", "director")  # 📱 tus mensajes de WhatsApp/Telegram van al director (o a «paola»)
    e.setdefault("ordenes", [])      # bitácora de lo que ordenó y ejecutó
    if not isinstance(e.get("maquinas"), dict):  # 🖥️ (una regla quitada = el dict guardado sin esa categoría)
        e["maquinas"] = dict(MAQUINAS_BASE)
    if existia and "pausa" not in e:  # ⏸️ migración (una vez): el 2026-11-29 Miguel pidió parar todo y pausó Apps
        e["pausa"], e["pausadas"] = True, ["apps"]
        _guardar(e)
    e.setdefault("pausa", False)     # ⏸️ pausa general: no se arranca trabajo nuevo (lo aprobado sí se publica)
    e["pausadas"] = [c for c in e.get("pausadas") or [] if c in CATEGORIAS]  # ⏸️ categorías en pausa (p. ej. «apps»)
    return e


def _guardar(e: dict) -> None:
    with _candado:
        ARCHIVO.write_text(json.dumps(e, ensure_ascii=False, indent=1), encoding="utf-8")


def ajustar(d: dict) -> dict:
    e = estado()
    if isinstance(d.get("orden"), list):
        e["orden"] = [c for c in d["orden"] if c in CATEGORIAS] + [c for c in ORDEN_BASE if c not in d["orden"]]
    if "subir" in d and d["subir"] in e["orden"]:  # ⬆ un lugar
        i = e["orden"].index(d["subir"])
        if i:
            e["orden"][i - 1], e["orden"][i] = e["orden"][i], e["orden"][i - 1]
    if "enfoque" in d:
        e["enfoque"] = d["enfoque"] if d["enfoque"] in CATEGORIAS else None
    if d.get("nota"):
        e["notas"] = (e["notas"] + [{"t": time.time(), "texto": str(d["nota"])[:400]}])[-30:]
    if "autonomo" in d:
        e["autonomo"] = bool(d["autonomo"])
    if "pausa" in d:
        e["pausa"] = bool(d["pausa"])
    if isinstance(d.get("pausadas"), list):
        e["pausadas"] = [c for c in CATEGORIAS if c in d["pausadas"]]
    if isinstance(d.get("maquinas"), dict):  # 🖥️ se mezcla con lo guardado; otro valor = quitar la regla
        for c, m in d["maquinas"].items():
            if m in ("servidor", "compu") and c in CATEGORIAS:
                e["maquinas"][c] = m
            else:
                e["maquinas"].pop(c, None)
    if d.get("con_quien") in ("director", "paola"):
        e["con_quien"] = d["con_quien"]
    if d.get("quitar_falla") is not None:
        e["fallas"] = [f for i, f in enumerate(e["fallas"]) if i != int(d["quitar_falla"])]
    if d.get("borrar_fallas"):
        e["fallas"] = []
    if d.get("borrar_ordenes"):  # solo se ocultan: las reglas siguen sabiendo qué hicieron (para no repetir de más)
        e["ordenes_vistas_desde"] = time.time()
    if d.get("borrar_chat"):
        e["chat"] = []
    if d.get("quitar_nota") is not None:
        e["notas"] = [n for i, n in enumerate(e["notas"]) if i != int(d["quitar_nota"])]
    _guardar(e)
    return e


def categoria_canal(canal: str | None) -> str:
    """El canal de YouTube de un video → su categoría (Cuida Tu Lana = fraudes; los demás, apps)."""
    from . import canales
    return "fraudes" if canales.get(canal or canales.PRINCIPAL).get("nicho") == "fraudes" else "apps"


def permitido(categoria: str) -> bool:
    """¿Esta categoría puede arrancar cosas nuevas ahorita? (con enfoque, solo la enfocada; con pausa, ninguna).
    Solo frena el ARRANQUE de trabajo nuevo: lo ya aprobado se sigue publicando."""
    e = estado()
    if e["pausa"] or categoria in e["pausadas"]:
        return False
    enfoque = e.get("enfoque")
    return not enfoque or enfoque == categoria


def maquina(categoria: str) -> str | None:
    """🖥️ Dónde se editan los videos de esa categoría: «servidor», «compu» o None (cualquiera)."""
    m = estado()["maquinas"].get(categoria)
    return m if m in ("servidor", "compu") else None


def rango(categoria: str) -> int:
    e = estado()
    return e["orden"].index(categoria) if categoria in e["orden"] else len(e["orden"])


# ---------------------------------------------------------------- lo que hay pendiente en cada oficina
def pendientes(oficina) -> dict:
    """Conteos por categoría: lo que espera, lo que se está haciendo y lo que tiene problema."""
    from . import canales  # noqa: F401
    p = {c: {"produccion": 0, "revision": 0, "error": 0, "ideas": 0, "en_fila_youtube": 0, "detalle": []} for c in CATEGORIAS}
    with oficina.lock:
        proyectos = list(oficina.proyectos.values())
        ideas = list(oficina.propuestas)
    for x in proyectos:
        c = categoria_canal(x.get("canal"))
        if x["estado"] in ("produccion", "publicando"):
            p[c]["produccion"] += 1
            if x["estado"] == "produccion" and x.get("espera_compu"):  # ⏸ no edita el automático: espera tu compu
                p[c]["detalle"].append(f"{x['titulo']} (⏸ esperando tu compu para editar)")
        elif x["estado"] == "revision" and x.get("cupo"):  # ⏳ ya aprobado: solo espera el límite diario de YouTube
            p[c]["en_fila_youtube"] += 1
            p[c]["detalle"].append(f"{x['titulo']} (aprobado, en fila de YouTube)")
        elif x["estado"] in ("revision", "error"):
            p[c][x["estado"]] += 1
            p[c]["detalle"].append(f"{x['titulo']} ({x['estado']}{': ' + str(x.get('error'))[:80] if x.get('error') else ''})")
    for i in ideas:
        if i.get("estado") == "pendiente":
            p[categoria_canal(i.get("canal"))]["ideas"] += 1
    try:  # 🕵️ la oficina nueva
        from . import quienmato
        r = quienmato.resumen()
        for c in r["casos"]:
            if c.get("hecho") or c.get("saltado"):
                continue
            err = next((x.get("error") for x in c["pasos"] if x["estado"] == "error"), None)
            p["expedientes"]["error" if err else "produccion"] += 1
            p["expedientes"]["detalle"].append(f"#{c.get('numero')} {c.get('marca')}: {err or c.get('paso')}"[:140])
        p["expedientes"]["ideas"] = sum(1 for t in r.get("temas") or [] if t.get("estado") == "pendiente")
    except Exception:  # noqa: BLE001
        pass
    try:  # la sala de edición: tus proyectos personales y la fila de trabajos
        import requests
        sala = requests.get(f"{config.env('SALA_URL', 'http://127.0.0.1:8767').rstrip('/')}/api/estado", timeout=4).json()
        for pr in sala.get("proyectos") or []:
            c = "tampico" if "tampiq" in str(pr.get("nombre", "")).lower() else "personal"
            if pr.get("estado") in ("editando",):
                p[c]["produccion"] += 1
            elif pr.get("estado") in ("error",):
                p[c]["error"] += 1
        p["_sala"] = {"cola": sala.get("cola", 0), "compus": sum(1 for x in sala.get("compus") or [] if x.get("viva"))}
    except Exception:  # noqa: BLE001
        p["_sala"] = {"cola": "?", "compus": "?"}
    try:
        import requests
        tt = requests.get(f"{config.env('TIENDA_URL', 'http://127.0.0.1:8766').rstrip('/')}/api/estado", timeout=4).json()
        for pr in tt.get("productos") or []:
            k = {"trabajando": "produccion", "error": "error"}.get(pr.get("estado"))
            if k:
                p["tiktok"][k] += 1
    except Exception:  # noqa: BLE001
        pass
    return p


# ---------------------------------------------------------------- 🧠 el informe (cada pocas horas, con tu plan)
ORDENES = {
    "continuar_todo": "▶ Continuar: reintentar todo lo que falló (sala, Quién mató, edificio)",
    "reinicio_forzoso": "🔄 Reinicio forzoso de la sala (suelta lo trabado y lo vuelve a mandar)",
    "reintentar_quienmato": "▶ Reintentar el paso que va en ¿Quién MATÓ a…?",
    "saltar_quienmato": "⏭ Saltar el caso de ¿Quién MATÓ a…? (solo si lleva más de 6 h atorado)",
    "prender_quienmato": "▶ Prender la oficina de ¿Quién MATÓ a…?",
    "piloto_on": "🚀 Prender el piloto automático del edificio",
    "pedir_ideas": "💡 Pedir ideas nuevas para un canal (canal: fraudes o apps; texto: tema opcional)",
    "paola": "🗣️ Pasarle una instrucción a Paola, la productora del edificio de YouTube (texto: la instrucción tal cual, "
             "p. ej. «aprueba la idea 2», «publica el video 3», «reintenta los videos con error», «reedita el video 5»)",
    "enfocar": "🎯 Enfocar todo en una categoría (canal: fraudes, expedientes, apps, personal, tiktok, tampico; vacío = quitar enfoque)",
    "prioridades": "🔢 Cambiar el orden de prioridades (texto: las categorías separadas por coma, de la más a la menos importante)",
    "maquinas": "🖥️ Elegir dónde se editan los videos de una categoría (canal: fraudes o apps; texto: servidor, compu o "
                "cualquiera) (solo si Miguel lo pide)",
    "rehacer_video_quienmato": "🎬 Volver a editar el video del caso actual de ¿Quién MATÓ a…?",
    "reeditar_quienmato": "🔁 Rehacer con el estilo nuevo los videos de ¿Quién MATÓ a…? que todavía no se publican "
                          "(misma fecha, se borra el viejo; no gasta plan). Solo si Miguel lo pide",
    "miniaturas_quienmato": "🖼️ Poner en YouTube las miniaturas que falten de ¿Quién MATÓ a…? (y reintentar las que fallaron)",
    "programar": "🛠️ Arreglar tú mismo un error del PROGRAMA (texto: el diagnóstico técnico completo: archivo, función, "
                 "causa y arreglo). Lo programas en una copia, se prueba solo y se sube; se instala en 1-2 min",
    "aplicar_arreglo": "✅ Subir el arreglo que esperaba el OK de Miguel (solo si Miguel dijo que sí)",
    "mandar_videos": "🎬 Mandarle a Miguel por Telegram los últimos videos terminados (canal: fraudes, apps o expedientes; "
                     "texto: cuántos, máx. 5). Solo funciona por Telegram",
    "apagar_quienmato": "⏸️ Pausar ¿Quién MATÓ a…? (solo si Miguel lo pide)",
    "proponer_temas_quienmato": "🧾 Proponer temas nuevos para ¿Quién MATÓ a…? (cuando quedan pocos)",
    "pausar_produccion": "⏸️ Pausar la producción (canal vacío = TODO; canal = solo esa categoría: fraudes, expedientes, "
                         "apps, personal, tiktok, tampico). No se arranca nada nuevo; lo aprobado sí se publica (solo si Miguel lo pide)",
    "reanudar_produccion": "▶ Quitar la pausa (canal vacío = la pausa general; canal = solo esa categoría) (solo si Miguel lo pide)",
    "leccion": "📚 Dejar una lección a un equipo del edificio (canal: id o vacío; texto: «agente: la lección»; agentes: productora, investigador, guionista, locutor, disenadora, editor, redactora, community, todos)",
}
ARRANQUE = {"continuar_todo", "reinicio_forzoso", "reintentar_quienmato", "prender_quienmato", "piloto_on", "pedir_ideas",
            "proponer_temas_quienmato", "reanudar_produccion"}  # ⏸️ lo que el informe automático no hace con pausa
TOPE_DIA = int(config.env("DIRECTOR_LLAMADAS_DIA", "12") or 12)      # informes y órdenes con Opus al día (tu plan)
TOPE_REVISIONES = int(config.env("DIRECTOR_REVISIONES_DIA", "20") or 20)  # videos que revisa con Sonnet al día


def _uso() -> dict:
    u = estado()["uso_ia"]
    return u if u.get("dia") == time.strftime("%Y-%m-%d") else {"dia": time.strftime("%Y-%m-%d"), "n": 0, "rev": 0}


def puede_gastar(tipo: str = "n") -> bool:
    """💳 El director cuida tu plan: tope diario de llamadas propias y nada si el plan está en pausa."""
    from . import expedientes_fabrica as fb
    return _uso().get(tipo, 0) < (TOPE_REVISIONES if tipo == "rev" else TOPE_DIA) and fb._plan_disponible()


def _gaste(tipo: str = "n") -> None:
    e = estado()
    u = _uso()
    u[tipo] = u.get(tipo, 0) + 1
    e["uso_ia"] = u
    _guardar(e)


def guia(categoria: str) -> str:
    """📘 Las instrucciones vigentes del director para ese canal (más las notas del jefe)."""
    e = estado()
    notas = "\n".join(f"- {n['texto']}" for n in e["notas"][-8:])
    return ((e["guias"].get(categoria) or "") + (f"\n\nLO QUE PIDE MIGUEL:\n{notas}" if notas else "")).strip()


ESQ_REVISION = {"type": "object", "additionalProperties": False, "required": ["nota", "aciertos", "problemas", "rehacer"],
                "properties": {"nota": {"type": "integer", "description": "1 a 10"}, "aciertos": {"type": "array", "items": {"type": "string"}},
                               "problemas": {"type": "array", "items": {"type": "string"}},
                               "rehacer": {"type": "boolean", "description": "true SOLO si el video no se puede publicar así"}}}


def revisar_video(categoria: str, titulo: str, guion: str, tecnico: dict) -> dict:
    """🔍 Control de calidad antes de publicar: lo técnico (siempre) y el contenido (con el cerebro, si hay plan)."""
    problemas = []
    if tecnico.get("duracion", 0) < tecnico.get("voz", 0) * 0.95:
        problemas.append(f"El video dura {tecnico.get('duracion', 0):.0f} s pero la voz {tecnico.get('voz', 0):.0f} s: se cortó")
    if not tecnico.get("audio"):
        problemas.append("El video no tiene audio")
    if tecnico.get("mb", 0) < 2:
        problemas.append("El archivo es demasiado chico: casi seguro salió dañado")
    r = {"nota": 0 if problemas else None, "aciertos": [], "problemas": problemas, "rehacer": bool(problemas)}
    if not problemas and puede_gastar("rev"):
        try:
            ia = claude.json_estructurado(
                "Eres el director de producción de un canal de YouTube en español (México). Revisa este video ANTES de "
                "publicarlo como lo haría el mejor editor del mundo: gancho de los primeros 30 s, ritmo, claridad, curiosidad "
                "hasta el final, que todo esté sustentado, título y llamado a la acción. Califica de 1 a 10 y di aciertos y "
                "problemas concretos (máx. 4 c/u). «rehacer» = true solo si NO se puede publicar así.\n\nGUÍA VIGENTE DEL CANAL:\n"
                + (guia(categoria) or "(todavía ninguna)"),
                f"TÍTULO: {titulo}\nDATOS TÉCNICOS: {json.dumps(tecnico, ensure_ascii=False)}\n\nGUION (lo que se dice):\n{guion[:14000]}",
                ESQ_REVISION, tarea="director_revision", que=f"revisión de «{titulo[:40]}»")
            _gaste("rev")
            r = {**ia, "rehacer": False}  # lo creativo no se rehace solo: se aprende para el siguiente
        except Exception as exc:  # noqa: BLE001
            r["nota_error"] = str(exc)[:120]
    e = estado()
    e["revisiones"] = (e["revisiones"] + [{"t": time.time(), "categoria": categoria, "titulo": titulo[:100], **r}])[-60:]
    _guardar(e)
    return r
ESQ = {"type": "object", "additionalProperties": False, "required": ["resumen", "atorado", "acciones", "ordenes", "guias"],
       "properties": {"resumen": {"type": "string"},
                      "atorado": {"type": "array", "items": {"type": "string"}},
                      "acciones": {"type": "array", "items": {"type": "string"}},
                      "ordenes": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                  "required": ["orden", "motivo", "canal", "texto"],
                                  "properties": {"orden": {"type": "string", "enum": list(ORDENES)}, "motivo": {"type": "string"},
                                                 "canal": {"type": "string"}, "texto": {"type": "string"}}}},
                      "guias": {"type": "array", "description": "SOLO las guías que cambian (vacío si ninguna)", "items": {
                          "type": "object", "additionalProperties": False, "required": ["categoria", "texto"],
                          "properties": {"categoria": {"type": "string", "enum": list(CATEGORIAS)},
                                         "texto": {"type": "string", "description": "instrucciones completas y concretas para el siguiente video (máx. 1,500 caracteres)"}}}}}}


def _anotar(e: dict, texto: str, quien: str = "reglas") -> None:
    e["ordenes"] = (e["ordenes"] + [{"t": time.time(), "texto": texto[:300], "quien": quien}])[-80:]


def ejecutar(oficina, orden: str, motivo: str = "", canal: str = "", texto: str = "", quien: str = "cerebro") -> str:
    """Hace una orden de la lista segura. Regresa qué pasó (para la bitácora)."""
    from . import quienmato
    try:
        if orden == "continuar_todo":
            hecho = "; ".join(oficina.edicion_continuar().get("hechos") or [])
        elif orden == "reinicio_forzoso":
            hecho = "; ".join(oficina.edicion_reinicio().get("hechos") or [])
        elif orden == "reintentar_quienmato":
            quienmato.accion({"accion": "reintentar"})
            hecho = "reintenté el paso de ¿Quién MATÓ a…?"
        elif orden == "saltar_quienmato":
            c = quienmato.caso(quienmato._caso_actual() or "")
            if not c or time.time() - (c.get("mov") or time.time()) < 6 * 3600:
                return "no salté el caso: no lleva 6 h atorado"
            quienmato.accion({"accion": "saltar"})
            hecho = f"salté #{c.get('numero')} {c.get('marca')}"
        elif orden == "prender_quienmato":
            quienmato.accion({"accion": "prender"})
            hecho = "prendí ¿Quién MATÓ a…?"
        elif orden == "piloto_on":
            with oficina.lock:
                oficina.piloto = True
                oficina._tocar()
            hecho = "prendí el piloto automático"
        elif orden == "paola":
            if not texto.strip():
                return "instrucción vacía"
            hecho = "Paola: " + (oficina.delegar_paola(texto) or "recibido")[:400]
        elif orden == "enfocar":
            ajustar({"enfoque": canal or None})
            hecho = f"enfoque en {CATEGORIAS[canal]}" if canal in CATEGORIAS else "quité el enfoque"
        elif orden == "prioridades":
            nuevo = [c.strip() for c in texto.split(",") if c.strip() in CATEGORIAS]
            if not nuevo:
                return "no entendí las prioridades"
            e2 = ajustar({"orden": nuevo})
            hecho = "prioridades: " + " → ".join(CATEGORIAS[c] for c in e2["orden"])
        elif orden == "maquinas":
            donde = texto.strip().lower()
            if canal not in ("fraudes", "apps"):
                return f"solo puedo elegir máquina para fraudes o apps (no «{canal}»)"
            if donde not in ("servidor", "compu", "cualquiera"):
                return "no entendí dónde editar: servidor, compu o cualquiera"
            ajustar({"maquinas": {canal: donde}})
            lugar = {"servidor": "en el servidor", "compu": "solo en tus compus", "cualquiera": "donde haya lugar"}[donde]
            hecho = f"los videos de {CATEGORIAS[canal]} se editan {lugar}"
        elif orden == "rehacer_video_quienmato":
            quienmato.accion({"accion": "rehacer_video"})
            hecho = "mandé a volver a editar el video del caso actual"
        elif orden == "reeditar_quienmato":
            r = quienmato.accion({"accion": "reeditar_no_publicados"})
            hecho = r.get("error") or f"mandé a reeditar: {', '.join(r.get('reeditar') or [])}"
        elif orden == "miniaturas_quienmato":
            r = quienmato.poner_miniaturas_faltantes(forzar=True)
            hecho = (f"puse {len(r['puestas'])} miniatura(s)" + (f": {', '.join(r['puestas'])[:200]}" if r["puestas"] else "")
                     + (f"; fallaron {len(r['fallaron'])}: {'; '.join(set(r['fallaron'].values()))[:200]}" if r["fallaron"] else ""))
        elif orden == "programar":
            from . import director_chat, director_taller
            if not director_taller.listo():
                return "no puedo programar: falta el token de GitHub (oficina.py --configurar-github) o el plan de Claude"
            if director_taller.ocupado():
                return "ya estoy programando otro arreglo"
            threading.Thread(target=director_taller.programar, args=(oficina, texto, motivo,
                             lambda t: director_chat.avisar(oficina, t)), daemon=True).start()
            hecho = "me puse a programar el arreglo (te aviso cuando quede)"
        elif orden == "aplicar_arreglo":
            from . import director_chat, director_taller
            hecho = director_taller.aplicar_pendiente(oficina, lambda t: director_chat.avisar(oficina, t))
        elif orden == "mandar_videos":
            from . import telegram as tg
            if not tg.activo():
                return "no puedo mandar videos: Telegram no está conectado (por WhatsApp no se puede)"
            n = max(1, min(5, int("".join(ch for ch in texto if ch.isdigit()) or 3)))
            videos = _ultimos_videos(oficina, canal or "fraudes", n)
            if not videos:
                return f"no encontré videos terminados de {CATEGORIAS.get(canal, canal)}"
            threading.Thread(target=_mandar_videos, args=(oficina, videos), daemon=True).start()
            hecho = f"te mando {len(videos)} video(s) por Telegram: " + ", ".join(t for t, _ in videos)[:200]
        elif orden == "apagar_quienmato":
            quienmato.accion({"accion": "pausar"})
            hecho = "pausé ¿Quién MATÓ a…?"
        elif orden == "proponer_temas_quienmato":
            from . import expedientes_fabrica as fb
            r = fb.proponer_temas()
            hecho = f"propuse {r.get('nuevos', 0)} tema(s) nuevos para ¿Quién MATÓ a…?"
        elif orden in ("pausar_produccion", "reanudar_produccion"):
            pausar = orden == "pausar_produccion"
            if not canal:
                ajustar({"pausa": pausar})
                hecho = "pausé toda la producción (lo aprobado sí se publica)" if pausar else "quité la pausa general"
            elif canal in CATEGORIAS:
                pausadas = [c for c in estado()["pausadas"] if c != canal] + ([canal] if pausar else [])
                ajustar({"pausadas": pausadas})
                hecho = f"{'pausé' if pausar else 'reanudé'} {CATEGORIAS[canal]}"
            else:
                return f"no conozco la categoría «{canal}»"
        elif orden == "leccion":
            from . import lecciones
            agente, _, leccion = texto.partition(":")
            if not leccion.strip():
                return "lección vacía"
            l = lecciones.agregar(agente.strip(), leccion.strip(), canal or "")
            hecho = f"lección para {lecciones.AGENTES.get(l['agente'], l['agente'])}: {l['texto'][:100]}"
        elif orden == "pedir_ideas":
            from . import canales
            cid = next((c["id"] for c in canales.lista() if c.get("nicho") == "fraudes"), "") if canal == "fraudes" else ""
            oficina.pedir_ideas(texto[:200], cid)
            hecho = f"pedí ideas{' para Cuida Tu Lana' if cid else ''}{f': {texto[:60]}' if texto else ''}"
        else:
            return "orden desconocida"
    except Exception as exc:  # noqa: BLE001
        hecho = f"no se pudo ({str(exc)[:120]})"
    e = estado()
    _anotar(e, f"{ORDENES.get(orden, orden).split(':')[0]} → {hecho}" + (f" · porque {motivo[:140]}" if motivo else ""), quien)
    _guardar(e)
    return hecho


def _ultimos_videos(oficina, categoria: str, n: int) -> list[tuple[str, Path]]:
    """Los últimos videos terminados de una categoría: (título, archivo)."""
    if categoria == "expedientes":
        from . import quienmato
        salida = []
        for cid in reversed(quienmato.estado()["casos"]):
            v = quienmato.carpeta(cid) / "video.mp4"
            if v.exists():
                salida.append((f"¿Quién MATÓ a {quienmato.caso(cid).get('marca')}?", v))
        return salida[:n]
    with oficina.lock:
        ps = sorted(oficina.proyectos.values(), key=lambda p: -(p.get("creado") or 0))
    salida = []
    for p in ps:
        v = config.SALIDA / p["id"] / "video.mp4"
        if p.get("estado") in ("revision", "publicado", "publicando") and categoria_canal(p.get("canal")) == categoria and v.exists():
            salida.append((p.get("titulo") or p["id"], v))
    return salida[:n]


def _mandar_videos(oficina, videos: list[tuple[str, Path]]) -> None:
    from . import director_chat, telegram as tg
    for titulo, v in videos:
        try:
            tg.enviar_video(v, f"🎬 *{titulo}*")
        except Exception as exc:  # noqa: BLE001
            director_chat.avisar(oficina, f"No pude mandarte «{titulo}»: {str(exc)[:160]}")


def informe(oficina, forzar: bool = False) -> dict:
    e = estado()
    ultimo = (e["informes"] or [{}])[-1]
    if not forzar and time.time() - ultimo.get("t", 0) < 3 * 3600 - 300:
        return ultimo
    if not forzar and not puede_gastar():  # 💳 cuida tu plan: si está en pausa o ya gastó lo del día, espera
        return ultimo
    p = pendientes(oficina)
    orden = [f"{i + 1}. {CATEGORIAS[c]}" for i, c in enumerate(e["orden"])]
    texto = (f"PRIORIDADES DEL JEFE:\n" + "\n".join(orden) + f"\nENFOQUE: {CATEGORIAS.get(e['enfoque'], 'ninguno (todas)')}\n"
             f"PAUSA GENERAL: {'SÍ' if e['pausa'] else 'no'} · PAUSADAS: {', '.join(CATEGORIAS[c] for c in e['pausadas']) or 'ninguna'}\n\n"
             f"PENDIENTES (por categoría):\n{json.dumps(p, ensure_ascii=False)[:6000]}\n\n"
             "NOTAS Y CORRECCIONES DEL JEFE (aprende de ellas):\n" + ("\n".join(f"- {n['texto']}" for n in e["notas"][-15:]) or "(ninguna)")
             + "\n\nINFORMES ANTERIORES (no repitas lo mismo si ya se resolvió):\n"
             + "\n".join(f"- {i.get('resumen', '')[:200]}" for i in e["informes"][-3:])
             + "\n\nGUÍAS VIGENTES:\n" + "\n".join(f"[{c}] {t[:600]}" for c, t in e["guias"].items())
             + "\n\nREVISIONES DE LOS ÚLTIMOS VIDEOS (aprende de aquí):\n"
             + "\n".join(f"- [{r['categoria']}] {r['titulo']}: nota {r.get('nota')} · bien: {'; '.join(r.get('aciertos') or [])[:200]} · mal: {'; '.join(r.get('problemas') or [])[:240]}"
                         for r in e["revisiones"][-8:])
             + "\n\nÓRDENES RECIENTES (las tuyas y las automáticas):\n"
             + "\n".join(f"- hace {int((time.time() - o['t']) / 60)} min: {o['texto'][:160]}" for o in e["ordenes"][-10:]))
    try:
        r = claude.json_estructurado(
            "Eres el director de producción de Miguel (México): coordinas sus oficinas de video (canales de YouTube, "
            "TikTok Shop, Tampiqueando y la sala de edición con sus compus). Lees lo pendiente y le dices, en español de "
            "México, breve y directo: «resumen» (2-3 frases: cómo va todo, siguiendo SU orden de prioridades), «atorado» "
            "(lo que lleva problema o espera algo de él, lo más importante primero, máx. 5) y «acciones» (máx. 4 cosas "
            "concretas que él puede hacer HOY, con el nombre del botón o la página: «▶ Continuar» en la Sala central, "
            "«🔄 Reinicio forzoso», revisar un video en Proyectos, etc.). Nada inventado: solo lo que viene en los datos. "
            "TIENES LUZ VERDE para dar «ordenes» (de la lista) que se ejecutan solas: úsalas cuando de verdad destraben o "
            "adelanten trabajo siguiendo SUS prioridades (algo con error o quieto → continuar_todo; la sala trabada → "
            "reinicio_forzoso; un canal prioritario sin ideas ni videos en marcha → pedir_ideas con su canal). No repitas una "
            "orden que ya se dio hace menos de 1 h si no cambió nada (mira ÓRDENES RECIENTES). Si todo fluye, «ordenes» vacío.\n"
            "⏸️ PAUSA: si PAUSA GENERAL es SÍ, Miguel pidió parar la producción: NO des órdenes que arranquen o retomen "
            "trabajo (continuar_todo, reinicio_forzoso, reintentar_quienmato, prender_quienmato, piloto_on, pedir_ideas, "
            "proponer_temas_quienmato, ni «paola» para aprobar o arrancar). Con categorías PAUSADAS, ninguna de esas órdenes "
            "para esas categorías. Solo Miguel quita la pausa (reanudar_produccion, únicamente si él lo pide).\n"
            "ÓRDENES DISPONIBLES:\n" + "\n".join(f"- {k}: {v}" for k, v in ORDENES.items()) + "\n"
            "GUÍAS: tú escribes las instrucciones que recibe el guionista antes de cada video (mejores que las de un "
            "productor experto). Reescribe en «guias» SOLO las que deban cambiar según las REVISIONES de los últimos videos "
            "(lo que falló, lo que funcionó) y las notas de Miguel; concretas y accionables (gancho, estructura, ritmo, "
            "tono, título, miniatura). Para los equipos del edificio, usa la orden «leccion». Cuida el plan: no gastes en "
            "órdenes que no hagan falta.",
            texto, ESQ, tarea="director", que="informe del director de producción")
    except Exception as exc:  # noqa: BLE001 — sin plan ahorita: el informe espera
        return {**ultimo, "error": str(exc)[:200]}
    _gaste()
    nuevo = {"t": time.time(), **{k: v for k, v in r.items() if k not in ("ordenes", "guias")}}
    e = estado()
    for gu in r.get("guias") or []:  # 📘 aprende: las instrucciones mejoran con cada revisión
        e["guias"][gu["categoria"]] = gu["texto"][:2000]
    if r.get("guias"):
        nuevo["guias_nuevas"] = [g["categoria"] for g in r["guias"]]
    e["informes"] = (e["informes"] + [nuevo])[-20:]
    _guardar(e)
    hechas = []
    if e.get("autonomo", True):  # 🟢 luz verde: el director ejecuta lo que ordenó
        for o in (r.get("ordenes") or [])[:4]:
            if e["pausa"] and o["orden"] in ARRANQUE:
                continue  # ⏸️ con la pausa de Miguel, el informe no arranca ni retoma trabajo
            hechas.append(f"{ORDENES[o['orden']].split(':')[0]} → {ejecutar(oficina, o['orden'], o.get('motivo', ''), o.get('canal', ''), o.get('texto', ''))}")
    if hechas and hasattr(oficina, "avisar_jefe"):
        oficina.avisar_jefe("🎯 Director: " + " · ".join(hechas)[:600])
    nuevo["ordenes_hechas"] = hechas
    return nuevo


def reglas(oficina) -> list[str]:
    """Cada 10 min, sin gastar plan: lo obvio se destraba solo (con luz verde)."""
    from . import quienmato
    e = estado()
    if not e.get("autonomo", True):
        return []
    hechas = []

    def reciente(clave: str, horas: float = 1) -> bool:
        return any(clave in o["texto"] and time.time() - o["t"] < horas * 3600 for o in e["ordenes"])
    if e["pausa"]:  # ⏸️ Miguel pidió parar: nada de prender, retomar, reintentar ni pedir trabajo nuevo
        return []
    # ¿Quién MATÓ a…?: un paso agotó sus 3 intentos → otra ronda (máx. 1 por hora; solo si la oficina está prendida)
    cid = quienmato._caso_actual() if quienmato.estado().get("activa") and "expedientes" not in e["pausadas"] else None
    if cid:
        c = quienmato.caso(cid)
        fallas = [p for p in (c.get("pasos") or {}).values() if p.get("estado") == "error" and (p.get("intentos") or 0) >= 3]
        # 📛 tope diario de subidas de YouTube: reintentar antes de 24 h no sirve
        horas = 24 if any("exceeded the number of videos" in str(p.get("error") or "") for p in fallas) else 1
        if fallas and not reciente("Reintentar el paso", horas):
            hechas.append(ejecutar(oficina, "reintentar_quienmato", "un paso agotó sus 3 intentos", quien="reglas"))
    # 📦 siempre contenido: ¿Quién MATÓ a…? con pocos temas en fila → proponer más (máx. 1 vez cada 12 h)
    try:
        from . import expedientes_fabrica as fb
        if sum(1 for t in fb.temas() if t["estado"] == "pendiente") < 4 and permitido("expedientes") \
                and not any("Proponer temas" in o["texto"] and time.time() - o["t"] < 12 * 3600 for o in e["ordenes"]) and puede_gastar():
            hechas.append(ejecutar(oficina, "proponer_temas_quienmato", "quedan menos de 4 temas en fila", quien="reglas"))
    except Exception:  # noqa: BLE001
        pass
    # 📦 los canales de YouTube: si un canal permitido no tiene ideas ni videos en marcha → pedir ideas (máx. 1 vez cada 6 h)
    with oficina.lock:
        ideas = [i for i in oficina.propuestas if i.get("estado") == "pendiente"]
        marcha = [p for p in oficina.proyectos.values() if p["estado"] in ("produccion", "revision", "publicando")]
    for cat in ("fraudes", "apps"):
        if not permitido(cat) or any(categoria_canal(x.get("canal")) == cat for x in ideas + marcha):
            continue
        if not any(f"Pedir ideas" in o["texto"] and cat in o["texto"] and time.time() - o["t"] < 6 * 3600 for o in e["ordenes"]):
            hechas.append(ejecutar(oficina, "pedir_ideas", f"{CATEGORIAS[cat]} sin ideas ni videos en marcha ({cat})", canal=cat, quien="reglas"))
    ideas_ok = [i for i in ideas if categoria_canal(i.get("canal")) not in e["pausadas"]]  # ⏸️ las pausadas no cuentan
    if ideas_ok and not oficina.piloto and not any("piloto" in o["texto"] and time.time() - o["t"] < 24 * 3600 for o in e["ordenes"]):
        hechas.append(ejecutar(oficina, "piloto_on", "hay ideas esperando y el piloto estaba apagado", quien="reglas"))
    with oficina.lock:  # edificio: videos con error → continuar (máx. 1 por hora; las categorías pausadas no)
        errores = [p for p in oficina.proyectos.values() if p["estado"] == "error"]
    errores = [p for p in errores if categoria_canal(p.get("canal")) not in e["pausadas"]]
    if errores and not reciente("Continuar"):
        hechas.append(ejecutar(oficina, "continuar_todo", f"{len(errores)} video(s) del edificio con error", quien="reglas"))
    return hechas


def iniciar(oficina) -> None:
    """Un informe cada 4 horas (si hay plan); lo demás (prioridades y enfoque) actúa al momento."""
    def ciclo():
        time.sleep(60)
        try:  # 🛠️ ¿ya quedó instalado el arreglo que programé? (o el servidor regresó a la versión anterior)
            from . import director_chat, director_taller
            aviso = director_taller.revisar_instalacion()
            if aviso:
                director_chat.avisar(oficina, aviso)
        except Exception as exc:  # noqa: BLE001
            print(f"  · director (taller): {exc}", flush=True)
        time.sleep(60)
        vueltas = 0
        while True:
            try:
                if not oficina.demo:
                    reglas(oficina)          # cada 10 min, gratis
                    if vueltas % 18 == 0:    # cada 3 h, el cerebro (Opus, tu plan)
                        informe(oficina)
            except Exception as exc:  # noqa: BLE001
                print(f"  · director: {exc}", flush=True)
            vueltas += 1
            time.sleep(600)
    threading.Thread(target=ciclo, daemon=True).start()
