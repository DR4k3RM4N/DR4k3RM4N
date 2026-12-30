"""Oficina de agentes: tu equipo trabajando en una oficina pixel art que ves en el navegador.

    python oficina.py          # usa las APIs reales (Claude, Play Store, WordPress, YouTube)
    python oficina.py --demo   # simulación sin APIs para ver cómo funciona

Abre http://localhost:8765
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hmac
import json
import mimetypes
import random
import re
import shutil
import threading
import time
import uuid
import webbrowser
from zoneinfo import ZoneInfo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import requests

from agentes import chat_jefe
from agentes import claude as ia
from agentes import manual as manual_canal
from agentes import whatsapp as wa
from agentes import config
from agentes import editor, estilo
from agentes import expedientes
from agentes import telegram as tg

WEB = config.BASE / "oficina"
ESTADO = config.BASE / "oficina_estado.json"
PASEO = 6.0  # segundos que tarda un agente en ir a otro escritorio, hablar y volver

# Acceso y automatización (ver .env.example)
USUARIO = config.env("OFICINA_USUARIO", "jefe")
PASSWORD = config.env("OFICINA_PASSWORD")
URL_PUBLICA = config.env("OFICINA_URL")
# importante = ideas, videos listos, publicados y problemas · todo = también cada entrega entre agentes
NIVEL_AVISOS = config.env("AVISOS_NIVEL") or config.env("WHATSAPP_NIVEL", "importante")
IDEAS_HORA = config.env("IDEAS_HORA")          # ej. 09:00 — vacío = no buscar solas
IDEAS_ZONA = config.env("IDEAS_ZONA", "America/Mexico_City")
IDEAS_GUIA = config.env("IDEAS_GUIA")
# Oficina de TikTok Shop (ala derecha del edificio): corre aparte y se entra por aquí en /tiktok/
TIENDA_URL = config.env("TIENDA_URL", "http://127.0.0.1:8766").rstrip("/")
# Sala de edición (tercera oficina): tus compus editan en lugar del servidor. Se entra por aquí en /sala/
SALA_URL = config.env("SALA_URL", "http://127.0.0.1:8767").rstrip("/")
LIMPIAR_DIAS = int(config.env("LIMPIAR_DIAS", "2") or 2)  # 🧹 días que se guarda el video ya publicado
# Tope de gasto en Claude por día (USD). Al llegar, los agentes paran y Paola te avisa. 0 = sin tope.
LIMITE_DIARIO = float(config.env("LIMITE_DIARIO", "1") or 0)
REANUDAR_MAX = 2
ESTADO_TEXTO = {"produccion": "en producción", "publicando": "publicándose", "publicado": "publicado",
                "descartado": "descartado"}  # veces seguidas que la oficina retoma sola un video interrumpido
# 🚫 ⭐ Lista de deseos: temas que nunca se graban (se cambia en estilo → ajustes «deseos_prohibidas»)
DESEOS_PROHIBIDAS = ["casino", "slot", "777", "apuesta", "bet", "brazino", "draftea", "afun", "giros gratis", "ruleta",
                     "poker", "bingo", "prestamo", "credito", "loan", "cash max", "moneyman", "cushqui", "finanzas",
                     "credivenus", "vetafacil", "trading", "forex", "broker", "opciones binarias",
                     "caliente", "sports", "deportiv", "hard rock", "codere", "strendus", "playdoit", "betcris",
                     "winpot", "bono de bienvenida", "apuestas"]
DESEOS_PALABRA_COMPLETA = {"sports"}  # estas solo cuentan solas («sports», no «esports» ni «sportsfit»)
MOTIVO_PROHIBIDA = "regla: sin casinos/apuestas/préstamos/trading"
# 🐑 Los anuncios de préstamos no van a «Apps que sí pagan», pero sí son ideas para el canal de fraudes (Cuida Tu Lana)
CANAL_PRESTAMOS = "fraudes"
PRESTAMO_PALABRAS = ["prestamo", "prestamos", "credito", "creditos", "loan", "loans", "cash max", "cashmax", "moneyman",
                     "cushqui", "credivenus", "vetafacil", "mexdin"]
# casinos/apuestas/trading: si trae algo de esto no es préstamo («finanzas» sola no dice ni una cosa ni la otra)
DESEOS_NO_PRESTAMO = [p for p in DESEOS_PROHIBIDAS if p not in PRESTAMO_PALABRAS and p != "finanzas"]
PRESTAMO_GENERICAS = {"prestamo", "prestamos", "credito", "creditos", "loan", "loans", "dinero", "efectivo", "rapido",
                      "rapidos", "personal", "personales", "linea", "online", "instante", "app", "mexico", "de", "en",
                      "el", "la", "al", "y", "con", "sin", "tu"}  # no distinguen a una app de préstamos de otra

AGENTES = [
    # id, nombre, rol, color de ropa, peinado
    ("productora", "Paola", "Productora", "#e84d8a", "coleta"),
    ("investigador", "Iván", "Investigador", "#3b82f6", "lentes"),
    ("guionista", "Gabi", "Guionista", "#f59e0b", "rizos"),
    ("locutor", "Leo", "Locutor", "#8b5cf6", "audifonos"),
    ("disenadora", "Dani", "Diseñadora", "#10b981", "chongo"),
    ("editor", "Edu", "Editor de video", "#ef4444", "gorra"),
    ("redactora", "Rosa", "Redactora SEO", "#06b6d4", "largo"),
    ("community", "Carla", "Community manager", "#f97316", "bob"),
    ("jefe", "Tú", "Jefe", "#334155", "corto"),
]

ETAPA_AGENTE = {
    "investigar": "investigador", "guion": "guionista",
    "voz": "locutor", "miniatura": "disenadora", "video": "editor", "blog": "redactora",
    "publicar": "community",
}
ENTREGA = {  # qué se pasa al siguiente
    "investigador": "el expediente", "guionista": "el guion", "locutor": "la narración",
    "disenadora": "la miniatura", "editor": "el video", "redactora": "el post del blog",
    "community": "los enlaces", "productora": "el encargo",
}
FRASES = {
    "productora": ["Revisando tendencias en Play Store…", "Comparando descargas…", "Filtrando las que ya hicimos…"],
    "investigador": ["Leyendo reseñas de 1 estrella…", "Buscando en Reddit y Trustpilot…", "¿Quién es este desarrollador?",
                     "Revisando el pago mínimo…", "Armando el expediente…"],
    "guionista": ["Escribiendo el gancho…", "¿Cómo lo digo con humor?", "Ordenando las señales de alerta…", "Puliendo los títulos…"],
    "locutor": ["Mi mi mi mi… calentando la voz", "Grabando escena…", "Una más, con más energía"],
    "disenadora": ["Probando colores…", "Más grande el texto…", "Poniendo el sello"],
    "editor": ["Renderizando escenas…", "Sincronizando subtítulos…", "Mezclando la música…", "Exportando video…"],
    "redactora": ["Escribiendo para Google…", "Metiendo capturas en el post…", "Preguntas frecuentes…"],
    "community": ["Subiendo a YouTube…", "Publicando en el blog…", "Poniendo el video en el post…"],
}
ETAPAS_PROYECTO = ["investigar", "guion", "voz", "miniatura", "video", "blog", "revision", "publicar", "publicado"]
ACCION = {
    "ideas": "Buscar apps nuevas en Play Store", "investigar": "Investigar reseñas y evidencia",
    "guion": "Escribir el guion", "voz": "Narrar el guion", "miniatura": "Diseñar la miniatura",
    "video": "Editar el video", "blog": "Escribir el post del blog", "publicar": "Publicar en YouTube y el blog",
    "publicar_blog": "Subir el blog pendiente",
    "estilo_miniaturas": "Estudiar tus miniaturas", "estilo_blog": "Estudiar tus entradas del blog",
    "estilo_video": "Estudiar tu video de referencia",
    "estilo_manual": "Escribir el manual del canal", "analisis": "Ver y analizar un video que le pasaste",
}
QUE_ES = {"investigar": "el expediente de Iván", "guion": "el guion de Gabi", "voz": "la narración de Leo"}
ACTIVAS = ("esperando", "en_cola", "trabajando")


class Oficina:
    def __init__(self, demo: bool):
        self.demo = demo
        self.lock = threading.RLock()
        self.cambio = threading.Condition(self.lock)
        self.version = 0
        self.agentes = {
            a: {"id": a, "nombre": n, "rol": r, "color": c, "pelo": p, "estado": "libre",
                "ubicacion": "casa", "dice": "", "dice_t": 0, "proyecto": None}
            for a, n, r, c, p in AGENTES
        }
        self.turnos = {a: threading.Lock() for a in self.agentes}
        # Edu puede llevar varios videos: los manda a las compus de la sala (el servidor edita uno a la vez)
        self.turnos["editor"] = threading.BoundedSemaphore(5)
        datos = json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else {}
        self.propuestas = datos.get("propuestas", [])
        self.proyectos = datos.get("proyectos", {})
        self.preferencias = datos.get("preferencias", [])
        self.reglas = datos.get("reglas", [])  # 📌 lo que pediste "de ahora en adelante": Paola lo aplica siempre
        self.log = datos.get("log", [])
        for i, p in enumerate(sorted([p for p in self.propuestas if p["estado"] == "pendiente"], key=lambda p: p["creado"]), 1):
            p.setdefault("num", i)
        self.tareas = datos.get("tareas", [])
        self.por_reanudar = []
        en_espera = set()  # ⏸ tareas de videos que esperan tu compu con Claude: siguen esperando (no se cancelan)
        for p in self.proyectos.values():  # lo que quedó a medias al cerrar
            if p["estado"] == "produccion" and p.get("espera_compu"):
                p["espera_compu"]["listo"] = True  # la agenda lo retoma; no gasta reintentos
                en_espera.add(p["espera_compu"].get("tarea"))
            elif p["estado"] == "produccion" and p.get("reanudado", 0) < REANUDAR_MAX:
                p["reanudado"] = p.get("reanudado", 0) + 1
                self.por_reanudar.append(p["id"])
            elif p["estado"] == "produccion":
                p["estado"], p["error"] = "error", ("Se interrumpió varias veces seguidas (puede ser falta de memoria del "
                                                    "servidor). Revísalo y dale Reintentar.")
            elif p["estado"] == "publicando":
                p["estado"], p["error"] = "error", "Se interrumpió mientras se publicaba. Dale Reintentar."
        for t in self.tareas:
            if t["estado"] in ACTIVAS and t["id"] not in en_espera:
                t["estado"], t["error"] = "cancelada", "Se interrumpió al cerrar la oficina."
        self.ultima_busqueda = datos.get("ultima_busqueda", "")
        self.ideas_auto = bool(datos.get("ideas_auto", False))  # ideas solas cada mañana: apagado salvo que lo prendas
        self.piloto = bool(datos.get("piloto", False))  # 🚀 Paola arranca sola la mejor idea (tú solo revisas y publicas)
        self.deseos = datos.get("deseos", [])  # ⭐ apps que salieron en anuncios, para probarlas y grabarlas después
        self.ordenes_hechas = datos.get("ordenes_hechas", [])  # 📌 órdenes de una sola vez que ya se cumplieron
        self.gasto = datos.get("gasto", {})  # USD por día (AAAA-MM-DD)
        ia.al_gastar = self._gasto
        self.wa = datos.get("whatsapp", {"ultimo_entrante": 0, "numero": "", "vistos": []})
        self.chat_cola: list[tuple[float, str, bool, bool]] = []  # (cuándo, línea, importante, con botones)
        self.chat_lock = threading.Lock()
        self.tg_vistos: list[str] = []
        self._buzones: list[list[str]] = []  # 🎯 respuestas de Paola cuando el director le da una instrucción
        if wa.activo() or tg.activo():
            threading.Thread(target=self._chat_despachar, daemon=True).start()
        if tg.activo():
            threading.Thread(target=tg.escuchar, args=(self.recibir_telegram,), daemon=True).start()
        self.cupo_lleno: dict[str, float] = {}  # canal → hasta cuándo no intentar subir (límite de YouTube)
        self.tamp_agentes: dict[str, dict] = {}  # 🌮 quién del equipo de Tampiqueando trabaja y qué dice
        expedientes.al_cambiar = self._tocar  # 🕵️ Expedientes: la pantalla se actualiza cuando trabaja su equipo
        expedientes.al_avisar = self._aviso_expediente
        from agentes import quienmato
        quienmato.iniciar()  # 🕵️ la oficina nueva de ¿Quién MATÓ a…? (la fábrica vieja ya no arranca)
        from agentes import director
        director.iniciar(self)  # 🎯 el director de producción: prioridades, enfoque e informe
        threading.Thread(target=self._ambiente, daemon=True).start()
        threading.Thread(target=self._agenda, daemon=True).start()
        threading.Thread(target=self._ciclo_deseos, daemon=True).start()
        threading.Thread(target=self._ciclo_resultados, daemon=True).start()
        threading.Thread(target=self._arranque_deseos, daemon=True).start()  # junta las repetidas que ya había
        threading.Thread(target=self._ciclo_tampico, daemon=True).start()
        if self.por_reanudar:
            threading.Thread(target=self._reanudar, daemon=True).start()
        threading.Thread(target=self._ordenes_unicas, daemon=True).start()
        ia.antes_de_llamar = self._revisar_tope

    # 📌 Órdenes que Miguel pidió (por el chat con Claude) para hacerse UNA vez al actualizarse el servidor.
    ORDENES = [
        {"id": "2026-11-27-reeditar-lana", "nicho": "fraudes", "n": 3, "accion": "reeditar",
         "texto": "Con el estilo nuevo del canal (chat + recortes)."},
        {"id": "2026-11-27-reeditar-lana-v2", "nicho": "fraudes", "n": 3, "accion": "reeditar",
         "reemplaza": "2026-11-27-reeditar-lana",
         "texto": "Con el estilo del canal: el cel muestra lo que se va diciendo (reseñas, cifras, alertas)."},
    ]

    def _cumplir_orden(self, o: dict, ids: list[str]) -> None:
        """Cada video se rehace en cuanto termina lo que esté haciendo (hasta 6 h de espera)."""
        pendientes, limite = list(ids), time.time() + 6 * 3600
        while pendientes and time.time() < limite:
            for pid in list(pendientes):
                p = self.proyectos.get(pid)
                if not p or p["estado"] == "descartado":
                    pendientes.remove(pid)
                    continue
                if p["estado"] in ("produccion", "publicando"):
                    continue  # todavía va en lo anterior: espera
                r = self.accion_proyecto(pid, o["accion"], o["texto"])
                print(f"  · orden {o['id']}: {p['titulo']} → {r}", flush=True)
                pendientes.remove(pid)
            if pendientes:
                time.sleep(120)

    def _ordenes_unicas(self) -> None:
        time.sleep(90)  # que la oficina termine de arrancar
        if self.demo:
            return
        from agentes import canales as canales_mod
        for o in self.ORDENES:
            if o["id"] in self.ordenes_hechas:
                continue
            if any(x.get("reemplaza") == o["id"] and x["id"] not in self.ordenes_hechas for x in self.ORDENES):
                with self.lock:  # una orden más nueva hace lo mismo pero mejor: esta ya no se hace
                    self.ordenes_hechas.append(o["id"])
                    self._tocar()
                continue
            with self.lock:
                self.ordenes_hechas.append(o["id"])
                self._tocar()
            ids = {c["id"] for c in canales_mod.lista() if c.get("nicho") == o["nicho"]}
            with self.lock:  # los últimos publicados (aunque ahorita se estén rehaciendo por una orden anterior)
                hechos = sorted((p for p in self.proyectos.values() if (p.get("canal") or "principal") in ids
                                 and p.get("publicado_t") and p["estado"] != "descartado"),
                                key=lambda p: -(p.get("publicado_t") or 0))
            elegidos = hechos[:o["n"]]
            threading.Thread(target=self._cumplir_orden, args=(o, [p["id"] for p in elegidos]), daemon=True).start()
            if elegidos:
                self.avisar_jefe(f"🎬 Como pediste, Edu vuelve a editar con el estilo nuevo: "
                                 + ", ".join(p["titulo"] for p in elegidos)
                                 + ". Cuando queden, Carla sube los nuevos solos; los anteriores los borras tú (o dime «bórralos»).")

    # ---------- estado ----------
    def _tocar(self) -> None:
        with self.cambio:
            self.version += 1
            self.cambio.notify_all()
            ESTADO.write_text(json.dumps({
                "propuestas": self.propuestas[-200:], "proyectos": self.proyectos,
                "preferencias": self.preferencias[-30:], "reglas": self.reglas[-40:], "log": self.log[-300:],
                "ultima_busqueda": self.ultima_busqueda, "ideas_auto": self.ideas_auto, "piloto": self.piloto,
                "deseos": self.deseos[-300:], "tareas": self.tareas[-300:], "ordenes_hechas": self.ordenes_hechas[-50:],
                "gasto": dict(sorted(self.gasto.items())[-120:]),
                "whatsapp": {**self.wa, "vistos": self.wa.get("vistos", [])[-200:]},
            }, ensure_ascii=False, indent=1), encoding="utf-8")

    def snapshot(self) -> dict:
        with self.lock:
            return {"version": self.version, "demo": self.demo, "agentes": list(self.agentes.values()),
                    "propuestas": [p for p in self.propuestas if p["estado"] == "pendiente"],
                    "proyectos": sorted(self.proyectos.values(), key=lambda p: -p["creado"]),
                    "preferencias": self.preferencias[-10:], "reglas": self.reglas[-40:], "log": self.log[-150:],
                    "etapas": ETAPAS_PROYECTO, "ahora": time.time(), "gasto": self._resumen_gasto(),
                    "ideas_auto": {"activo": self.ideas_auto, "hora": IDEAS_HORA or ""}, "piloto": self.piloto,
                    "deseos": [d for d in self.deseos if d["estado"] == "pendiente"][-60:],
                    "deseos_por_dia": self.deseos_por_dia(),
                    "agenda": self._agenda_cache(),
                    "canales": self._canales(),
                    "lecciones": self._lecciones(),
                    "resultados": self._resultados(),
                    "publicar_solo": bool(estilo.cargar()["ajustes"].get("publicar_solo")),
                    "a_la_vez": self.a_la_vez(),
                    "version": self._version(),
                    "tampico": self._tampico_cuenta(), "tampico_agentes": list(self.tamp_agentes.values()),
                    "expedientes_agentes": expedientes.agentes(), "expedientes_tareas": expedientes.tareas(),
                    "tareas": [t for t in self.tareas[-250:] if t["estado"] in ACTIVAS]
                              + [t for t in self.tareas[-250:] if t["estado"] not in ACTIVAS][-120:]}

    def decir(self, agente: str, texto: str, al_log: bool = True) -> None:
        with self.lock:
            a = self.agentes[agente]
            a["dice"], a["dice_t"] = texto, time.time()
            if al_log:
                self.log.append({"t": time.time(), "quien": agente, "texto": texto})
            self._tocar()
        if al_log and NIVEL_AVISOS == "todo" and agente != "jefe":
            self.avisar_chat(agente, texto)

    def poner(self, agente: str, **campos) -> None:
        with self.lock:
            self.agentes[agente].update(campos)
            self._tocar()

    # ---------- chat con el jefe (WhatsApp y Telegram) ----------
    EMOJI = {"productora": "📋", "investigador": "🔎", "guionista": "✍️", "locutor": "🎙️", "disenadora": "🎨",
             "editor": "🎬", "redactora": "📝", "community": "📤"}

    def avisar_chat(self, agente: str, texto: str, importante: bool = False, botones: bool = False) -> None:
        """Pone un aviso en la cola; se juntan varios en un solo mensaje (en WhatsApp cada mensaje cuesta)."""
        if not (wa.activo() or tg.activo()):
            return
        a = self.agentes.get(agente, {})
        linea = f"{self.EMOJI.get(agente, '💬')} *{a.get('nombre', agente)}*: {texto}"
        with self.chat_lock:
            if any(texto in l for _, l, _, _ in self.chat_cola):
                return
            self.chat_cola.append((time.time(), linea, importante, botones))

    def _aviso_expediente(self, nombre: str, texto: str) -> None:
        """🕵️ Aviso del equipo de Expedientes por Telegram/WhatsApp (se junta con los demás avisos)."""
        if not (wa.activo() or tg.activo()):
            return
        with self.chat_lock:
            self.chat_cola.append((time.time(), f"🕵️ *{nombre}*: {texto}", True, False))

    def _chat_despachar(self) -> None:
        while True:
            time.sleep(3)
            with self.chat_lock:
                if not self.chat_cola:
                    continue
                primero = self.chat_cola[0][0]
                urgente = any(imp for _, _, imp, _ in self.chat_cola)
                if time.time() - primero < (6 if urgente else 60):
                    continue
                lineas = [l for _, l, _, _ in self.chat_cola]
                con_botones = any(b for _, _, _, b in self.chat_cola)
                self.chat_cola.clear()
            texto = "\n\n".join(lineas)
            if URL_PUBLICA:
                texto += f"\n\n👉 {URL_PUBLICA}"
            if wa.activo():
                self._wa_enviar(texto)
            if tg.activo():
                self._tg_enviar(texto, tg.botones_ideas(self._pendientes()) if con_botones else None)

    def _tg_enviar(self, texto: str, botones=None, teclado: bool = False) -> None:
        try:
            tg.enviar(texto, botones=botones, teclado=teclado)
        except Exception as exc:  # noqa: BLE001
            print(f"aviso: Telegram: {exc}", flush=True)
            with self.lock:
                self.log.append({"t": time.time(), "quien": "productora", "texto": f"⚠️ No pude mandarte Telegram: {exc}"})
                self._tocar()

    def delegar_paola(self, texto: str) -> str:
        """🎯→🗣️ El director le pasa una instrucción a Paola (su cerebro de acciones). Regresa lo que contestó."""
        buzon: list[str] = []
        self._buzones.append(buzon)
        try:
            self._atender("director", {"id": uuid.uuid4().hex, "texto": texto, "tipo": "text"})
        finally:
            self._buzones.remove(buzon)
        return " · ".join(buzon)

    def _al_director(self, canal: str, mensaje: dict) -> None:
        """📱 Tu mensaje va al director: avisa que ya lo está viendo, investiga y contesta por el mismo lado."""
        from agentes import director_chat
        with self.lock:
            self.log.append({"t": time.time(), "quien": "jefe", "texto": f"🎯 {mensaje['texto']}"})
            self._tocar()
        self._responder(canal, "Va, jefe, déjame revisar…", director=True)
        r = director_chat.contestar(self, mensaje["texto"], canal)
        self._responder(canal, r["respuesta"], director=True)

    def _responder(self, canal: str, texto: str, botones=None, teclado: bool = False, director: bool = False) -> None:
        if canal == "director":  # 🎯 Paola le contesta al director (no a ti)
            for b in self._buzones:
                b.append(texto.replace("*", "")[:300])
            with self.lock:
                self.log.append({"t": time.time(), "quien": "productora", "texto": "🎯 " + texto.replace("*", "")})
                self._tocar()
            return
        if director and canal not in ("whatsapp", "telegram"):
            return  # la página del director ya lo ve en su propio chat
        if director:
            texto = "🎯 *Director:* " + texto
        if canal == "oficina":  # 💻 el chat de la oficina: Paola contesta ahí mismo
            with self.lock:
                self.log.append({"t": time.time(), "quien": "productora", "texto": texto.replace("*", "")})
                self._tocar()
            return
        if canal == "telegram":
            self._tg_enviar(texto, botones, teclado)
        else:
            self._wa_enviar(texto)

    def _wa_enviar(self, texto: str) -> None:
        para = self.wa.get("numero") or wa.JEFE
        try:
            if time.time() - self.wa.get("ultimo_entrante", 0) < 23.5 * 3600:
                wa.enviar_texto(para, texto)
            else:  # fuera de la ventana de 24 h, WhatsApp solo deja mandar una plantilla aprobada
                wa.enviar_plantilla(para, texto)
        except Exception as exc:  # noqa: BLE001
            print(f"aviso: WhatsApp: {exc}", flush=True)
            with self.lock:
                self.log.append({"t": time.time(), "quien": "productora", "texto": f"⚠️ No pude mandarte WhatsApp: {exc}"})
                self._tocar()

    def _pendientes(self) -> list[dict]:
        return sorted([p for p in self.propuestas if p["estado"] == "pendiente"], key=lambda p: p["creado"])

    def _lista_ideas(self) -> str:
        ideas = self._pendientes()
        if not ideas:
            return "No hay ideas pendientes."
        return "\n".join(f"*{p.get('num', i)}.* {p['titulo']} — {p.get('angulo', '')}" for i, p in enumerate(ideas[:12], 1))

    def _resumen_estado(self) -> str:
        lineas = []
        with self.lock:
            activos = [p for p in self.proyectos.values() if p["estado"] in ("produccion", "publicando")]
            for p in activos:
                trabajando = [t for t in self.tareas if t["proyecto"] == p["id"] and t["estado"] == "trabajando"]
                quien = ", ".join(f"{self.agentes[t['agente']]['nombre']} ({t['accion'].lower()})" for t in trabajando)
                lineas.append(f"🎞️ *{p['titulo']}*: {quien or 'pasando de un escritorio a otro'}")
            revision = [p["titulo"] for p in self.proyectos.values() if p["estado"] == "revision" and not p.get("cupo")]
            errores = [p["titulo"] for p in self.proyectos.values() if p["estado"] == "error"]
            ideas = len(self._pendientes())
            gasto = self._resumen_gasto()
        if not lineas:
            lineas.append("Nadie está produciendo ahorita ☕")
        if revision:
            lineas.append("👀 Esperan tu revisión: " + ", ".join(revision))
        if errores:
            lineas.append("⚠️ Con problema: " + ", ".join(errores))
        if ideas:
            lineas.append(f"💡 {ideas} ideas esperan tu opinión (escribe *pendientes*)")
        lineas.append(f"💰 Hoy van ${gasto['hoy']:.2f} · mes ${gasto['mes']:.2f}")
        return "\n".join(lineas)

    def recibir_whatsapp(self, mensaje: dict) -> None:
        """Un mensaje tuyo por WhatsApp."""
        with self.lock:
            if mensaje["id"] in self.wa.setdefault("vistos", []):
                return  # Meta a veces reenvía el mismo aviso
            self.wa["vistos"] = (self.wa["vistos"] + [mensaje["id"]])[-200:]
            if not wa.es_el_jefe(mensaje["de"]):  # 🌮 ¿un negocio de Tampiqueando contestando?
                from agentes import tampico
                threading.Thread(target=tampico.respuesta_negocio, args=(mensaje, self._aviso_tampico), daemon=True).start()
                return
            self.wa["ultimo_entrante"], self.wa["numero"] = time.time(), mensaje["de"]
            self._tocar()
        self._atender("whatsapp", mensaje)

    def recibir_telegram(self, mensaje: dict) -> None:
        """Un mensaje (o botón) tuyo por Telegram. tg.escuchar ya filtró que seas tú."""
        with self.lock:
            if mensaje["id"] in self.tg_vistos:
                return
            self.tg_vistos = (self.tg_vistos + [mensaje["id"]])[-200:]
        self._atender("telegram", mensaje)

    BOTONES_FIJOS = {"💡 pendientes": "pendientes", "📊 ¿cómo van?": "¿cómo van?", "🔍 buscar ideas": "ideas",
                     "❓ ayuda": "ayuda", "/start": "ayuda", "/ayuda": "ayuda", "/help": "ayuda",
                     "/pendientes": "pendientes", "/estado": "estado", "/ideas": "ideas"}

    def _atender(self, canal: str, mensaje: dict) -> None:
        """Lo que escribes por chat: se entiende (comandos o Haiku) y se ejecuta."""
        icono = {"telegram": "✈️", "oficina": "💻", "director": "🎯"}.get(canal, "📱")
        with self.lock:
            self.log.append({"t": time.time(), "quien": "jefe", "texto": f"{icono} {mensaje['texto'] or '(' + str(mensaje['tipo']) + ')'}"})
            self._tocar()
        if not mensaje["texto"]:
            return self._responder(canal, "Por ahora solo entiendo mensajes de texto 🙂")
        if canal in ("whatsapp", "telegram"):  # 📱 ¿con quién quieres hablar? (por defecto, con el director)
            from agentes import director
            crudo = mensaje["texto"].strip()
            if crudo.lower().startswith("paola"):
                mensaje = {**mensaje, "texto": crudo[5:].lstrip(" :,") or "ayuda"}  # «Paola, …» → con Paola
            elif director.estado().get("con_quien", "director") == "director" or crudo.lower().startswith("director"):
                with self.lock:
                    if self.log and self.log[-1].get("quien") == "jefe":
                        self.log.pop()  # el director lo anota con su icono
                threading.Thread(target=self._al_director, args=(canal, mensaje), daemon=True).start()
                return
        texto_jefe = self.BOTONES_FIJOS.get(mensaje["texto"].strip().lower(), mensaje["texto"])
        if texto_jefe == "ayuda":
            return self._responder(canal, chat_jefe.AYUDA, teclado=True)
        from agentes import analizar_video
        videos_link = [u for u in analizar_video.enlaces(texto_jefe) if analizar_video.es_video(u)]
        if videos_link:  # 🎬 le pasaste un video: Paola lo ve, lo transcribe y te dice qué tiene
            pregunta = texto_jefe
            for u in videos_link:
                pregunta = pregunta.replace(u, " ")
            self._responder(canal, f"🎬 Voy a ver {'el video' if len(videos_link) == 1 else f'los {len(videos_link)} videos'}: "
                                   "lo bajo, lo transcribo y reviso sus imágenes. Tardo unos minutos.")
            for u in videos_link[:3]:
                threading.Thread(target=self._analizar_video, args=(canal, u, " ".join(pregunta.split())),
                                 daemon=True).start()
            return
        ideas = self._pendientes()
        ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = None, "whatsapp", None
        try:
            from agentes import canales as canales_mod
            videos = sorted(self.proyectos.values(), key=lambda p: -p["creado"])
            with self.lock:
                platica = [m for m in self.log if m.get("quien") in ("jefe", "productora")][-13:-1]
                deseos = [d for d in self.deseos if d["estado"] == "pendiente"][-60:]
            plan = chat_jefe.interpretar(texto_jefe, ideas, videos, canales_mod.lista(), platica, deseos)
        except Exception as exc:  # noqa: BLE001
            return self._responder(canal, f"No te entendí bien ({exc}). Escribe *ayuda* para ver qué puedo hacer.")
        partes = [plan["respuesta"]] if plan.get("respuesta") else []
        for acc in plan.get("acciones", []):
            tipo, n, texto = acc["tipo"], acc.get("numero", 0), acc.get("texto", "")
            idea = next((p for p in ideas if p.get("num") == n), None)
            if tipo in ("aprobar", "rechazar", "comentar"):
                if not n:  # sin número no es sobre una idea (Paola ya contestó en su respuesta)
                    continue
                if not idea:
                    partes.append(f"No encontré la idea {n}. Escribe *pendientes* para ver la lista.")
                    continue
                if tipo == "comentar" and not texto:
                    continue
                r = self.responder_idea(idea["id"], tipo, texto)
                verbo = {"aprobar": "✅ Arrancamos con", "rechazar": "🗑️ Descartada:", "comentar": "💬 Anotado sobre"}[tipo]
                partes.append(f"{verbo} *{idea['titulo']}*" if "error" not in r else f"{idea['titulo']}: {r['error']}")
            elif tipo == "pedir_ideas":
                self.pedir_ideas(texto)
                partes.append("🔍 Voy a buscar ideas" + (f" de {texto}" if texto else "") + ". Te escribo cuando las tenga.")
            elif tipo == "corregir" and texto:  # 📚 que el error no se repita
                from agentes import lecciones
                agente = acc.get("agente") or "todos"
                l = lecciones.agregar(agente, texto, acc.get("canal") or "")
                quien = lecciones.AGENTES.get(l["agente"], "El equipo")
                partes.append(f"📚 Anotado para {quien}: «{l['texto']}». Ya no se repite.")
                with self.lock:
                    self.log.append({"t": time.time(), "quien": l["agente"] if l["agente"] in self.agentes else "productora",
                                     "texto": f"📚 Aprendí: {l['texto']}"})
                    self._tocar()
            elif tipo == "cambios" and texto:  # rehacer un video con tu cambio
                video = videos[n - 1] if 0 < n <= len(videos) else None
                if not video:
                    partes.append(f"No encontré el video {n}.")
                elif video["estado"] in ("revision", "error"):
                    r = self.accion_proyecto(video["id"], "cambios", texto)
                    partes.append(f"✏️ Rehago *{video['titulo']}* con tu cambio." if "error" not in r
                                  else f"{video['titulo']}: {r['error']}")
                else:
                    partes.append(f"*{video['titulo']}* ya está {ESTADO_TEXTO.get(video['estado'], video['estado'])}: "
                                  "no lo puedo rehacer, pero anoté la corrección para los que siguen.")
            elif tipo in ("publicar", "reintentar", "descartar"):  # 📤 todo desde el chat
                buscado = {"publicar": ("revision",), "reintentar": ("error",), "descartar": ("revision", "error")}[tipo]
                if n:
                    elegidos = [videos[n - 1]] if 0 < n <= len(videos) else []
                elif tipo == "descartar":
                    elegidos = []  # descartar siempre pide número: no se tira todo por accidente
                else:
                    elegidos = [v for v in videos if v["estado"] in buscado]
                if not elegidos:
                    partes.append("No encontré videos para eso. Escribe *¿cómo van?* para ver la lista.")
                hechos, fallas = [], []
                for v in elegidos:
                    if v["estado"] not in buscado:
                        fallas.append(f"{v['titulo']} ({ESTADO_TEXTO.get(v['estado'], v['estado'])})")
                        continue
                    priv = texto if texto in ("public", "unlisted", "private") else "public"
                    r = self.accion_proyecto(v["id"], tipo, "", int(v.get("titulo_n") or 1), priv if tipo == "publicar" else "")
                    (fallas if "error" in r else hechos).append(v["titulo"])
                verbo = {"publicar": "📤 Carla está subiendo", "reintentar": "🔁 Reintento", "descartar": "🗑️ Descartado"}[tipo]
                if hechos:
                    partes.append(f"{verbo}: " + ", ".join(f"*{t}*" for t in hechos)
                                  + (". Si son públicos, se programan en la 📅 agenda y te aviso cada uno." if tipo == "publicar" else ""))
                if fallas:
                    partes.append("No se pudo con: " + ", ".join(fallas))
            elif tipo in ("reeditar", "rehacer", "borrar_youtube"):  # 🔁 videos ya hechos o publicados
                nums = [x for x in (acc.get("numeros") or []) if x] or ([n] if n else [])
                elegidos = [videos[x - 1] for x in nums if 0 < x <= len(videos)]
                if not elegidos:
                    partes.append("No supe a qué videos te refieres; dime sus nombres o números.")
                    continue
                if tipo == "borrar_youtube" and not re.search(r"borr|elimin|quit|baj|reemplaz", texto_jefe, re.I):
                    partes.append("Para borrar de YouTube necesito que me lo digas claro (por ejemplo: «borra el 3»).")
                    continue
                hechos, fallas = [], []
                for v in elegidos:
                    r = self.accion_proyecto(v["id"], tipo, texto, reemplazar=bool(acc.get("reemplazar")))
                    (fallas if "error" in r else hechos).append(v["titulo"] if "error" not in r else f"{v['titulo']} ({r['error']})")
                verbo = {"reeditar": "🎬 Edu vuelve a editar", "rehacer": "✏️ Rehago desde el guion",
                         "borrar_youtube": "🗑️ Borrando de YouTube"}[tipo]
                if hechos:
                    extra = ""
                    if tipo != "borrar_youtube":
                        extra = (". Cuando queden, Carla sube los nuevos con la misma fecha"
                                 + (" y borra los anteriores de YouTube." if acc.get("reemplazar") else "; los anteriores los borras tú (o dime «bórralos»)."))
                    partes.append(f"{verbo}: " + ", ".join(f"*{t}*" for t in hechos) + extra)
                if fallas:
                    partes.append("No se pudo con: " + ", ".join(fallas))
            elif tipo == "quitar_deseos":  # ⭐ limpiar la lista de deseos
                with self.lock:
                    pendientes = [d for d in self.deseos if d["estado"] == "pendiente"][-60:]
                    quitados = [pendientes[x - 1] for x in (acc.get("numeros") or []) if 0 < x <= len(pendientes)]
                    for d in quitados:
                        d["estado"] = "descartado"
                    self._tocar()
                partes.append(("⭐ Quité de tu lista de deseos: " + ", ".join(d["nombre"] for d in quitados)) if quitados
                              else "No encontré apps así en tu lista de deseos.")
            elif tipo == "piloto":
                with self.lock:
                    self.piloto = texto.lower() in ("on", "si", "sí", "prender", "true", "1")
                    self._tocar()
                partes.append("🚀 Piloto automático " + ("prendido: Paola arranca solas las mejores ideas." if self.piloto
                                                          else "apagado: nada arranca sin que tú digas."))
            elif tipo == "grabar_app" and texto:  # 📱 el robot usa y graba esa app en tu cel
                partes.append(self.grabar_app(texto, ya_instalada=bool(n), canal=acc.get("canal") or ""))
            elif tipo == "miniaturas":  # 🖼️ Carla vuelve a poner las miniaturas que faltan en YouTube
                video = videos[n - 1] if 0 < n <= len(videos) else None
                threading.Thread(target=self.poner_miniaturas_faltantes, args=(canal, video["id"] if video else None),
                                 daemon=True).start()
                partes.append("🖼️ Carla ya está poniendo las miniaturas que faltan; te digo cómo le fue.")
            elif tipo == "estado":
                partes.append(self._resumen_estado())
            elif tipo == "pendientes":
                revision = [p["titulo"] for p in self.proyectos.values() if p["estado"] == "revision" and not p.get("cupo")]
                partes.append("💡 *Ideas:*\n" + self._lista_ideas()
                              + ("\n\n👀 *Para revisar en la oficina:* " + ", ".join(revision) if revision else ""))
        texto = "\n\n".join(x for x in partes if x) or "👍"
        pidio_lista = any(a["tipo"] == "pendientes" for a in plan.get("acciones", []))
        if pidio_lista and URL_PUBLICA:
            texto += f"\n\n👉 {URL_PUBLICA}"
        botones = tg.botones_ideas(self._pendientes()) if canal == "telegram" and pidio_lista and self._pendientes() else None
        self._responder(canal, texto, botones)

    def grabar_app(self, nombre: str, ya_instalada: bool = False, canal: str = "") -> str:
        """📱 «Graba esta app»: el robot la abre en tu cel (desde el inicio si ya la tienes), la usa, la graba, le pica a
        los anuncios de apps de dinero (→ lista de deseos) y el equipo arma el video con esa grabación."""
        from agentes import canales as canales_mod, prueba as prueba_mod
        if not prueba_mod.celular_disponible():
            return ("📱 No veo tu cel listo en la sala (o la compu está ocupada con otra prueba). Revisa en la pestaña "
                    "Sala que salga 📱 con su modelo junto a tu compu y vuelve a pedírmelo.")
        canal = canal if canal and canales_mod.existe(canal) else canales_mod.PRINCIPAL

        def trabajar():
            from agentes import buscador
            app = None
            try:
                app = buscador.encontrar_app(nombre, set())
            except Exception as exc:  # noqa: BLE001
                print(f"aviso: grabar_app {nombre}: {exc}")
            if not app:  # no está en Play Store (APK que instalaste tú): se graba y se investiga por nombre
                app = buscador.fuera_de_play(nombre) or {"app_id": "web:" + re.sub(r"[^a-z0-9]+", "-", nombre.lower()).strip("-")[:50],
                                                         "titulo": nombre, "fuera_de_play": True}
            self.iniciar_proyecto({"app_id": app["app_id"], "titulo": app["titulo"],
                                   "angulo": f"Probé {app['titulo']}: ¿paga o es estafa?", "canal": canal,
                                   "fuera_de_play": bool(app.get("fuera_de_play")), "ya_instalada": ya_instalada,
                                   "grabar_cel": True},
                                  notas="El jefe pidió que el robot probara y grabara esta app en su celular: el video se "
                                        "basa en esa prueba.")
            self.decir("productora", f"📱 Arrancamos con {app['titulo']}: el robot la abre en tu cel y la graba.")

        threading.Thread(target=trabajar, daemon=True).start()
        return (f"📱 Va: el robot {'abre' if ya_instalada else 'instala y abre'} «{nombre}» en tu cel, la usa unos minutos, "
                "la graba y le pica a los anuncios de apps de dinero (van a tu ⭐ lista de deseos). Luego el equipo arma "
                "el video. Mira el avance en la pestaña Sala.")

    def analizar_archivo(self, archivo: Path, pregunta: str) -> None:
        """📎 Le subiste un video al chat: Paola lo ve completo."""
        with self.lock:
            self.log.append({"t": time.time(), "quien": "jefe",
                             "texto": f"📎 {re.sub(r'^\d{8}_\d{6}_', '', archivo.name)}" + (f" — {pregunta}" if pregunta else "")})
            self._tocar()
        self._responder("oficina", "🎬 Voy a ver tu video: lo transcribo y reviso sus imágenes. Tardo unos minutos.")
        try:
            self._analizar_video("oficina", "", pregunta, archivo)
        finally:
            archivo.unlink(missing_ok=True)

    def _analizar_video(self, canal: str, url: str, pregunta: str, archivo: Path | None = None) -> None:
        from agentes import analizar_video
        t = self.nueva_tarea("productora", "analisis", titulo=f"Ver video: {(url or archivo.name)[:60]}")
        ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = None, "analisis", t
        self.tarea(t, estado="trabajando", inicio=time.time())
        self.poner("productora", estado="trabajando")
        try:
            r = analizar_video.analizar(url, pregunta, archivo=archivo)
        except Exception as exc:  # noqa: BLE001
            self.tarea(t, estado="fallo", fin=time.time(), error=str(exc)[:300])
            self.poner("productora", estado="libre")
            return self._responder(canal, f"No pude analizar ese video: {exc}")
        self.tarea(t, estado="hecha", fin=time.time(), resultado=r["titulo"][:80])
        self.poner("productora", estado="libre")
        texto = r["texto"]
        if canal != "oficina" and r["transcripcion"]:  # fuera de la oficina, el enlace completo
            texto = texto.replace(r["transcripcion"], (URL_PUBLICA.rstrip("/") + r["transcripcion"]) if URL_PUBLICA
                                  else "(la tienes en la oficina, en el chat)")
        self._responder(canal, texto)

    def chat_oficina(self, texto: str) -> None:
        """💻 Lo que escribes en el chat de la oficina (igual que por Telegram/WhatsApp)."""
        self._atender("oficina", {"id": uuid.uuid4().hex, "texto": texto, "tipo": "text"})

    def _reanudar(self) -> None:
        """Al prender la oficina: sigue los videos que se quedaron a medias, sin repetir lo ya hecho."""
        time.sleep(5)
        for app_id in self.por_reanudar:
            p = self.proyectos[app_id]
            hechas = {e for e, est in (p.get("etapas") or {}).items() if est == "hecha"}
            self.decir("productora", f"Retomo {p['titulo']} donde se quedó (intento {p['reanudado']} de {REANUDAR_MAX}).")
            threading.Thread(target=self._producir, args=(app_id, p.get("notas", ""), None, hechas), daemon=True).start()

    def _revisar_tope(self) -> None:
        """Lo llama agentes/claude.py antes de cada llamada: si ya se gastó el tope de hoy, no deja seguir."""
        if not LIMITE_DIARIO:
            return
        hoy = self._resumen_gasto()["hoy"]
        if hoy < LIMITE_DIARIO:
            return
        dia = self._hoy()
        if getattr(self, "_tope_avisado", "") != dia:
            self._tope_avisado = dia
            self.avisar_chat("productora", f"Llegamos al tope de gasto de hoy (${LIMITE_DIARIO:.2f}). Paramos para no gastar "
                                           "de más; mañana seguimos, o súbelo con LIMITE_DIARIO en .env.", importante=True)
        raise ia.ErrorIA(f"Se alcanzó el tope de gasto de hoy (${LIMITE_DIARIO:.2f}). Dale Reintentar mañana o sube "
                         "LIMITE_DIARIO en .env.")

    def _hoy(self) -> str:
        return dt.datetime.now(ZoneInfo(IDEAS_ZONA)).date().isoformat()

    def _gasto(self, proyecto, etapa, modelo, usd, entrada, salida, que: str = "") -> None:
        """Lo llama agentes/claude.py después de cada llamada: suma al video, a la tarea y al día."""
        with self.lock:
            dia = self._hoy()
            self.gasto[dia] = self.gasto.get(dia, 0) + usd
            t = getattr(ia.contexto, "tarea", None)
            if t is not None:
                t["costo"] = t.get("costo", 0) + usd
                t["modelo"] = modelo
                t.setdefault("llamadas", []).append({"que": que or etapa, "modelo": modelo, "costo": usd,
                                                     "entrada": entrada, "salida": salida})
                t["llamadas"] = t["llamadas"][-8:]
            p = self.proyectos.get(proyecto) if proyecto else None
            if p is not None:
                p["costo"] = p.get("costo", 0) + usd
                costos = p.setdefault("costos", {})
                costos[etapa or "otro"] = costos.get(etapa or "otro", 0) + usd
            self._tocar()

    def _resumen_gasto(self) -> dict:
        hoy = self._hoy()
        mes = hoy[:7]
        return {"hoy": round(self.gasto.get(hoy, 0), 4),
                "mes": round(sum(v for k, v in self.gasto.items() if k.startswith(mes)), 4), "tope": LIMITE_DIARIO,
                "plan": ia.usar_suscripcion()}

    def nueva_tarea(self, agente: str, etapa: str, proyecto: str | None = None, titulo: str = "") -> dict:
        t = {"id": uuid.uuid4().hex[:8], "agente": agente, "etapa": etapa, "accion": ACCION.get(etapa, etapa),
             "proyecto": proyecto, "titulo": titulo, "estado": "esperando", "espera": "",
             "creado": time.time(), "inicio": None, "fin": None, "error": None}
        with self.lock:
            self.tareas.append(t)
            self._tocar()
        return t

    def tarea(self, t: dict, **campos) -> None:
        with self.lock:
            t.update(campos)
            self._tocar()

    def _ambiente(self) -> None:
        """Mientras trabajan, los agentes comentan lo que hacen (sin llenar el chat)."""
        while True:
            time.sleep(7)
            with self.lock:
                for a in self.agentes.values():
                    if a["estado"] == "trabajando" and a["ubicacion"] == "casa" and a["id"] in FRASES and a["id"] != "editor":
                        a["dice"], a["dice_t"] = random.choice(FRASES[a["id"]]), time.time()
                self._tocar()

    def _agenda(self) -> None:
        """Cada minuto: ¿toca la búsqueda diaria de ideas? Cada hora: limpiar videos viejos."""
        ultima_limpieza = 0.0
        while True:
            time.sleep(60)
            try:
                if IDEAS_HORA and self.ideas_auto:
                    ahora = dt.datetime.now(ZoneInfo(IDEAS_ZONA))
                    hoy = ahora.date().isoformat()
                    hh, _, mm = IDEAS_HORA.partition(":")
                    minutos = ahora.hour * 60 + ahora.minute - (int(hh) * 60 + int(mm or 0))
                    if 0 <= minutos < 120 and self.ultima_busqueda != hoy:
                        self.ultima_busqueda = hoy
                        self._tocar()
                        from agentes import canales
                        for c in canales.lista():  # cada canal conectado recibe sus ideas de la mañana
                            if c["id"] == canales.PRINCIPAL or canales.conectado(c["id"]):
                                self.pedir_ideas(IDEAS_GUIA if c["id"] == canales.PRINCIPAL else "", c["id"])
                if time.time() - ultima_limpieza > 3600:
                    ultima_limpieza = time.time()
                    self.limpiar()
                if int(time.time() / 60) % 10 == 0:  # ⏳ videos esperando cupo de YouTube
                    self._reintentar_cupo()
                    try:  # 🐑 una sola vez: miniaturas nuevas de Cuida Tu Lana en lo ya subido
                        self._miniaturas_lana()
                    except Exception as exc:  # noqa: BLE001
                        print(f"aviso: miniaturas de Cuida Tu Lana: {exc}")
                    self._reintentar_busqueda()  # 🔎 los que tronaron porque no servía la búsqueda en internet
                self._reanudar_espera_compu()  # ⏸ videos esperando tu compu para editarse
            except Exception as exc:  # noqa: BLE001 — la agenda nunca debe morir
                print(f"aviso: agenda: {exc}")

    def _miniaturas_lana(self) -> None:
        """🐑 Orden de una vez (Miguel, dic 2026): a los videos de Cuida Tu Lana ya subidos, desde el de MoneyMan,
        se les cambia la miniatura (capturas del video) por la del diseño del canal (logo + nombre + gancho + Lanudo).
        Avanza de a poco cada 10 min; los que fallan se reintentan; al terminar no vuelve a correr."""
        import shutil as _sh

        import canal as canal_mod
        from agentes import canales, youtube

        f = config.BASE / ("orden_miniaturas_lana_demo.json" if self.demo else "orden_miniaturas_lana.json")
        orden = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"hasta": time.time(), "hechos": []}
        if orden.get("listo"):
            return
        fraudes = {c["id"] for c in canales.lista() if c.get("nicho") == "fraudes" or c["id"] == "fraudes" or "lana" in str(c.get("nombre", "")).lower()}
        with self.lock:
            suyos = [p for p in self.proyectos.values()
                     if p["estado"] == "publicado" and (p.get("publicado") or {}).get("youtube")
                     and canal_mod._canal_de(p["id"]) in fraudes and (p.get("publicado_t") or 0) <= orden["hasta"]]
        llave = lambda x: re.sub(r"[^a-z0-9]", "", str(x or "").lower())  # noqa: E731
        mm = [p for p in suyos if "moneyman" in llave(p["id"]) or "moneyman" in llave(p.get("titulo"))]
        desde = min((p.get("publicado_t") or 0) for p in mm) if mm else 0
        pendientes = [p for p in suyos if (p.get("publicado_t") or 0) >= desde and p["id"] not in orden["hechos"]]
        for p in pendientes[:6]:  # de a poco: YouTube limita los cambios de miniatura
            carpeta = config.SALIDA / p["id"]
            guion = json.loads((carpeta / "guion.json").read_text(encoding="utf-8")) if (carpeta / "guion.json").exists() else {}
            leer = lambda n: json.loads((carpeta / n).read_text(encoding="utf-8")) if (carpeta / n).exists() else {}  # noqa: E731
            if not guion:
                orden["hechos"].append(p["id"])
                continue
            opciones = canal_mod.miniaturas_marca(carpeta, leer("ficha.json"), leer("imagenes.json"), guion,
                                                   canal_mod._canal_de(p["id"]))
            minis = leer("miniaturas.json") or {}
            elegida = min(int(minis.get("elegida") or 0), len(opciones) - 1)  # la que va con el título publicado
            if (carpeta / "miniatura.jpg").exists() and not (carpeta / "miniatura-captura.jpg").exists():
                _sh.copyfile(carpeta / "miniatura.jpg", carpeta / "miniatura-captura.jpg")  # respaldo de la vieja
            _sh.copyfile(carpeta / opciones[elegida]["archivo"], carpeta / "miniatura.jpg")
            (carpeta / "miniaturas.json").write_text(json.dumps({**minis, "opciones": opciones, "elegida": elegida,
                                                                  "razon": "Diseño de Cuida Tu Lana"}, ensure_ascii=False, indent=2),
                                                     encoding="utf-8")
            pub = p["publicado"]
            try:
                if not self.demo:
                    youtube.poner_miniatura(pub["youtube"], carpeta / "miniatura.jpg", canal=pub.get("canal") or p.get("canal") or canal_mod._canal_de(p["id"]))
            except Exception as exc:  # noqa: BLE001 — se reintenta en la siguiente vuelta
                print(f"aviso: miniatura nueva de {p.get('titulo')}: {exc}")
                if "uploadRateLimitExceeded" in str(exc) or "rate" in str(exc).lower():
                    break
                continue
            orden["hechos"].append(p["id"])
            with self.lock:
                self.log.append({"t": time.time(), "quien": "community", "texto": f"🖼️ Miniatura nueva: {p.get('titulo')}"})
                self._tocar()
        orden["listo"] = all(p["id"] in orden["hechos"] for p in pendientes)
        f.write_text(json.dumps(orden, ensure_ascii=False, indent=2), encoding="utf-8")
        if orden["listo"] and pendientes:
            self.avisar_chat("community", f"🐑 Listo jefe: les cambié la miniatura a {len(orden['hechos'])} videos de "
                                          "Cuida Tu Lana (logo y nombre de la app, sin capturas del video).")

    def limpiar(self) -> None:
        """Borra el video de los proyectos publicados hace más de LIMPIAR_DIAS (ya está en YouTube).
        Se conservan miniatura, guion, expediente y blog, que pesan poco."""
        limite = time.time() - LIMPIAR_DIAS * 86400
        for p in list(self.proyectos.values()):
            if p["estado"] == "publicado" and p.get("publicado_t", time.time()) < limite and not p.get("video_borrado"):
                carpeta = config.SALIDA / p["id"]
                for f in carpeta.glob("*.mp4"):  # video final y respaldos
                    f.unlink(missing_ok=True)
                (carpeta / "subtitulos.srt").unlink(missing_ok=True)
                for sub in ("edicion", "audio", "remota", "clips"):  # pedazos de edición (con sus subcarpetas)
                    shutil.rmtree(carpeta / sub, ignore_errors=True)
                with self.lock:
                    p["video_borrado"] = True
                    self._tocar()

    def visitar(self, quien: str, a_quien: str, texto: str) -> None:
        """`quien` camina al escritorio de `a_quien`, le dice algo y regresa."""
        self.recorrido(quien, [(a_quien, texto)])

    def recorrido(self, quien: str, paradas: list, al_llegar=None) -> None:
        """Camina a varios escritorios, entrega algo en cada uno y regresa al suyo.
        `al_llegar(i)` se llama al llegar a la parada i (para que el otro empiece en ese momento)."""
        for i, (a_quien, texto) in enumerate(paradas):
            self.poner(quien, ubicacion=f"visita:{a_quien}")
            time.sleep(PASEO * 0.5)
            self.decir(quien, texto)
            if al_llegar:
                al_llegar(i)
            time.sleep(1.5)
        self.poner(quien, ubicacion="casa")
        time.sleep(PASEO * 0.4)

    def avisar_jefe(self, texto: str, extra_whatsapp: str = "", botones: bool = False) -> None:
        self.avisar_chat("productora", texto + (f"\n{extra_whatsapp}" if extra_whatsapp else ""), importante=True, botones=botones)
        self.visitar("productora", "jefe", texto)

    # ---------- ideas ----------
    def pedir_ideas(self, guia: str = "", canal: str = "") -> None:
        threading.Thread(target=self._ideas, args=(guia, canal), daemon=True).start()

    def reglas_de(self, canal: str) -> list[str]:
        """Las 📌 reglas que aplican a un canal: las generales y las que dicen «[canal]»."""
        salida = []
        for r in self.reglas:
            if r.startswith("[") and "] " in r:
                cid, texto = r[1:].split("] ", 1)
                if cid == canal:
                    salida.append(texto)
            else:
                salida.append(r)
        return salida

    def _ideas(self, guia: str, canal: str = "") -> None:
        from agentes import buscador, canales

        canal = canal if canal and canales.existe(canal) else canales.PRINCIPAL
        info_canal = canales.get(canal)
        if guia:
            with self.lock:
                self.preferencias.append(f"Pidió{'' if canal == canales.PRINCIPAL else ' para ' + info_canal['nombre']}: {guia}")
        elif info_canal.get("nicho") == "fraudes":  # vacío en el canal de fraudes: la alerta de la semana
            guia = ("Investiga las alertas de fraude y estafas que están pegando esta semana en México (Condusef, Policía "
                    "Cibernética, Consejo Ciudadano, noticias), incluyendo apps de préstamo montadeudas, y propón videos "
                    "que expliquen cómo operan, cómo reconocerlas y qué hacer.")
        t = self.nueva_tarea("productora", "ideas", titulo=(guia or "Búsqueda general")
                             + ("" if canal == canales.PRINCIPAL else f" · 📺 {info_canal['nombre']}"))
        ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = None, "ideas", t
        ia.contexto.canal = canal
        self.tarea(t, estado="trabajando", inicio=time.time())
        self.poner("productora", estado="trabajando")
        self.decir("productora", f"¡Voy con tu pedido! «{guia[:80]}»" if guia else "¡Voy! Busco apps nuevas en Play Store")
        try:
            gustos = "\n".join([f"- CANAL: {info_canal['nombre']} — {canales.NICHOS.get(info_canal.get('nicho'), '')}",
                                 *(f"- REGLA PERMANENTE: {r}" for r in self.reglas_de(canal)[-20:]),
                                 *(f"- {p}" for p in self.preferencias[-15:])])
            candidatas = buscador.ideas(5, gustos, pedido=guia)
            if candidatas:
                entendi = candidatas[0].pop("entendi", "")
                regla = (candidatas[0].pop("regla_permanente", "") or "").strip()
                analisis = candidatas[0].pop("analisis", "")
                if canal != canales.PRINCIPAL and regla:
                    regla = f"[{canal}] {regla}"
                if regla and regla not in self.reglas:
                    with self.lock:
                        self.reglas.append(regla[:200])
                        self._tocar()
                    self.decir("productora", f"📌 Anotado para siempre: {regla[:100]}")
                if entendi:
                    self.decir("productora", f"Entendí: {entendi[:140]}")
                if analisis:
                    self.decir("productora", f"Esto vi antes de proponerte:\n{analisis[:900]}")
        except Exception as exc:  # noqa: BLE001
            self.tarea(t, estado="fallo", fin=time.time(), error=str(exc)[:300])
            self.poner("productora", estado="libre")
            self.decir("productora", f"Uy, no pude buscar ideas: {exc}")
            return
        with self.lock:
            # no repetir apps que ya están en la bandeja o que ya son proyecto (salvo las que pediste tú)
            pend = {p["app_id"]: p for p in self.propuestas if p["estado"] == "pendiente"}
            ya = set(pend) | {k.split("~")[0] for k in self.proyectos}
            nuevas, actualizadas = [], []
            for c in candidatas:
                c["canal"] = canal
                notas = [f"Idea del jefe: {c['idea_jefe']}"] if c.get("idea_jefe") else []
                if c.get("personalizada") and c["app_id"] in pend:  # ya estaba: se le pone tu enfoque
                    p = pend[c["app_id"]]
                    p.update({"angulo": c.get("angulo", p.get("angulo")), "por_que": c.get("por_que", p.get("por_que")),
                              "personalizada": True})
                    p["comentarios"] = list(dict.fromkeys(p.get("comentarios", []) + notas))
                    actualizadas.append(c)
                    continue
                if c["app_id"] in ya and not c.get("personalizada"):
                    continue
                ya.add(c["app_id"])
                nuevas.append(c)
                pendientes = [p.get("num", 0) for p in self.propuestas if p["estado"] == "pendiente"]
                self.propuestas.append({**c, "id": uuid.uuid4().hex[:8], "estado": "pendiente",
                                        "creado": time.time(), "comentarios": notas,
                                        "num": max(pendientes, default=0) + 1})
            self._tocar()
        self.tarea(t, estado="hecha", fin=time.time(), resultado=f"{len(nuevas) + len(actualizadas)} ideas")
        self.poner("productora", estado="libre")
        if self.piloto and (nuevas or actualizadas) and self._arrancar_mejor(nuevas + actualizadas):
            return
        tuyas = [c for c in nuevas + actualizadas if c.get("idea_jefe")]
        if tuyas and tuyas[0].get("tema"):
            c = tuyas[0]
            self.avisar_jefe(f"¡Jefe! Para «{c['tema']}» se me ocurrieron {len(tuyas)} ideas de video. La que más me late: "
                             f"«{c['angulo']}». ¿Cuál hacemos?",
                             extra_whatsapp=self._lista_ideas() + "\n\nContéstame *sí N* para arrancar.", botones=True)
        elif tuyas:
            c = tuyas[0]
            self.avisar_jefe(f"¡Jefe! Para tu idea encontré {c['titulo']}. Video: «{c['angulo']}». ¿La hago?",
                             extra_whatsapp=self._lista_ideas() + "\n\nContéstame *sí N* para arrancar.", botones=True)
        elif nuevas or actualizadas:
            self.avisar_jefe(f"¡Jefe! Te traje {len(nuevas)} ideas. ¿Qué opinas? Están en tu bandeja.",
                             extra_whatsapp=self._lista_ideas() + "\n\nContéstame *sí 1*, *no 2 (motivo)* u *opino 3 ...*",
                             botones=True)
        else:
            self.decir("productora", "Jefe, busqué pero todas las que encontré ya están en tu bandeja o ya las hicimos. "
                                     "Si tienes una idea concreta, dime cuál y la hago.")

    # ---------- 📱 tu prueba de la app ----------
    def grabacion_nueva(self, app_id: str) -> dict:
        """Subiste una grabación a un proyecto: si ya no se está haciendo, se rehace desde la investigación con ella."""
        with self.lock:
            p = self.proyectos[app_id]
            ocupado = p["estado"] in ("produccion", "publicando")
            if not ocupado:
                p["estado"], p["error"], p["etapa"] = "produccion", None, "investigar"
                self._tocar()
        if ocupado:
            return {"ok": True, "mensaje": "Guardé tu grabación. Como el video se está haciendo, la uso si le pides cambios."}
        self.decir("investigador", f"¡Tu grabación de {p['titulo']}! La veo y rehacemos el video con ella 📱")
        threading.Thread(target=self._producir, args=(app_id, p.get("notas", ""), "investigar", set()), daemon=True).start()
        return {"ok": True, "mensaje": "Listo: Iván ve tu grabación y el equipo rehace el video con ella."}

    def probe_app(self, nombre: str, grabacion: Path) -> None:
        """📱 «Probé esta app»: Paola encuentra la app, arma el proyecto y lo arranca con tu grabación."""
        from agentes import buscador

        t = self.nueva_tarea("productora", "ideas", titulo=f"Tu prueba de {nombre}")
        ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = None, "ideas", t
        self.tarea(t, estado="trabajando", inicio=time.time())
        self.decir("productora", f"¡Probaste {nombre}! La busco y arrancamos con tu grabación 📱")
        try:
            app = buscador.encontrar_app(nombre, set()) or buscador.fuera_de_play(nombre)
        except Exception as exc:  # noqa: BLE001
            app, error = None, exc
        if not app:
            self.tarea(t, estado="fallo", fin=time.time(), error=f"No encontré «{nombre}»")
            self.avisar_jefe(f"Jefe, no encontré «{nombre}» ni en Play Store ni en Google. Tu grabación quedó guardada; "
                             "dime el nombre exacto y la uso.")
            return
        base = app["app_id"]
        with self.lock:
            app_id, n = base, 2
            while app_id in self.proyectos:
                app_id, n = f"{base}~{n}", n + 1
        carpeta = config.ENTRADA / app_id
        carpeta.mkdir(parents=True, exist_ok=True)
        grabacion.rename(carpeta / grabacion.name)
        self.tarea(t, estado="hecha", fin=time.time(), resultado=app["titulo"])
        propuesta = {"app_id": app_id, "titulo": app["titulo"], "angulo": f"Probé {app['titulo']}: ¿paga o no?",
                     "fuera_de_play": bool(app.get("fuera_de_play")), "personalizada": True,
                     "idea_jefe": f"La probé yo (grabación de pantalla): {nombre}"}
        self.iniciar_proyecto(propuesta, notas="El jefe probó la app y grabó la pantalla: el video se basa en su prueba.")
        self.avisar_jefe(f"¡Va! Arranqué el video de {app['titulo']} con tu grabación. Te aviso cuando esté.")

    def ideas_de_anuncios(self, app_id: str) -> None:
        """Las apps de dinero que salieron en anuncios durante la prueba van a tu ⭐ lista de deseos: las que el
        robot abrió (con su paquete de Play Store) y las que Iván leyó en la grabación."""
        from agentes import prueba as prueba_mod

        carpeta = config.SALIDA / app_id
        titulo = self.proyectos.get(app_id, {}).get("titulo", app_id)
        nuevos = []
        notas = carpeta / "prueba_robot" / "notas.json"
        if notas.exists():
            try:
                for d in json.loads(notas.read_text(encoding="utf-8")).get("deseos", []):
                    nuevos.append({"nombre": d.get("nombre", ""), "paquete": d.get("paquete", ""), "url": d.get("url", ""),
                                   "promesa": d.get("promesa", "")})
            except (OSError, json.JSONDecodeError):
                pass
        datos = json.loads((carpeta / "prueba.json").read_text(encoding="utf-8")) if (carpeta / "prueba.json").exists() else None
        prestamos = prueba_mod.prestamos_anunciados(datos)  # 🐑 aunque el nombre no lo diga («Kueski»)
        nuevos += [{"nombre": n, "paquete": "", "url": "", "promesa": "", "es_prestamo": n in prestamos}
                   for n in prueba_mod.apps_anunciadas(datos)]
        agregados = self.agregar_deseos(nuevos, titulo)
        if agregados:
            self.avisar_jefe(f"⭐ Mientras probábamos {titulo} salieron anuncios de: {', '.join(agregados)}. "
                             "Las guardé en tu lista de deseos para probarlas y grabarlas después.")

    @staticmethod
    def _clave_app(nombre: str) -> str:
        """Nombre «limpio» para comparar apps: «Cash Cat: Gana Dinero», «CashCat» y «cash cat app» → «cashcat»."""
        import unicodedata
        t = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode().lower()
        t = re.split(r"\s[-–|:]\s|[:|(]", t)[0]  # lo de antes de «: gana dinero», «- earn», «(…)»
        t = re.sub(r"\b(app|apk|the|la|el|oficial|official)\b", " ", t)
        return re.sub(r"[^a-z0-9]+", "", t)

    def _misma_app(self, a: dict, nombre: str, paquete: str) -> bool:
        if paquete and a.get("paquete") and a["paquete"] == paquete:
            return True
        ka, kb = self._clave_app(a.get("nombre", "")), self._clave_app(nombre)
        if not ka or not kb:
            return False
        if ka == kb or (min(len(ka), len(kb)) >= 5 and (ka in kb or kb in ka)):
            return True
        import difflib
        return min(len(ka), len(kb)) >= 5 and difflib.SequenceMatcher(None, ka, kb).ratio() >= 0.88

    @staticmethod
    def _limpio(t: str) -> str:
        import unicodedata
        t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z0-9]+", " ", t).strip()

    @classmethod
    def _app_prohibida(cls, nombre: str, promesa: str = "", paquete: str = "") -> bool:
        """🚫 Casinos, apuestas, préstamos y trading no entran al canal (dic 2026: se colaron Brazino777, Afun y
        préstamos por la ⭐ lista). La lista se cambia en estilo → ajustes «deseos_prohibidas»."""
        try:
            lista = estilo.cargar()["ajustes"].get("deseos_prohibidas") or DESEOS_PROHIBIDAS
        except Exception:  # noqa: BLE001 — si no se puede leer el estilo, la lista de siempre
            lista = DESEOS_PROHIBIDAS
        return cls._trae_palabra(" ".join([nombre or "", promesa or "", paquete or ""]), lista)

    @classmethod
    def _es_prestamo(cls, nombre: str, promesa: str = "", paquete: str = "") -> bool:
        """🐑 ¿Es una app de préstamos o créditos? (el «bono de crédito» de un casino no, ni una tarjeta de crédito)"""
        texto = cls._limpio(" ".join([nombre or "", promesa or "", paquete or ""]))
        if cls._trae_palabra(texto, DESEOS_NO_PRESTAMO):
            return False
        return cls._trae_palabra(re.sub(r"\btarjetas? de credito\b", " ", texto), PRESTAMO_PALABRAS)

    @classmethod
    def _trae_palabra(cls, texto: str, lista: list[str]) -> bool:
        """¿El texto trae alguna palabra de la lista? Sin acentos y por inicio de palabra."""
        texto = f" {cls._limpio(texto)} "
        for palabra in lista:
            p = cls._limpio(palabra)
            if not p:
                continue
            if p == "bet":  # «bet» sola o pegada al final: lasbet, stadiobet, bet365 (pero no «alphabet»)
                if any(m.group(0) != "alphabet" for m in re.finditer(r"[a-z]*bet(?![a-z])", texto)):
                    return True
            elif p.isdigit():
                if p in texto:
                    return True
            elif p in DESEOS_PALABRA_COMPLETA:
                if re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", texto):
                    return True
            elif re.search(r"(?<![a-z0-9])" + re.escape(p), texto):
                return True
        return False

    @classmethod
    def _partir_deseo(cls, nombre: str) -> list[str]:
        """El robot/Iván a veces anota varias apps en una entrada («A: x; B: y», «CrediVenus, DiDi Finanzas, VetaFácil
        (sugerencias 'Patrocinado')»): se quitan sus notas entre paréntesis y se separa en una app por parte."""
        t = re.sub(r"\s*\([^)]*(patrocinad|ficha|sugerencia|google play|play store|anuncio|marcad)[^)]*\)?", "",
                   nombre or "", flags=re.I).strip()
        puntos = cls._partir_nivel(t, ";")
        if len(puntos) >= 2:  # las partes sin nombre que sirva («A: x») se tiran
            return [p.strip(" .") for p in puntos if len(cls._clave_app(p)) >= 3]
        comas = [p.strip(" .") for p in cls._partir_nivel(t, ",")]
        if len(comas) >= 2 and all(len(cls._clave_app(p)) >= 3 and (p[:1].isupper() or p[:1].isdigit()) for p in comas):
            return comas
        return [t] if t else []

    @staticmethod
    def _partir_nivel(t: str, seps: str) -> list[str]:
        """Separa por `seps` solo afuera de paréntesis/corchetes y nunca en una coma entre números: «Caliente Sports
        (Obtén $1, 000 Gratis), Hard Rock Bet» → 2 partes, no «…$1» / «000 Gratis)» (dic 2026)."""
        partes, actual, nivel = [], "", 0
        for i, c in enumerate(t):
            if c in "([":
                nivel += 1
            elif c in ")]":
                nivel = max(0, nivel - 1)
            elif c in seps and nivel == 0 and not (
                    c == "," and re.search(r"\d\s*$", t[:i]) and re.match(r"\s*\d", t[i + 1:])):
                partes.append(actual)
                actual = ""
                continue
            actual += c
        return partes + [actual]

    @staticmethod
    def _nombre_roto(nombre: str) -> bool:
        """Pedazos que no son app («000 MXN», «$5»): empiezan con número o no traen 3 letras seguidas."""
        return bool(re.match(r"\s*\d", nombre or "")) or not re.search(r"[^\W\d_]{3}", nombre or "")

    def _limpiar_deseos(self) -> int:
        """Junta las repetidas que ya estén en la lista (deja una; si alguna traía su página de Play Store, se queda).
        También descarta las pendientes que ya son prohibidas o quedaron rotas por el corte viejo de comas; las de
        préstamos pasan como ideas a Cuida Tu Lana."""
        quitadas, prestamos = 0, []
        with self.lock:
            for d in self.deseos:
                if d["estado"] != "pendiente":
                    continue
                if self._es_prestamo(d["nombre"], d.get("promesa") or "", d.get("paquete") or ""):
                    d["estado"] = "a_fraudes"
                    prestamos.append(d)
                elif self._app_prohibida(d["nombre"], d.get("promesa") or "", d.get("paquete") or ""):
                    d["estado"], d["motivo"] = "descartada", MOTIVO_PROHIBIDA
                elif not d.get("paquete") and self._nombre_roto(d["nombre"]):
                    d["estado"], d["motivo"] = "descartada", "nombre roto"
                else:
                    continue
                quitadas += 1
            pendientes = [d for d in self.deseos if d["estado"] == "pendiente"]
            for i, d in enumerate(pendientes):
                if d["estado"] != "pendiente":
                    continue
                for otra in pendientes[i + 1:]:
                    if otra["estado"] == "pendiente" and self._misma_app(d, otra["nombre"], otra.get("paquete", "")):
                        if not d.get("paquete") and otra.get("paquete"):
                            d["paquete"], d["url"] = otra["paquete"], otra.get("url") or d.get("url", "")
                        d["veces"] = d.get("veces", 1) + otra.get("veces", 1)
                        otra["estado"] = "repetida"
                        quitadas += 1
            if quitadas:
                self._tocar()
        self._ideas_de_prestamos(prestamos)  # ya sin el lock (busca en la red)
        return quitadas

    def _arranque_deseos(self) -> None:
        self._limpiar_deseos()
        if not self.demo:
            self._rescatar_prestamos()

    def _rescatar_prestamos(self) -> None:
        """🐑 Los préstamos que se descartaron cuando la regla era tirarlos pasan una sola vez como ideas a Cuida Tu
        Lana: quedan en «a_fraudes», así que en el siguiente arranque ya no se vuelven a buscar."""
        from agentes import canales

        if not canales.existe(CANAL_PRESTAMOS):
            return
        with self.lock:
            viejos = [d for d in self.deseos if d["estado"] == "descartada" and d.get("motivo") == MOTIVO_PROHIBIDA
                      and self._es_prestamo(d["nombre"], d.get("promesa") or "", d.get("paquete") or "")]
        if not viejos:
            return
        self._ideas_de_prestamos(viejos)
        with self.lock:
            for d in viejos:
                d["estado"] = "a_fraudes"
            self._tocar()

    def _mismo_prestamo(self, a: dict, nombre: str, paquete: str) -> bool:
        """Como _misma_app, pero «ALA – Préstamos de dinero» y «Préstamos de Dinero - ALVOS» no son la misma: si se
        parecen solo por las palabras genéricas, manda la marca."""
        if paquete and a.get("paquete") == paquete:
            return True
        if not self._misma_app(a, nombre, paquete):
            return False
        ma, mb = ("".join(p for p in self._limpio(n).split() if p not in PRESTAMO_GENERICAS)
                  for n in (a.get("nombre", ""), nombre))
        return (ma in mb or mb in ma) if ma and mb else ma == mb

    def _ideas_de_prestamos(self, lista: list[dict], visto_en: str = "") -> list[str]:
        """🐑 Los anuncios de apps de préstamos se guardan como ideas de Cuida Tu Lana (canal «fraudes»). Usa red y
        Claude: se llama desde un hilo y SIN el lock. No arranca videos: el piloto toma las pendientes con su tope."""
        if not lista:
            return []
        nuevas = []
        try:
            from agentes import buscador, buscar_web, canales

            if not canales.existe(CANAL_PRESTAMOS):
                print("aviso: salieron anuncios de préstamos, pero no hay canal «fraudes» donde guardarlos")
                return []
            apps = []
            for d in lista:
                partes = self._partir_deseo(d.get("nombre") or "")
                if len(partes) > 1:  # varias en una entrada vieja: no se sabe de cuál es el paquete
                    apps += [{**d, "nombre": p, "paquete": ""} for p in partes if self._es_prestamo(p)]
                else:
                    apps.append({**d, "nombre": partes[0] if partes else ""})
            apps.sort(key=lambda d: not d.get("paquete"))  # si viene repetida, gana la que trae su paquete
            with self.lock:  # primero por nombre, para no gastar plan buscando las que ya están
                vistas = [{"nombre": p.get("titulo") or "", "paquete": p["id"].split("~")[0]}
                          for p in self.proyectos.values() if p["estado"] != "descartado"]
                vistas += [{"nombre": p.get("titulo") or "", "paquete": p["app_id"].split("~")[0]}
                           for p in self.propuestas if p["estado"] == "pendiente"]
            for d in apps:
                paquete = (d.get("paquete") or "").strip()
                nombre = re.sub(r"\s*\([^)]*\)?", "", d["nombre"]).strip()[:80] or paquete  # sin «(Obtén $5,000)»
                if not nombre or any(self._mismo_prestamo(x, nombre, paquete) for x in vistas):
                    continue
                vistas.append({"nombre": nombre, "paquete": paquete})
                try:
                    app = ({"app_id": paquete, "titulo": nombre, "fuera_de_play": paquete.startswith("web:")} if paquete
                           else buscador.encontrar_app(nombre, set())
                           or (None if buscar_web.sin_cuota() else buscador.fuera_de_play(nombre)))
                except Exception as exc:  # noqa: BLE001 — una que falle no detiene a las demás
                    print(f"aviso: préstamo «{nombre}»: {exc}")
                    continue
                if not app:
                    print(f"aviso: no encontré la app de préstamos «{nombre}»; no se guarda como idea")
                    continue
                titulo, app_id = app.get("titulo") or nombre, app["app_id"]
                if self._trae_palabra(f"{titulo} {app_id}", DESEOS_NO_PRESTAMO):
                    continue  # 🚫 al buscarla resultó casino/apuestas/trading
                with self.lock:  # otra vez, ya con su paquete: el anuncio puede no llamarse como en Play Store
                    pendientes = [p for p in self.propuestas if p["estado"] == "pendiente"]
                    ya = {p["id"].split("~")[0] for p in self.proyectos.values() if p["estado"] != "descartado"}
                    if app_id in ya | {p["app_id"].split("~")[0] for p in pendientes}:
                        continue
                    self.propuestas.append({
                        "app_id": app_id, "titulo": titulo, "canal": CANAL_PRESTAMOS,
                        "angulo": f"¿{titulo} es montadeudas? Lo que cuentan sus usuarios",
                        "por_que": f"📢 Salió anunciada dentro de {d.get('visto_en') or visto_en or 'otra app'}"
                                   + (f" prometiendo: {d['promesa'][:200]}" if d.get("promesa") else ""),
                        "fuera_de_play": bool(app.get("fuera_de_play")), "potencial_vistas": "medio",
                        "personalizada": True, "id": uuid.uuid4().hex[:8], "estado": "pendiente", "creado": time.time(),
                        "comentarios": ["Salió como anuncio. No afirmar que es montadeudas o fraude sin evidencia; contar "
                                        "solo lo que digan las fuentes y reseñas."],
                        "num": max((p.get("num", 0) for p in pendientes), default=0) + 1})
                    self._tocar()
                nuevas.append(titulo)
            if nuevas:
                self.avisar_jefe(f"🐑 Salieron anuncios de préstamos: {', '.join(nuevas)}. "
                                 "Los guardé como ideas para Cuida Tu Lana.")
        except Exception as exc:  # noqa: BLE001 — nunca tumba el hilo de quien llama
            print(f"aviso: ideas de préstamos: {exc}")
        return nuevas

    def agregar_deseos(self, lista: list[dict], visto_en: str) -> list[str]:
        from agentes import buscador

        hechas = set(buscador.historial())
        agregados, prestamos = [], []
        with self.lock:
            hechos_nombres = [{"nombre": p.get("titulo", ""), "paquete": p["id"].split("~")[0]} for p in self.proyectos.values()]
            separadas = []  # una app por entrada (si venían varias juntas, el paquete no se sabe de cuál es)
            for d in lista:
                # 🚫 se revisa el anuncio completo antes de partirlo: el monto o el «Bono» también cuentan
                prohibida = self._app_prohibida(d.get("nombre") or "", d.get("promesa") or "", d.get("paquete") or "")
                partes = self._partir_deseo(d.get("nombre") or "")
                if len(partes) > 1:  # 🐑 préstamo o no: cada una por su propio nombre
                    separadas += [{**d, "nombre": p, "paquete": "", "url": "", "_prestamo": self._es_prestamo(p),
                                   "_prohibida": prohibida or bool(d.get("es_prestamo"))} for p in partes]
                else:
                    todo = (d.get("nombre") or "", d.get("promesa") or "", d.get("paquete") or "")
                    prestamo = self._es_prestamo(*todo) or (  # Iván vio que era de préstamos aunque el nombre no lo diga
                        bool(d.get("es_prestamo")) and not self._trae_palabra(" ".join(todo), DESEOS_NO_PRESTAMO))
                    separadas.append({**d, "nombre": partes[0] if partes else "", "_prestamo": prestamo,
                                      "_prohibida": prohibida})
            for d in separadas:
                nombre, paquete = (d.get("nombre") or "").strip()[:80], (d.get("paquete") or "").strip()[:150]
                if len(nombre) < 3 and not paquete:
                    continue
                if not paquete and self._nombre_roto(nombre):
                    continue  # pedazo de monto («000 MXN»), no es app
                if d["_prestamo"]:  # 🐑 no se descarta: va como idea a Cuida Tu Lana
                    prestamos.append({**d, "nombre": nombre, "paquete": paquete})
                    continue
                if d.get("_prohibida") or self._app_prohibida(nombre, d.get("promesa") or "", paquete):
                    if not any(self._misma_app(x, nombre, paquete) for x in self.deseos):
                        self.deseos.append({"id": uuid.uuid4().hex[:8], "nombre": nombre or paquete, "paquete": paquete,
                                            "url": d.get("url", ""), "promesa": (d.get("promesa") or "")[:200],
                                            "visto_en": visto_en, "creado": time.time(), "estado": "descartada",
                                            "motivo": MOTIVO_PROHIBIDA})
                        self._tocar()
                    continue  # 🚫 casino/apuestas/préstamos/trading: no es deseo nuevo
                igual = next((x for x in self.deseos if self._misma_app(x, nombre, paquete)), None)
                if igual:  # ya estaba: si ahora trae su página de Play Store, se la ponemos
                    if paquete and not igual.get("paquete"):
                        igual["paquete"] = paquete
                    igual["veces"] = igual.get("veces", 1) + 1
                    continue
                if (paquete and (paquete in self.proyectos or paquete in hechas)) or any(
                        self._misma_app(x, nombre, paquete) for x in hechos_nombres):
                    continue  # ya tiene video
                self.deseos.append({"id": uuid.uuid4().hex[:8], "nombre": nombre or paquete, "paquete": paquete,
                                    "url": d.get("url", ""), "promesa": (d.get("promesa") or "")[:200],
                                    "visto_en": visto_en, "creado": time.time(), "estado": "pendiente"})
                agregados.append(nombre or paquete)
            if agregados:
                self._tocar()
        self._ideas_de_prestamos(prestamos, visto_en)  # ya sin el lock (busca en la red)
        return agregados

    def accion_deseo(self, did: str, accion: str) -> dict:
        with self.lock:
            d = next((x for x in self.deseos if x["id"] == did), None)
            if not d or d["estado"] != "pendiente":
                return {"error": "Esa app ya no está pendiente en la lista."}
            if accion == "quitar":
                d["estado"] = "descartada"
                self._tocar()
                return {"ok": True}
            d["estado"], d["iniciado"] = "en_video", time.time()
            self._tocar()
        threading.Thread(target=self._probar_deseo, args=(d,), daemon=True).start()
        return {"ok": True}

    def _probar_deseo(self, d: dict) -> None:
        """⭐ → video: con su paquete (si en Play Store sí es esa app) se arma el proyecto directo; si no, Paola la
        busca por nombre."""
        from agentes import buscador, buscar_web, playstore

        def descartar(motivo: str) -> None:
            with self.lock:
                d["estado"], d["motivo"] = "descartada", motivo
                d.pop("iniciado", None)  # no cuenta para el tope del día
                self._tocar()
            self.decir("productora", f"🚫 «{d['nombre']}» de tu lista de deseos no se graba ({motivo}).")

        def a_fraudes(datos: dict) -> None:
            with self.lock:
                d["estado"] = "a_fraudes"
                d.pop("iniciado", None)  # no cuenta para el tope del día
                self._tocar()
            self.decir("productora", f"🐑 «{d['nombre']}» es de préstamos: no va en Apps, la reviso para Cuida Tu Lana.")
            self._ideas_de_prestamos([datos])

        def ficha_de(paquete: str) -> dict:
            if not paquete or paquete.startswith("web:"):
                return {}
            try:
                return playstore.ficha(paquete) or {}
            except Exception as exc:  # noqa: BLE001 — sin ficha se sigue con lo que ya se sabe
                print(f"aviso: ficha de {paquete}: {exc}")
                return {}

        if self._es_prestamo(d["nombre"], d.get("promesa") or "", d.get("paquete") or ""):
            return a_fraudes(d)
        if self._app_prohibida(d["nombre"], d.get("promesa") or "", d.get("paquete") or ""):
            return descartar(MOTIVO_PROHIBIDA)
        partes = self._partir_deseo(d["nombre"])
        nombre = partes[0] if partes else d["nombre"]  # sin las notas del robot entre paréntesis
        paquete = d.get("paquete") or ""
        app = {"app_id": paquete, "titulo": d["nombre"]} if paquete else None
        ficha = ficha_de(paquete)
        # el paquete puede ser de otra app (dic 2026: «ReelMoney» traía el de un casino). Si no se supo el nombre,
        # el deseo se llama como su paquete y no hay qué comparar
        if (ficha.get("title") and not paquete.startswith(d["nombre"])
                and not self._misma_app({"nombre": ficha["title"]}, nombre, "")):
            print(f"aviso: deseo «{nombre}»: {paquete} es «{ficha['title']}»; la busco por nombre")
            app, ficha = None, {}
        if not app and len(partes) != 1:
            return descartar("eran varias apps en una sola entrada")  # no se arma un «web:» con el nombre revuelto
        if not app:
            try:
                app = buscador.encontrar_app(nombre, set())
                if app:
                    ficha = ficha_de(app["app_id"])
                elif not buscar_web.sin_cuota():  # sin buscadores no se sabe si existe: no se inventa un «web:»
                    app = buscador.fuera_de_play(nombre)
            except Exception as exc:  # noqa: BLE001
                print(f"aviso: deseo {d['nombre']}: {exc}")
        if not app:
            with self.lock:
                d["estado"] = "no_encontrada"
                self._tocar()
            self.decir("productora", f"No encontré «{d['nombre']}» de tu lista de deseos; la dejo marcada.")
            return
        titulo = ficha.get("title") or app.get("titulo") or ""  # como se llama de verdad en Play Store
        if self._es_prestamo(titulo, "", app.get("app_id") or ""):  # ya se buscó: va con su paquete
            return a_fraudes({**d, "nombre": titulo, "paquete": app["app_id"]})
        if (self._app_prohibida(titulo, "", app.get("app_id") or "")
                or "casino" in (ficha.get("genre") or "").lower()):
            return descartar(MOTIVO_PROHIBIDA)
        self.iniciar_proyecto({"app_id": app["app_id"], "titulo": app["titulo"],
                               "angulo": f"Probé {app['titulo']}: ¿paga o es estafa?",
                               "fuera_de_play": bool(app.get("fuera_de_play")), "personalizada": True,
                               "por_que": f"⭐ De tu lista de deseos: salió anunciada en {d['visto_en']}."},
                              notas=f"La app salió anunciada dentro de {d['visto_en']}"
                                    + (f" prometiendo: {d['promesa']}" if d.get("promesa") else "") + ".")
        with self.lock:
            d["proyecto"] = app["app_id"]
            self._tocar()

    def deseos_por_dia(self) -> int:
        """Cuántas apps de la lista de deseos se prueban solas al día (Bandeja → ⭐). DESEOS_POR_DIA en .env manda."""
        if config.env("DESEOS_POR_DIA"):
            return int(config.env("DESEOS_POR_DIA") or 0)
        return int(estilo.cargar()["ajustes"].get("deseos_por_dia", 6))

    def _cel_ocupado(self) -> bool:
        """¿Hay un video de app del canal principal en la etapa donde el robot usa el cel?"""
        with self.lock:
            return any(p["estado"] == "produccion" and p.get("etapa") == "investigar"
                       and not p["id"].startswith("tema:") and (p.get("canal") or "principal") == "principal"
                       for p in self.proyectos.values())

    def _ciclo_deseos(self) -> None:
        """🔁 La cadena (con el piloto prendido), cada 2 min:
        1. si hay lugar («videos a la vez»), arranca las mejores ideas de la bandeja;
        2. aparte, en cuanto el cel queda libre, prueba la siguiente app de la ⭐ lista de deseos (las que salieron en
           los anuncios), hasta el tope del día. Cada prueba trae anuncios nuevos → más deseos → la cadena sigue."""
        from agentes import prueba as prueba_mod

        while True:
            time.sleep(120)
            try:
                if not self.piloto:
                    continue
                # 🎬 varios a la vez: si hay lugar, las buenas ideas que esperan en la bandeja
                if self.en_produccion() < self.a_la_vez():
                    with self.lock:
                        pendientes = [p for p in self.propuestas if p["estado"] == "pendiente"]
                    if pendientes:
                        self._arrancar_mejor(pendientes)
                # 🔁 la cadena de anuncios: no espera a que se acaben las ideas, solo a que el cel esté libre
                from agentes import director
                ed = director.estado()
                if ed["pausa"] or "apps" in ed["pausadas"]:
                    continue  # ⏸️ producción o Apps en pausa: no se prueban apps nuevas en el cel
                tope = self.deseos_por_dia()
                if not tope or self._cel_ocupado() or self.en_produccion() >= self.a_la_vez() + 2:
                    continue
                with self.lock:
                    hoy = self._hoy()
                    hechos_hoy = sum(1 for d in self.deseos if d.get("iniciado") and
                                     dt.datetime.fromtimestamp(d["iniciado"], ZoneInfo(IDEAS_ZONA)).date().isoformat() == hoy)
                    pendientes_d, prestamos = [], []
                    for d in self.deseos:
                        if d["estado"] != "pendiente":
                            continue
                        if self._es_prestamo(d["nombre"], d.get("promesa") or "", d.get("paquete") or ""):
                            d["estado"] = "a_fraudes"  # 🐑 se pasa a Cuida Tu Lana al soltar el lock
                            prestamos.append(d)
                            self._tocar()
                            continue
                        if self._app_prohibida(d["nombre"], d.get("promesa") or "", d.get("paquete") or ""):
                            d["estado"], d["motivo"] = "descartada", MOTIVO_PROHIBIDA  # 🚫 las que ya estaban
                            self._tocar()
                            continue
                        pendientes_d.append(d)
                    # primero las que tienen su página de Play Store (se encuentran seguro), en el orden en que salieron
                    siguiente = next((d for d in pendientes_d if d.get("paquete")), None) or next(iter(pendientes_d), None)
                self._ideas_de_prestamos(prestamos)
                if not siguiente or hechos_hoy >= tope or not prueba_mod.celular_disponible():
                    continue
                self.decir("productora", f"🔁 Cadena: le toca a «{siguiente['nombre']}» (salió anunciada en "
                                         f"{siguiente.get('visto_en') or 'otra app'}) · {hechos_hoy + 1} de {tope} hoy")
                self.accion_deseo(siguiente["id"], "probar")
            except Exception as exc:  # noqa: BLE001 — el ciclo nunca debe morir
                print(f"aviso: ciclo de deseos: {exc}")

    # ---------- 📊 resultados de tus videos ----------
    def _resultados(self) -> dict:
        from agentes import analitica
        ahora = time.time()
        if ahora - getattr(self, "_resultados_t", 0) > 60:  # se lee del disco una vez por minuto
            try:
                self._resultados_cache = analitica.resumen()
            except Exception as exc:  # noqa: BLE001
                self._resultados_cache = {"_error": str(exc)[:200]}
            self._resultados_t = ahora
        return self._resultados_cache

    def revisar_resultados(self, forzar: bool = False) -> None:
        """Trae los números de YouTube de cada canal, aprende y rescata empaques flojos."""
        from agentes import analitica, canales

        if getattr(self, "_revisando", False):
            return
        self._revisando = True
        try:
            for c in canales.lista():
                if not canales.conectado(c["id"]) and not self.demo:
                    continue
                ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = None, "resultados", None
                ia.contexto.canal = c["id"]
                try:
                    r = analitica.ciclo(c["id"], avisar=lambda m: self.decir("productora", m))
                    if forzar and r.get("videos"):
                        analitica.aprender(c["id"], forzar=True)
                except Exception as exc:  # noqa: BLE001
                    print(f"aviso: resultados {c['id']}: {exc}", flush=True)
        finally:
            self._revisando = False
            self._resultados_t = 0
            self._tocar()

    def _ciclo_resultados(self) -> None:
        """📊 Cada 6 horas: cómo les va a los videos publicados (el primero, 2 min después de prender)."""
        time.sleep(120)
        while True:
            try:
                self.revisar_resultados()
            except Exception as exc:  # noqa: BLE001 — el ciclo nunca debe morir
                print(f"aviso: ciclo de resultados: {exc}")
            time.sleep(6 * 3600)

    # ---------- 🌮 Tampiqueando ----------
    def _aviso_tampico(self, texto: str) -> None:
        self._tamp("tp_chuy", "libre", texto[:90])
        with self.lock:
            self.log.append({"t": time.time(), "quien": "productora", "texto": texto})
            self._tocar()
        self.avisar_chat("productora", texto, importante=True)

    def _ciclo_tampico(self) -> None:
        """Cada 15 min: Toño manda los primeros WhatsApp a negocios nuevos (si lo prendiste, con tope y horario)."""
        from agentes import tampico
        time.sleep(90)
        while True:
            try:
                tampico.enviar_pendientes(self._aviso_tampico)
            except Exception as exc:  # noqa: BLE001
                print(f"aviso: tampiqueando: {exc}")
            time.sleep(900)

    QUIEN_TAMP = {"buscar": ("tp_lupita", "Busco negocios en Google Maps…"), "plan": ("tp_fer", "Planeando la visita…"),
                  "dron": ("tp_paco", "Busco lugares para volar 🚁"), "formatos": ("tp_fer", "Viendo qué hacen los foodies…"),
                  "remarketing": ("tp_mar", "Ideas para reusar lo publicado…"), "publicar": ("tp_mar", "Publicando…")}

    def _tamp(self, agente: str, estado: str, dice: str = "") -> None:
        with self.lock:
            a = self.tamp_agentes.setdefault(agente, {"id": agente})
            a["estado"] = estado
            if dice:
                a["dice"], a["dice_t"] = dice, time.time()
            self._tocar()

    def _tampico_cuenta(self) -> dict:
        """Para la tele del ala: cuántos negocios van en cada paso."""
        if time.time() - getattr(self, "_tamp_t", 0) < 60:
            return self._tamp_cache
        try:
            from agentes import tampico
            n = tampico.cargar()["negocios"]
            self._tamp_cache = {"contactados": sum(1 for x in n if x["estado"] in ("contactado", "respondio")),
                                "interesados": sum(1 for x in n if x["estado"] in ("interesado", "plan", "grabado")),
                                "publicados": sum(1 for x in n if x["estado"] == "publicado")}
        except Exception:  # noqa: BLE001
            self._tamp_cache = {}
        self._tamp_t = time.time()
        return self._tamp_cache

    def tampico_accion(self, datos: dict) -> dict:
        a = str(datos.get("accion") or "")
        quien = self.QUIEN_TAMP.get(a)
        if not quien:
            return self._tampico_accion(datos)
        self._tamp(quien[0], "trabajando", quien[1])
        try:
            r = self._tampico_accion(datos)
        except Exception:
            self._tamp(quien[0], "libre", "Uy, algo falló 😕")
            raise
        resumen = {"buscar": lambda r: f"¡Encontré {r.get('nuevos', 0)} negocio(s) nuevo(s)!",
                   "dron": lambda r: f"{r.get('nuevos', 0)} lugar(es) nuevo(s) para volar ✔",
                   "plan": lambda r: "¡Plan de visita listo! 🎬", "formatos": lambda r: "Te dejé 5 formatos nuevos 🧪",
                   "remarketing": lambda r: "Ideas listas ♻️", "publicar": lambda r: "Subiendo a las redes…"}
        self._tamp(quien[0], "libre", resumen[a](r) if "error" not in r else str(r["error"])[:80])
        return r

    def _tampico_accion(self, datos: dict) -> dict:
        from agentes import tampico
        a = str(datos.get("accion") or "")
        ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = None, "tampico", None
        if a == "buscar":
            return tampico.buscar_negocios(str(datos.get("tipo") or "restaurantes")[:60], str(datos.get("zona") or "Tampico"),
                                           int(datos.get("cuantos") or 20))
        if a == "mover":
            return tampico.mover(str(datos.get("id")), str(datos.get("estado")), str(datos.get("nota") or "")[:200])
        if a == "plan":
            return tampico.plan_visita(str(datos.get("id")), str(datos.get("notas") or "")[:1500])
        if a == "dron":
            return tampico.planear_dron()
        if a == "dron_usado":
            with tampico._candado:
                d = tampico.cargar()
                for x in d["dron"]:
                    if x["id"] == datos.get("id"):
                        x["usado"] = not x.get("usado")
                tampico.guardar(d)
            return {"ok": True}
        if a == "formatos":
            return tampico.proponer_formatos()
        if a == "elegir_formato":
            with tampico._candado:
                d = tampico.cargar()
                for f in d["formatos"]:
                    f["elegido"] = f["id"] == datos.get("id")
                tampico.guardar(d)
            return {"ok": True}
        if a == "remarketing":
            return tampico.ideas_remarketing()
        if a == "ajustes":
            with tampico._candado:
                d = tampico.cargar()
                aj = d["ajustes"]
                if "propuesta" in datos:
                    aj["propuesta"] = str(datos["propuesta"])[:1500]
                for k in ("envio_auto", "responder_auto"):
                    if k in datos:
                        aj[k] = bool(datos[k])
                if "mensajes_dia" in datos:
                    aj["mensajes_dia"] = max(0, min(30, int(datos["mensajes_dia"] or 0)))
                tampico.guardar(d)
            return {"ok": True, "ajustes": aj}
        if a == "publicar":
            threading.Thread(target=tampico.publicar, args=(str(datos.get("id")),), daemon=True).start()
            return {"ok": True}
        return {"error": "¿Qué hago?"}

    def probar_ssh(self, compu: str) -> dict:
        """Le pide a una compu de la sala que pruebe entrar al servidor por SSH con su llave (trabajo fijo «probar_ssh»)."""
        import requests

        from agentes.edicion_remota import SALA_URL
        host = config.env("SSH_HOST", "")
        if not host:
            m = re.match(r"(?:https?://)?(\d+)-(\d+)-(\d+)-(\d+)\.sslip\.io", URL_PUBLICA or "")
            host = ".".join(m.groups()) if m else urlparse(URL_PUBLICA or "").hostname or ""
        if not host:
            return {"error": "No sé la dirección del servidor (pon SSH_HOST en el .env)."}
        salida = config.SALIDA / "_ssh"
        salida.mkdir(parents=True, exist_ok=True)
        try:
            r = requests.post(f"{SALA_URL}/interno/trabajo", timeout=10, json={
                "tipo": "probar_ssh", "origen": "oficina", "etiqueta": "Probar SSH", "compu": compu,
                "parametros": {"host": host}, "entradas": [], "salida": str(salida)}).json()
        except (requests.RequestException, ValueError) as exc:
            return {"error": f"La sala no contestó: {exc}"}
        tid = r.get("id")
        if not tid:
            return {"error": r.get("error") or "La sala no aceptó la prueba."}
        for _ in range(40):
            time.sleep(3)
            try:
                e = requests.get(f"{SALA_URL}/interno/trabajo/{tid}", timeout=5).json()
            except (requests.RequestException, ValueError):
                continue
            if e.get("estado") == "listo":
                return {"ok": True, "mensaje": "✅ ¡Entró! Esa compu ya puede entrar a tu servidor sin contraseña: en su "
                                               "PowerShell escribe  ssh ubuntu@" + host}
            if e.get("estado") in ("error", "cancelado"):
                return {"ok": False, "mensaje": "❌ " + str(e.get("error") or "No pudo.")
                        + ("\n\nSi dice que el servidor no tiene la llave: dale al 🔄 de arriba para actualizar y vuelve a probar."
                           if "llave" in str(e.get("error")) else "")}
        try:
            requests.post(f"{SALA_URL}/interno/cancelar/{tid}", json={}, timeout=5)
        except requests.RequestException:
            pass
        return {"ok": False, "mensaje": "⏳ Esa compu no tomó la prueba a tiempo. ¿Tiene la versión nueva? Corre INSTALAR_SALA.bat en ella."}

    def _version(self) -> dict:
        """Cuándo se actualizó el servidor y si ya pediste «Actualizar ya»."""
        repo = config.BASE.parent
        try:
            ultima = (repo / ".ultima_actualizacion").read_text(encoding="utf-8").strip()
        except OSError:
            ultima = ""
        return {"ultima": ultima, "pedida": (repo / ".actualizar_ya").exists(),
                "esperando": (repo / ".autoactualizar_esperando").exists()}

    def _lecciones(self) -> list:
        from agentes import lecciones
        return lecciones.todas()[-80:]

    def _canales(self) -> list:
        from agentes import canales
        return [{**c, "conectado": canales.conectado(c["id"])} for c in canales.lista()]

    def _agenda_cache(self) -> list:
        from agentes import agenda
        ahora = time.time()
        if ahora - getattr(self, "_agenda_t", 0) > 20:
            try:
                self._agenda_lista = agenda.proximos()
            except Exception as exc:  # noqa: BLE001
                print(f"aviso: agenda: {exc}")
                self._agenda_lista = []
            self._agenda_t = ahora
        return self._agenda_lista

    def a_la_vez(self) -> int:
        return int(estilo.cargar()["ajustes"].get("videos_a_la_vez", 3) or 1)

    def en_produccion(self) -> int:
        with self.lock:
            return sum(1 for p in self.proyectos.values() if p["estado"] in ("produccion", "publicando"))

    def _arrancar_mejor(self, candidatas: list[dict]) -> bool:
        """Piloto automático: Paola arranca las mejores ideas sin esperar tu 👍, hasta «videos a la vez» (las demás se
        quedan en la bandeja). Primero las que pediste tú; luego las de más potencial, y las inspiradas en un video
        que pega."""
        orden = {"alto": 0, "medio": 1, "bajo": 2}
        lugares = max(0, self.a_la_vez() - self.en_produccion())
        if not lugares:
            return False
        from agentes import director
        # 🎯 el director manda: primero el canal que va más arriba en tus prioridades; con enfoque, solo ese canal
        candidatas = [c for c in candidatas if director.permitido(director.categoria_canal(c.get("canal")))]
        mejores = sorted(candidatas, key=lambda c: (director.rango(director.categoria_canal(c.get("canal"))), not c.get("idea_jefe"),
                                                    orden.get(c.get("potencial_vistas"), 3), not c.get("inspiracion")))
        arrancadas = []
        with self.lock:  # si ya hay un video de lo mismo trabado o en producción, no se arranca otro (salían repetidos)
            vistas = {p["id"].split("~")[0] for p in self.proyectos.values() if p["estado"] in ("error", "produccion")}
        from agentes import prueba as prueba_mod
        sin_cel = None  # se pregunta una sola vez
        for mejor in mejores:
            if len(arrancadas) >= lugares:
                break
            # 📱 videos de apps de «Apps que sí pagan» = 100% grabación: sin cel listo, no se arrancan
            if (estilo.cargar()["ajustes"].get("solo_grabacion", True) and not mejor["app_id"].startswith("tema:")
                    and (mejor.get("canal") or "principal") == "principal"):
                if sin_cel is None:
                    sin_cel = not prueba_mod.celular_disponible()
                if sin_cel:
                    continue
            base = mejor["app_id"].split("~")[0]
            if base in vistas:  # nada de dos videos de la misma app a la vez
                continue
            with self.lock:
                p = next((x for x in reversed(self.propuestas)
                          if x["app_id"] == mejor["app_id"] and x["estado"] == "pendiente"), None)
            if not p:
                continue
            with self.lock:
                self.log.append({"t": time.time(), "quien": "productora",
                                 "texto": f"🚀 Piloto automático: arranqué «{p.get('angulo') or p['titulo']}»"})
            if self.responder_idea(p["id"], "aprobar").get("error"):
                continue
            vistas.add(base)
            arrancadas.append(p.get("angulo") or p["titulo"])
        if not arrancadas:
            return False
        solo = estilo.cargar()["ajustes"].get("publicar_solo")
        self.avisar_jefe(f"🚀 Piloto automático: arranqué {len(arrancadas)} video(s): "
                         + "; ".join(f"«{a}»" for a in arrancadas) + ". "
                         + ("Cuando estén, Carla los programa solos en la 📅 agenda." if solo else
                            "Te aviso cuando estén para que los revises.") + " Las otras ideas siguen en tu bandeja.")
        return True

    def limpiar_tareas(self, agente: str | None = None) -> dict:
        """Quita del historial las tareas terminadas (hechas, fallidas o canceladas). El gasto no se pierde."""
        with self.lock:
            antes = len(self.tareas)
            self.tareas = [t for t in self.tareas
                           if t["estado"] in ACTIVAS or (agente and t["agente"] != agente)]
            n = antes - len(self.tareas)
            self._tocar()
        return {"ok": True, "borradas": n}

    def descartar_ideas(self) -> dict:
        """Limpia la bandeja de ideas sin contarlo como 'no me gustó' (no afecta lo que Paola aprende)."""
        with self.lock:
            n = 0
            for p in self.propuestas:
                if p["estado"] == "pendiente":
                    p["estado"], n = "descartada", n + 1
            self.log.append({"t": time.time(), "quien": "jefe", "texto": f"🧹 Limpió la bandeja ({n} ideas)"})
            self._tocar()
        threading.Thread(target=self.decir, args=("productora", "Listo jefe, bandeja limpia."), daemon=True).start()
        return {"ok": True, "descartadas": n}

    def responder_idea(self, pid: str, accion: str, texto: str = "") -> dict:
        with self.lock:
            p = next((x for x in self.propuestas if x["id"] == pid), None)
            if not p or p["estado"] != "pendiente":
                return {"error": "Esa idea ya no está pendiente."}
            self.log.append({"t": time.time(), "quien": "jefe", "texto": (
                {"aprobar": "👍 ", "rechazar": "👎 ", "comentar": "💬 "}[accion] + p["titulo"] + (f": {texto}" if texto else ""))})
            if accion == "comentar":
                p["comentarios"].append(texto)
                self.preferencias.append(f"Sobre '{p['titulo']}': {texto}")
                self._tocar()
                threading.Thread(target=self.decir, args=("productora", "Anotado, jefe. Lo tomo en cuenta."), daemon=True).start()
                return {"ok": True}
            p["estado"] = "aprobada" if accion == "aprobar" else "rechazada"
            if accion == "rechazar":
                self.preferencias.append(f"No le gustó '{p['titulo']}'" + (f": {texto}" if texto else ""))
            self._tocar()
        if accion == "aprobar":
            self.iniciar_proyecto(p, notas="\n".join(p["comentarios"]))
        else:
            threading.Thread(target=self.decir, args=(
                "productora", "Entendido, la descarto." + (" Ya aprendí qué no te gusta." if texto else "")), daemon=True).start()
        return {"ok": True}

    # ---------- proyectos ----------
    def iniciar_proyecto(self, propuesta: dict, notas: str = "") -> None:
        app_id = propuesta["app_id"]
        if propuesta.get("miniatura_idea"):  # 🎁 el empaque que Paola pensó desde la idea
            notas = (notas + f"\nEmpaque que propuso Paola: título «{propuesta.get('angulo', '')}», miniatura: "
                             f"{propuesta['miniatura_idea']}").strip()
        with self.lock:
            # otro video de una app que ya tiene proyecto: carpeta nueva (com.app~2) para no pisar el anterior
            n = 2
            while app_id in self.proyectos:
                app_id = f"{propuesta['app_id']}~{n}"
                n += 1
            carpeta = config.SALIDA / app_id  # de dónde salió la idea (nombre real si no está en Play Store)
            carpeta.mkdir(parents=True, exist_ok=True)
            (carpeta / "origen.json").write_text(json.dumps(
                {"nombre": propuesta["titulo"], "angulo": propuesta.get("angulo", ""), "fuera_de_play": propuesta.get("fuera_de_play", False),
                 "tema": propuesta.get("tema", ""), "formato": propuesta.get("formato", ""),
                 "canal": propuesta.get("canal") or "principal",
                 "ya_instalada": bool(propuesta.get("ya_instalada")), "grabar_cel": bool(propuesta.get("grabar_cel"))},
                ensure_ascii=False), encoding="utf-8")
            self.proyectos[app_id] = {"id": app_id, "titulo": propuesta["titulo"], "angulo": propuesta.get("angulo", ""),
                                      "estado": "produccion", "etapa": "investigar", "etapas": {},
                                      "creado": time.time(), "error": None, "notas": notas, "publicado": None,
                                      "canal": propuesta.get("canal") or "principal"}
            self._tocar()
        threading.Thread(target=self._producir, args=(app_id, notas, None, set()), daemon=True).start()

    def _marcar(self, app_id: str, etapa: str, estado: str) -> None:
        with self.lock:
            p = self.proyectos[app_id]
            p.setdefault("etapas", {})[etapa] = estado
            if estado == "trabajando":
                p["etapa"] = etapa
            self._tocar()

    def _producir(self, app_id: str, notas: str, desde: str | None, saltar: set) -> None:
        """Reparte el video entre el equipo. Cada etapa arranca en cuanto tiene lo que necesita,
        así que varias corren al mismo tiempo (ver canal.DEPENDE)."""
        import canal

        titulo = self.proyectos[app_id]["titulo"]
        with self.lock:  # ⏸ si esperaba tu compu con Claude, esa espera termina aquí (la tarea vieja se cierra)
            espera = self.proyectos[app_id].pop("espera_compu", None)
            for t in self.tareas if espera else []:
                if t["id"] == espera.get("tarea") and t["estado"] in ACTIVAS:
                    t.update(estado="cancelada", espera="", fin=time.time())
        try:
            prod = canal.Produccion(app_id, con_web=True, desde=desde, notas=notas)
            if desde:
                saltar = set(canal.DEPENDE) - prod.rehacer
            if "guion" in saltar and not canal.leer_guion(prod.carpeta):  # guion viejo sin escenas: se escribe otra vez
                saltar = set(saltar) - canal.afectadas("guion")
            for e in canal.ETAPAS:  # lo que ya está hecho solo se carga (el orden respeta dependencias)
                if e in saltar:
                    prod.cargar(e)
        except Exception as exc:  # noqa: BLE001
            return self._fallo_proyecto(app_id, "productora", exc)

        etapas = [e for e in canal.ETAPAS if e not in saltar]
        listas = {e: threading.Event() for e in canal.DEPENDE}
        for e in saltar:
            listas[e].set()
            self._marcar(app_id, e, "hecha")
        fallo: dict = {}
        tareas = {e: self.nueva_tarea(ETAPA_AGENTE[e], e, app_id, titulo) for e in etapas}
        for e in etapas:
            self._marcar(app_id, e, "esperando")

        self.decir("productora", f"¡Perfecto! Arrancamos con {titulo}")
        primeras = [e for e in etapas if all(d in saltar for d in canal.DEPENDE[e])]
        for e in primeras:
            self.tarea(tareas[e], espera="Paola le está trayendo el encargo")
        encargos = []
        for e in primeras:
            ag = ETAPA_AGENTE[e]
            encargos.append((ag, f"{self.agentes[ag]['nombre']}, te toca: {ACCION[e].lower()} de {titulo}"))
        self.recorrido("productora", encargos)

        hilos = [threading.Thread(target=self._trabajar, args=(prod, e, tareas[e], listas, fallo), daemon=True)
                 for e in etapas]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        if fallo:
            return self._fallo_proyecto(app_id, fallo["agente"], fallo["exc"])
        with self.lock:
            espera = self.proyectos[app_id].get("espera_compu")
            if espera:  # ⏸ lo demás quedó hecho; la edición sigue cuando prendas tu compu (ver _reanudar_espera_compu)
                espera["listo"] = True
                self._tocar()
                return
        try:
            prod.cerrar()
        except Exception as exc:  # noqa: BLE001
            return self._fallo_proyecto(app_id, "productora", exc)
        with self.lock:
            p = self.proyectos[app_id]
            p["estado"], p["etapa"] = "revision", "revision"
            p["reanudado"] = 0
            solo = estilo.cargar()["ajustes"].get("publicar_solo") or p.pop("rehecho", False)  # 🔁 ya estaba publicado: sube solo
            if solo:  # 🚀 confías en el equipo: Carla lo programa en el siguiente horario libre de la agenda
                p["estado"], p["privacidad"], p["titulo_n"] = "publicando", "public", 1
            self._tocar()
        if solo:
            self.decir("productora", f"{titulo} quedó listo: Carla, prográmalo en la agenda 📅")
            threading.Thread(target=self._publicar, args=(app_id, 1), daemon=True).start()
            return
        self.avisar_jefe(f"¡Jefe! El video de {titulo} está listo. ¿Lo revisas?")

    def _trabajar(self, prod, etapa: str, t: dict, listas: dict, fallo: dict) -> None:
        """Una etapa: esperar lo que necesita, esperar turno del agente, trabajar y entregar."""
        import canal
        from agentes import edicion_remota

        agente, app_id = t["agente"], t["proyecto"]
        nombre = self.agentes[agente]["nombre"]
        try:
            deps = canal.DEPENDE[etapa]
            if any(not listas[d].is_set() for d in deps):
                self.tarea(t, espera="Espera " + " y ".join(QUE_ES.get(d, d) for d in deps))
            for d in deps:
                listas[d].wait()
            if fallo:
                self.tarea(t, estado="cancelada", espera="", fin=time.time())
                self._marcar(app_id, etapa, "cancelada")
                listas[etapa].set()  # que las que dependen de esta también se enteren
                return
            turno = self.turnos[agente]
            self.tarea(t, estado="en_cola", espera="")
            if not turno.acquire(blocking=False):
                self.tarea(t, espera=f"{nombre} termina otra tarea primero")
                self.decir(agente, f"Termino lo que tengo y sigo con {t['titulo']}", al_log=False)
                turno.acquire()
        except Exception as exc:  # noqa: BLE001
            fallo.setdefault("exc", exc)
            fallo.setdefault("agente", agente)
            listas[etapa].set()
            return
        try:
            self.tarea(t, estado="trabajando", inicio=time.time(), espera="")
            self._marcar(app_id, etapa, "trabajando")
            self.poner(agente, estado="trabajando", proyecto=app_id)
            self.decir(agente, random.choice(FRASES[agente]), al_log=False)
            ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = app_id, etapa, t
            ia.contexto.canal = self.proyectos.get(app_id, {}).get("canal") or "principal"
            ultimo = {"t": 0.0, "paso": ""}

            def al_avanzar(paso, fraccion, t=t, agente=agente):
                if paso == ultimo["paso"] and time.time() - ultimo["t"] < 2:
                    return
                cambio_de_paso = paso.split(" ")[0] != ultimo["paso"].split(" ")[0]
                ultimo.update(t=time.time(), paso=paso)
                self.tarea(t, paso=paso, avance=round(fraccion, 3))
                if cambio_de_paso:
                    self.decir(agente, paso + "…", al_log=False)
            editor.contexto.al_avanzar = al_avanzar
            try:
                prod.etapa(etapa)
            except edicion_remota.EsperandoCompuClaude as exc:
                # ⏸ no es falla: queda esperando tu compu con Claude; la agenda lo retoma desde aquí en cuanto la prendas
                with self.lock:
                    self.proyectos[app_id]["espera_compu"] = {"desde": time.time(), "tarea": t["id"]}
                self.tarea(t, estado="esperando", espera=str(exc))
                self._marcar(app_id, etapa, "esperando")
                self.poner(agente, estado="libre", proyecto=None)
                self.decir(agente, f"{t['titulo']}: {exc}", al_log=False)
                return
            except Exception as exc:  # noqa: BLE001
                fallo.setdefault("exc", exc)
                fallo.setdefault("agente", agente)
                self.tarea(t, estado="fallo", fin=time.time(), error=str(exc)[:300])
                self._marcar(app_id, etapa, "fallo")
                self.poner(agente, estado="libre", proyecto=None)
                self.decir(agente, f"¡Ups! Algo falló: {str(exc)[:120]}")
                return
            self.tarea(t, estado="hecha", fin=time.time())
            self._marcar(app_id, etapa, "hecha")
            if etapa == "investigar" and getattr(prod, "prueba", None):
                threading.Thread(target=self.ideas_de_anuncios, args=(app_id,), daemon=True).start()
            self.poner(agente, estado="libre", proyecto=None)
            # entregar: a quienes siguen (todos a la vez apenas llega con el primero) o a Paola si es lo último
            siguientes = sorted({ETAPA_AGENTE[e] for e, deps in canal.DEPENDE.items() if etapa in deps})
            if siguientes:
                paradas = [(s, f"{self.agentes[s]['nombre']}, te dejo {ENTREGA[agente]} de {t['titulo']}") for s in siguientes]
            else:
                paradas = [("productora", f"Paola, listo {ENTREGA[agente]} de {t['titulo']} ✔")]
            self.recorrido(agente, paradas, al_llegar=lambda i: listas[etapa].set())
        finally:
            listas[etapa].set()
            self.turnos[agente].release()

    def _esperar_cupo(self, app_id: str, titulo_n: int, avisar: bool = True) -> None:
        """⏳ YouTube llegó al límite de subidas del canal (se libera solo en ~24 h): el video queda listo en fila y
        se reintenta solo cada 3 horas, sin marcarlo como error."""
        with self.lock:
            p = self.proyectos[app_id]
            cid = p.get("canal") or "principal"
            p["estado"], p["error"] = "revision", None
            p["cupo"] = {"reintento": self.cupo_lleno.get(cid, time.time() + 3 * 3600), "titulo_n": titulo_n}
            self._tocar()
            en_fila = sum(1 for x in self.proyectos.values() if x.get("cupo") and (x.get("canal") or "principal") == cid)
        if avisar:
            from agentes import canales
            nombre = canales.get(cid).get("nombre") or cid
            self.avisar_jefe(f"⏳ YouTube dice que «{nombre}» ya llegó a su límite de videos subidos por hoy (es un tope de "
                             f"YouTube, se libera solo en unas 24 h). Dejé {en_fila} video(s) listo(s) en fila: los subo "
                             "solos en cuanto haya cupo, reintentando cada 3 horas.")

    def _reintentar_cupo(self) -> None:
        """Cada 10 min: si ya pasó la hora de reintento de un canal, prueba a subir UN video en fila (si entra, siguen)."""
        ahora = time.time()
        with self.lock:
            listos = sorted((p for p in self.proyectos.values() if p.get("cupo") and p["estado"] == "revision"
                             and p["cupo"]["reintento"] <= ahora), key=lambda p: p["creado"])
            por_canal = {}
            for p in listos:
                por_canal.setdefault(p.get("canal") or "principal", p)
        for cid, p in por_canal.items():
            if self.cupo_lleno.get(cid, 0) > ahora:
                continue
            with self.lock:
                n = p["cupo"].get("titulo_n", 1)
                p.pop("cupo", None)
                p["estado"] = "publicando"
                self._tocar()
            threading.Thread(target=self._publicar, args=(p["id"], n), daemon=True).start()

    def _reintentar_busqueda(self) -> None:
        """🔎 Cada 10 min: los videos que tronaron al investigar porque falló la búsqueda en internet se reintentan
        solos, UNO por vuelta (máx. 3 veces cada uno, con 6 h entre intentos). Los repetidos se descartan."""
        if self.demo:
            return
        from agentes import director
        ahora = time.time()
        with self.lock:
            trabados = sorted((p for p in self.proyectos.values() if p["estado"] == "error" and p.get("etapa") == "investigar"
                               and (p.get("error") or "").startswith("La búsqueda en internet falló")),
                              key=lambda p: p.get("creado", 0))
            unicos: dict[str, dict] = {}
            for p in trabados:
                if unicos.setdefault(p["id"].split("~")[0], p) is not p:  # ya hay uno más viejo de lo mismo
                    p["estado"] = "descartado"
                    self.log.append({"t": ahora, "quien": "productora",
                                     "texto": f"🗑️ Descarté un repetido que estaba trabado: {p['titulo']}"})
            if len(unicos) < len(trabados):
                self._tocar()
        if self.en_produccion() >= self.a_la_vez():
            return
        listos = [p for p in unicos.values() if p.get("reint_busqueda", 0) < 3
                  and ahora - p.get("reint_busqueda_t", 0) >= 6 * 3600
                  and director.permitido(director.categoria_canal(p.get("canal")))]
        if not listos:
            return
        p = min(listos, key=lambda p: (p.get("reint_busqueda", 0), p.get("creado", 0)))
        with self.lock:
            p["reint_busqueda"], p["reint_busqueda_t"] = p.get("reint_busqueda", 0) + 1, ahora
        self.decir("productora", f"Reintento {p['titulo']}: se había trabado la búsqueda en internet "
                                 f"(intento {p['reint_busqueda']} de 3).")
        self.accion_proyecto(p["id"], "reintentar")

    def _reanudar_espera_compu(self) -> None:
        """⏸ Cada minuto: los videos que esperan tu compu siguen desde la edición en cuanto hay lugar en ella (uno por
        lugar libre; lo demás ya hecho no se repite). Dónde se edita cada categoría lo dice director.maquina."""
        ahora = time.time()
        with self.lock:
            esperan = sorted((p for p in self.proyectos.values() if p["estado"] == "produccion"
                              and (p.get("espera_compu") or {}).get("listo")), key=lambda p: p["espera_compu"].get("desde", 0))
            # los que acabo de retomar aún no ocupan su lugar en la sala (se están preparando)
            recien = [p for p in self.proyectos.values() if p["estado"] == "produccion"
                      and ahora - p.get("compu_retomado", 0) < 600]
        if not esperan:
            return
        from agentes import director, edicion_remota
        auto = estilo.cargar()["ajustes"].get("cerebro_edicion", "hibrido") == "auto"
        enfoque = director.estado()["enfoque"]
        usados = sum(1 for p in recien if director.maquina(director.categoria_canal(p.get("canal"))) != "servidor")
        libres: dict = {}  # regla → lugares libres en tus compus (se pregunta una vez por vuelta)
        for p in esperan:
            categoria = director.categoria_canal(p.get("canal"))
            regla = director.maquina(categoria)
            if regla == "compu" and enfoque and enfoque != categoria:
                continue  # 🎯 con enfoque en otra categoría, la sala no se lo daría a ninguna compu
            if regla == "compu" or (not regla and not auto):  # (sin regla y con editor automático ya no espera a Claude)
                if regla not in libres:
                    tipo = edicion_remota.tipo_en_compu() if regla else "edu_ia"
                    compus, n = edicion_remota.lugares(tipo, regla or "") if tipo else (0, 0)
                    libres[regla] = n if compus else 0
                if libres[regla] <= usados:
                    continue
            if regla != "servidor":
                usados += 1
            with self.lock:
                p["compu_retomado"] = time.time()
                p["espera_compu"]["listo"] = False  # que el siguiente minuto no lo retome dos veces
                hechas = {e for e, est in (p.get("etapas") or {}).items() if est == "hecha"}
                self._tocar()
            donde = ("Va en el servidor" if regla == "servidor" else "Ya hay lugar en tu compu" if regla
                     else "Ya hay lugar en tu compu con Claude")
            self.decir("editor", f"{donde}: sigo con la edición de {p['titulo']}")
            threading.Thread(target=self._producir, args=(p["id"], p.get("notas", ""), None, hechas), daemon=True).start()

    def _fallo_proyecto(self, app_id: str, quien: str, exc: Exception) -> None:
        import canal

        if isinstance(exc, canal.GuionRechazado):  # 🚫 Gabi se negó: se descarta (en «error» se reintentaría cada hora)
            with self.lock:
                p = self.proyectos[app_id]
                p["estado"], p["error"] = "descartado", str(exc)[:400]
                self.log.append({"t": time.time(), "quien": quien, "texto": f"🚫 Descartado: {p['titulo']} ({p['error']})"})
                self._tocar()
            self.avisar_jefe(f"No hice {p['titulo']}: {p['error']}")
            return
        with self.lock:
            p = self.proyectos[app_id]
            p["estado"], p["error"] = "error", str(exc)[:400]
            self._tocar()
        self.decir(quien, f"¡Ups! Algo falló con {p['titulo']}: {str(exc)[:120]}")
        self.avisar_jefe(f"Jefe, {p['titulo']} tuvo un problema. Está en tu bandeja.")

    def accion_proyecto(self, app_id: str, accion: str, texto: str = "", titulo_n: int = 1, privacidad: str = "",
                        titulo_libre: str = "", reemplazar: bool = False) -> dict:
        if accion == "mejorar_titulo":  # fuera del candado: tarda unos segundos en lo que contesta Claude
            return self.mejorar_titulo(app_id, texto)
        if accion in ("reeditar", "rehacer", "borrar_youtube"):
            return self._rehacer_publicado(app_id, accion, texto, reemplazar)
        with self.lock:
            p = self.proyectos.get(app_id)
            if not p:
                return {"error": "No existe ese proyecto."}
            if accion == "publicar" and p["estado"] == "revision" and titulo_libre.strip():
                titulo_n = self._usar_titulo(app_id, titulo_libre)  # tu propio título (4ª opción)
                if not titulo_n:
                    return {"error": "No pude guardar tu título. Intenta de nuevo."}
            if accion == "publicar" and p["estado"] == "revision":
                p["estado"], p["etapa"], p["error"] = "publicando", "publicar", None
                p["titulo_n"], p["privacidad"] = titulo_n, privacidad if privacidad in ("public", "unlisted", "private") else ""
                self.log.append({"t": time.time(), "quien": "jefe", "texto": f"✅ Aprobado para publicar: {p['titulo']}"})
                self._tocar()
                threading.Thread(target=self._publicar, args=(app_id, titulo_n), daemon=True).start()
            elif accion == "reintentar" and p["estado"] == "error" and p.get("etapa") == "publicar":
                # falló al publicar: se vuelve a intentar publicar (sin pasar otra vez por tu revisión).
                # Si el video ya había subido (el error lo trae), se anota para no subirlo dos veces.
                m = re.search(r"videoId=([\w-]{6,})", p.get("error") or "")
                if m:
                    f = config.SALIDA / app_id / "publicado.json"
                    pub = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
                    if not pub.get("youtube"):
                        pub["youtube"] = f"https://youtu.be/{m.group(1)}"
                        f.write_text(json.dumps(pub, ensure_ascii=False, indent=2), encoding="utf-8")
                p["estado"], p["error"] = "publicando", None
                self._tocar()
                threading.Thread(target=self._publicar, args=(app_id, p.get("titulo_n", 1)), daemon=True).start()
            elif accion == "desprogramar" and p["estado"] == "publicado" and (p.get("publicado") or {}).get("programado_utc"):
                threading.Thread(target=self._desprogramar, args=(app_id,), daemon=True).start()
            elif accion == "poner_miniatura" and p["estado"] == "publicado":  # volver a intentar poner la miniatura
                threading.Thread(target=self._reintentar_miniatura, args=(app_id,), daemon=True).start()
            elif accion == "cambios" and p["estado"] in ("revision", "error"):
                p["estado"], p["etapa"], p["error"] = "produccion", "guion", None
                p["notas"] = (p.get("notas", "") + "\n" + texto).strip()
                self.log.append({"t": time.time(), "quien": "jefe", "texto": f"✏️ Cambios a {p['titulo']}: {texto}"})
                self.preferencias.append(f"En un guion pidió: {texto}")
                self._tocar()
                threading.Thread(target=self._producir, args=(app_id, p["notas"], "guion", set()), daemon=True).start()
            elif accion == "reintentar" and p["estado"] == "error":
                hechas = {e for e, est in (p.get("etapas") or {}).items() if est == "hecha"}
                p["estado"], p["error"] = "produccion", None
                self._tocar()
                threading.Thread(target=self._producir, args=(app_id, p.get("notas", ""), None, hechas), daemon=True).start()
            elif accion == "subir_blog" and p["estado"] == "publicado" and p.get("blog_pendiente"):
                threading.Thread(target=self._subir_blog, args=(app_id,), daemon=True).start()
            elif accion == "miniatura":
                return self.elegir_miniatura(app_id, titulo_n - 1)
            elif accion == "descartar" and p["estado"] in ("revision", "error"):
                p["estado"] = "descartado"
                self.log.append({"t": time.time(), "quien": "jefe", "texto": f"🗑️ Descartado: {p['titulo']}"})
                self._tocar()
            else:
                return {"error": "Esa acción no se puede hacer ahora."}
        return {"ok": True}

    # ---------- 🎬 sala de edición central ----------
    def edicion_central(self) -> dict:
        """Todo lo que se edita, en todas las oficinas: compus (y servidor) con su uso, y lo que va de cada video."""
        from agentes import expedientes_fabrica as fb
        try:
            sala = requests.get(f"{SALA_URL}/api/estado", timeout=5).json()
        except (requests.RequestException, ValueError):
            sala = {"compus": [], "trabajos": [], "ajustes": {}, "cola": 0, "error": "La sala de edición no contesta."}
        with self.lock:
            edificio = [{"id": p["id"], "titulo": p["titulo"], "canal": p.get("canal") or "principal", "estado": p["estado"],
                         "etapa": p.get("etapa"), "error": p.get("error"), "etapas": p.get("etapas") or {}}
                        for p in sorted(self.proyectos.values(), key=lambda p: -p["creado"])
                        if p["estado"] in ("produccion", "publicando") or (p["estado"] == "error" and p.get("etapa") == "video")][:20]
        try:  # 🕵️ la oficina nueva de ¿Quién MATÓ a…?
            from agentes import quienmato
            r = quienmato.resumen()
            exp = [c for c in r["casos"] if c["id"] == r.get("actual")]
            exp_info = {"casos": [{"id": c["id"], "numero": c["numero"], "marca": c["marca"], "paso": c["paso"],
                                   "render_paso": next((p.get("detalle") or p.get("error") for p in c["pasos"] if p["clave"] == c["paso"]), ""),
                                   "render_avance": next((p.get("avance") for p in c["pasos"] if p["clave"] == "video" and c["paso"] == "video"), None),
                                   "error": next((p.get("error") for p in c["pasos"] if p["estado"] == "error"), None), "t_mov": c.get("mov")}
                                  for c in exp], "tema": None, "activa": r["activa"]}
        except Exception as exc:  # noqa: BLE001
            exp_info = {"casos": [], "error": str(exc)[:200]}
        return {"sala": sala, "edificio": edificio, "expedientes": exp_info, "ahora": time.time(),
                "cerebro": estilo.cargar()["ajustes"].get("cerebro_edicion", "hibrido")}

    def edicion_ajustes(self, d: dict) -> dict:
        from agentes import expedientes_fabrica as fb
        r = {}
        if "usar_todas" in d or "servidor_a_la_vez" in d:
            cuerpo = {}
            if "usar_todas" in d:
                cuerpo["usar_servidor"] = bool(d["usar_todas"])
            if "servidor_a_la_vez" in d:
                cuerpo["servidor_a_la_vez"] = int(d.get("servidor_a_la_vez") or 1)
            try:
                r["sala"] = requests.post(f"{SALA_URL}/api/ajustes", json=cuerpo, timeout=5).json()
            except (requests.RequestException, ValueError) as exc:
                return {"error": f"La sala de edición no contestó ({exc})."}
            if d.get("usar_todas"):  # todas cuentan: ninguna compu queda fuera para Expedientes, y el servidor de respaldo
                e = fb.estado()
                e["compus"] = {k: "respaldo" for k, v in (e.get("compus") or {}).items() if v == "no"} | \
                              {k: v for k, v in (e.get("compus") or {}).items() if v != "no"}
                e["servidor_respaldo"] = True
                fb._guardar_estado(e)
        if d.get("cerebro") in ("auto", "hibrido", "claude"):
            estilo.ajustar({"cerebro_edicion": d["cerebro"]})
        return {"ok": True, **r}

    def edicion_continuar(self) -> dict:
        """▶ Continuar: Expedientes reintenta sus casos con problema (desde el paso donde iban; si la compu ya tiene el
        video hecho, solo lo sube) y los videos del edificio que fallaron se retoman donde se quedaron."""
        from agentes import director, expedientes_fabrica as fb
        hechos = []
        e = director.estado()
        if e["pausa"] or "expedientes" in e["pausadas"]:  # ⏸️ pausado: no se re-prende ¿Quién MATÓ a…?
            hechos.append("¿Quién MATÓ a…?: en pausa, no lo toco")
        else:
            try:
                from agentes import quienmato
                quienmato.continuar()
                hechos.append("¿Quién MATÓ a…?: sigo desde el paso que iba")
            except Exception as exc:  # noqa: BLE001
                hechos.append(f"Expedientes falló: {str(exc)[:120]}")
        for p in list(self.proyectos.values()):
            if p["estado"] == "error" and director.categoria_canal(p.get("canal")) in e["pausadas"]:
                continue  # ⏸️ categoría en pausa (p. ej. Apps): no se retoma
            if p["estado"] == "error" and "error" not in self.accion_proyecto(p["id"], "reintentar"):
                hechos.append(f"Edificio: retomo «{p['titulo']}»")
        return {"ok": True, "hechos": hechos}

    def edicion_reinicio(self) -> dict:
        """🔄 Reinicio forzoso: la sala suelta lo trabado, Expedientes destraba sus casos y los videos del edificio que
        fallaron en la edición se reintentan."""
        from agentes import expedientes_fabrica as fb
        hechos = []
        try:
            r = requests.post(f"{SALA_URL}/api/reinicio", json={"minutos": 10}, timeout=10).json()
            hechos += [f"Sala: solté «{x}»" for x in r.get("cancelados") or []]
        except (requests.RequestException, ValueError) as exc:
            hechos.append(f"La sala no contestó ({exc})")
        from agentes import director
        e = director.estado()
        if e["pausa"] or "expedientes" in e["pausadas"]:  # ⏸️ pausado: no se re-prende ¿Quién MATÓ a…?
            hechos.append("¿Quién MATÓ a…?: en pausa, no lo toco")
        else:
            try:
                from agentes import quienmato
                quienmato.continuar()
                hechos.append("¿Quién MATÓ a…?: retomo el caso desde el paso que iba")
            except Exception as exc:  # noqa: BLE001
                hechos.append(f"Expedientes falló: {str(exc)[:120]}")
        for p in list(self.proyectos.values()):
            if p["estado"] == "error":
                if "error" not in self.accion_proyecto(p["id"], "reintentar"):
                    hechos.append(f"Edificio: reintento «{p['titulo']}»")
        with self.lock:
            self.log.append({"t": time.time(), "quien": "jefe", "texto": "🔄 Reinicio forzoso de la sala de edición"})
            self._tocar()
        return {"ok": True, "hechos": hechos or ["No había nada trabado. Todo sigue su curso."]}

    def _rehacer_publicado(self, app_id: str, accion: str, texto: str, reemplazar: bool) -> dict:
        """🔁 Reeditar (solo la edición) o rehacer (desde el guion) un video, aunque ya esté en YouTube: el nuevo se sube
        con la misma fecha. 🗑️ Borrar de YouTube solo cuando el jefe lo pide."""
        from agentes import youtube

        with self.lock:
            p = self.proyectos.get(app_id)
            if not p:
                return {"error": "no existe"}
            if p["estado"] in ("produccion", "publicando"):
                return {"error": "está trabajándose ahorita"}
            f = config.SALIDA / app_id / "publicado.json"
            pub = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
            canal_yt = pub.get("canal") or p.get("canal") or None
        if accion == "borrar_youtube":
            if not pub.get("youtube"):
                return {"error": "no está en YouTube"}
            if self.demo:
                time.sleep(0.5)
            else:
                try:
                    youtube.borrar_video(pub["youtube"], canal=canal_yt)
                except Exception as exc:  # noqa: BLE001
                    return {"error": f"YouTube no dejó: {str(exc)[:120]}"}
            with self.lock:
                pub.setdefault("borrados", []).append(pub.pop("youtube"))
                for k in ("programado", "programado_utc", "miniatura_puesta", "privacidad", "enlace_en_youtube"):
                    pub.pop(k, None)
                f.write_text(json.dumps(pub, ensure_ascii=False, indent=2), encoding="utf-8")
                if p["estado"] == "publicado":
                    p["estado"], p["etapa"] = "descartado", "descartado"
                p["publicado"] = pub
                self.log.append({"t": time.time(), "quien": "community", "texto": f"🗑️ Borré de YouTube: {p['titulo']}"})
                self._tocar()
            return {"ok": True}
        if not (config.SALIDA / app_id / "guion.json").exists():
            return {"error": "no tiene guion guardado"}
        with self.lock:
            if pub.get("youtube"):  # el que está en YouTube queda como «anterior»: el nuevo hereda su fecha
                pub["anterior"] = {k: pub.get(k) for k in ("youtube", "programado", "programado_utc", "titulo")}
                for k in ("youtube", "programado", "programado_utc", "miniatura_puesta", "miniatura_error", "privacidad",
                          "privacidad_pedida", "enlace_en_youtube"):
                    pub.pop(k, None)
                f.write_text(json.dumps(pub, ensure_ascii=False, indent=2), encoding="utf-8")
            p["reemplazar"] = bool(reemplazar and (pub.get("anterior") or {}).get("youtube"))
            p["rehecho"] = bool((pub.get("anterior") or {}).get("youtube"))
            p["estado"], p["error"] = "produccion", None
            p["etapa"] = "video" if accion == "reeditar" else "guion"
            if texto:
                p["notas"] = (p.get("notas", "") + "\n" + texto).strip()
            self.log.append({"t": time.time(), "quien": "jefe", "texto": f"{'🎬 Reeditar' if accion == 'reeditar' else '✏️ Rehacer'}: {p['titulo']}"
                             + (f" ({texto})" if texto else "")})
            self._tocar()
        threading.Thread(target=self._producir, args=(app_id, p.get("notas", ""), p["etapa"], set()), daemon=True).start()
        return {"ok": True}

    def _usar_titulo(self, app_id: str, titulo: str) -> int:
        """Agrega tu título a las opciones del guion y regresa su número. Gabi aprende cuál preferiste."""
        f = config.SALIDA / app_id / "guion.json"
        if not f.exists():
            return 0
        guion = json.loads(f.read_text(encoding="utf-8"))
        titulo = " ".join(titulo.split())[:100]
        titulos = guion.setdefault("titulos", [])
        if titulo not in titulos:
            titulos.append(titulo)
            f.write_text(json.dumps(guion, ensure_ascii=False, indent=1), encoding="utf-8")
        self.preferencias.append(f"Para «{self.proyectos[app_id]['titulo']}» no le gustaron los títulos propuestos "
                                 f"y publicó con este: {titulo}")
        return titulos.index(titulo) + 1

    def mejorar_titulo(self, app_id: str, texto: str) -> dict:
        """Tu idea de título → 3 versiones pulidas (Claude Haiku, fracciones de centavo). No cambia nada más del video."""
        texto = " ".join((texto or "").split())[:150]
        p = self.proyectos.get(app_id)
        if not p:
            return {"error": "No existe ese proyecto."}
        if len(texto) < 3:
            return {"error": "Escribe primero tu idea de título."}
        f = config.SALIDA / app_id / "guion.json"
        guion = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        exp_f = config.SALIDA / app_id / "expediente.json"
        resumen = (json.loads(exp_f.read_text(encoding="utf-8")) if exp_f.exists() else {}).get("resumen", "")
        if self.demo:
            time.sleep(1.5)
            base = texto.rstrip(".!? ")
            return {"ok": True, "costo": 0, "opciones": [f"{base} (lo probé)", f"¿{base}? Esto pasó", f"{base}: la verdad en 2026"]}
        antes = p.get("costo", 0)
        ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = app_id, "titulo", None
        sistema = (f"Eres Gabi, guionista del canal de YouTube «{config.CANAL_NOMBRE}» (público de México). "
                   "El jefe escribió su propia idea de título. Pule SU idea, no inventes otra.")
        pedido = (f"Video: {p['titulo']}\nDe qué trata: {resumen or 'ver títulos anteriores'}\n"
                  f"Títulos que ya le propusimos y NO le gustaron: {json.dumps(guion.get('titulos', [])[:3], ensure_ascii=False)}\n"
                  f"Su idea de título: «{texto}»\n\n"
                  "Dame 3 versiones mejoradas de SU idea: 1) casi igual pero mejor escrita, 2) con más curiosidad, "
                  "3) más directa para que salga en búsquedas de YouTube/Google. Reglas: respeta sus palabras clave y su "
                  "intención; español de México natural; máximo 70 caracteres; que den ganas de picarle sin mentir ni "
                  "prometer algo que el video no muestra; no inventes datos ni cifras; nada de todo en MAYÚSCULAS "
                  "(máximo una palabra); a lo mucho un emoji y solo si suma.")
        esquema = {"type": "object", "additionalProperties": False, "required": ["opciones"],
                   "properties": {"opciones": {"type": "array", "items": {"type": "string"}}}}
        try:
            r = ia.json_estructurado(sistema, pedido, esquema, tarea="guion", effort="low", que="mejorar tu título")
        except ia.ErrorIA as exc:
            return {"error": str(exc)}
        opciones = [" ".join(o.split())[:100] for o in r.get("opciones", []) if o.strip()][:3]
        return {"ok": True, "opciones": opciones, "costo": round(p.get("costo", 0) - antes, 5)}

    def _desprogramar(self, app_id: str) -> None:
        """📅 Sacar un video de la agenda: queda privado en YouTube y su horario se libera."""
        from agentes import youtube

        f = config.SALIDA / app_id / "publicado.json"
        pub = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        try:
            youtube.desprogramar(pub["youtube"])
        except Exception as exc:  # noqa: BLE001
            return self.avisar_jefe(f"No pude sacarlo de la agenda: {str(exc)[:200]}")
        pub["desprogramado"] = True
        f.write_text(json.dumps(pub, ensure_ascii=False, indent=2), encoding="utf-8")
        with self.lock:
            self.proyectos[app_id]["publicado"] = pub
            self._tocar()
        self.avisar_jefe(f"Listo: saqué de la agenda {self.proyectos[app_id]['titulo']}. Quedó privado en YouTube.")

    def poner_miniaturas_faltantes(self, canal_chat: str = "oficina", solo: str | None = None) -> dict:
        """🖼️ Videos ya subidos a YouTube sin miniatura (en cualquier canal): Carla se la pone ahora."""
        from agentes import youtube

        with self.lock:
            pendientes = [p for p in self.proyectos.values()
                          if p["estado"] == "publicado" and (p.get("publicado") or {}).get("youtube")
                          and not (p.get("publicado") or {}).get("miniatura_puesta") and (not solo or p["id"] == solo)]
        if not pendientes:
            self._responder(canal_chat, "🖼️ No encontré videos subidos sin miniatura.")
            return {"puestas": 0}
        self.decir("community", f"Pongo {len(pendientes)} miniatura(s) que faltan 🖼️")
        bien, mal = [], {}
        for p in pendientes:
            carpeta = config.SALIDA / p["id"]
            f = carpeta / "publicado.json"
            pub = json.loads(f.read_text(encoding="utf-8")) if f.exists() else dict(p["publicado"])
            if not (carpeta / "miniatura.jpg").exists():
                mal[p["titulo"]] = "no tiene miniatura guardada"
                continue
            try:
                youtube.poner_miniatura(pub["youtube"], carpeta / "miniatura.jpg", canal=pub.get("canal") or p.get("canal"))
                pub["miniatura_puesta"], pub["miniatura_error"] = True, None
                bien.append(p["titulo"])
            except Exception as exc:  # noqa: BLE001
                pub["miniatura_error"] = str(exc)[:300]
                mal[p["titulo"]] = str(exc)[:160]
            f.write_text(json.dumps(pub, ensure_ascii=False, indent=2), encoding="utf-8")
            with self.lock:
                self.proyectos[p["id"]]["publicado"] = pub
                self._tocar()
        texto = (f"🖼️ Listo: puse {len(bien)} miniatura(s)." if bien else "🖼️ No pude poner ninguna miniatura.")
        if mal:
            motivos = set(mal.values())
            texto += f" Fallaron {len(mal)}: " + "; ".join(list(motivos)[:2])
            if any("verificar" in m or "verify" in m for m in motivos):
                texto += (" (YouTube solo deja miniaturas propias si ese canal verificó su teléfono en youtube.com/verify; "
                          "en un canal al que ya no entras por la web eso no se puede hacer, solo en los que sí).")
        self._responder(canal_chat, texto)
        return {"puestas": len(bien), "fallaron": len(mal)}

    def _reintentar_miniatura(self, app_id: str) -> None:
        from agentes import youtube

        carpeta = config.SALIDA / app_id
        f = carpeta / "publicado.json"
        pub = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        try:
            youtube.poner_miniatura(pub["youtube"], carpeta / "miniatura.jpg")
            pub["miniatura_puesta"], pub["miniatura_error"] = True, None
            self.avisar_jefe("¡Listo! Ya quedó la miniatura en YouTube 🖼️")
        except Exception as exc:  # noqa: BLE001
            pub["miniatura_error"] = str(exc)[:300]
            self.avisar_jefe(f"La miniatura sigue sin entrar: {str(exc)[:200]}")
        f.write_text(json.dumps(pub, ensure_ascii=False, indent=2), encoding="utf-8")
        with self.lock:
            self.proyectos[app_id]["publicado"] = pub
            self._tocar()

    def _publicar(self, app_id: str, titulo_n: int) -> None:
        import canal

        titulo = self.proyectos[app_id]["titulo"]
        t = self.nueva_tarea("community", "publicar", app_id, titulo)
        self.visitar("productora", "community", f"Carla, el jefe aprobó {titulo}. ¡A publicar!")
        with self.turnos["community"]:
            self.tarea(t, estado="trabajando", inicio=time.time())
            self.poner("community", estado="trabajando", proyecto=app_id)
            self.decir("community", random.choice(FRASES["community"]), al_log=False)
            cid = self.proyectos[app_id].get("canal") or "principal"
            if self.cupo_lleno.get(cid, 0) > time.time():  # ⏳ YouTube ya dijo que hoy no: ni lo intentes
                self.tarea(t, estado="hecha", fin=time.time(), resultado="en fila: YouTube sin cupo")
                self.poner("community", estado="libre", proyecto=None)
                return self._esperar_cupo(app_id, titulo_n, avisar=False)
            try:
                pub = canal.publicar(app_id, titulo_n, self.proyectos[app_id].get("privacidad") or None)
            except Exception as exc:  # noqa: BLE001
                self.tarea(t, estado="fallo", fin=time.time(), error=str(exc)[:300])
                self.poner("community", estado="libre", proyecto=None)
                if "uploadLimitExceeded" in str(exc) or "exceeded the number of videos" in str(exc):
                    self.cupo_lleno[cid] = time.time() + 3 * 3600
                    return self._esperar_cupo(app_id, titulo_n)
                return self._fallo_proyecto(app_id, "community", exc)
            self.tarea(t, estado="hecha", fin=time.time())
            self.poner("community", estado="libre", proyecto=None)
            self.visitar("community", "productora", f"Paola, ya está publicado {titulo} ✔")
        with self.lock:
            p = self.proyectos[app_id]
            p["estado"], p["etapa"], p["publicado"] = "publicado", "publicado", pub
            p["publicado_t"] = time.time()
            # ⏳ si había videos en fila por el límite de YouTube en este canal: ya hay cupo, que sigan
            hay_fila = False
            for x in self.proyectos.values():
                if x.get("cupo") and (x.get("canal") or "principal") == cid:
                    x["cupo"]["reintento"], hay_fila = 0, True
            p["blog_pendiente"] = bool((pub or {}).get("blog_error"))
            self._tocar()
        if hay_fila:
            self.cupo_lleno.pop(cid, None)
            threading.Thread(target=self._reintentar_cupo, daemon=True).start()
        anterior = ((pub or {}).get("anterior") or {}).get("youtube")
        if anterior and (pub or {}).get("youtube") and anterior != pub.get("youtube") and p.pop("reemplazar", False):
            try:  # 🔁 el nuevo ya está arriba: ahora sí se borra el anterior (lo pediste)
                if not self.demo:
                    from agentes import youtube
                    youtube.borrar_video(anterior, canal=cid)
                self.decir("community", f"Borré la versión anterior de {titulo} en YouTube 🗑️")
                f = config.SALIDA / app_id / "publicado.json"
                pub.setdefault("borrados", []).append(anterior)
                pub.pop("anterior", None)
                f.write_text(json.dumps(pub, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception as exc:  # noqa: BLE001
                self.decir("community", f"No pude borrar la versión anterior de {titulo}: {str(exc)[:120]}")
        donde = "en YouTube y en el blog" if (pub or {}).get("blog") else "en YouTube"
        pedida, real = (pub or {}).get("privacidad_pedida"), (pub or {}).get("privacidad")
        if (pub or {}).get("programado"):
            privado = (f" Queda programado: YouTube lo hace público solo {pub['programado']}. Si a esa hora sigue privado,"
                       " es la restricción de las apps de Google sin auditoría: cámbialo a público en YouTube Studio.")
        elif real == "private" and pedida in ("public", "unlisted"):
            privado = (" ⚠️ YouTube lo dejó en PRIVADO aunque pedí público: pasa con las apps de Google que no han"
                       " pasado la auditoría de YouTube. Ábrelo en YouTube Studio y cámbialo a público.")
        elif real == "private" or (not real and pedida == "private"):
            privado = " Quedó en privado: ábrelo en YouTube Studio para hacerlo público."
        else:
            privado = " Quedó sin listar (solo con el enlace)." if real == "unlisted" else ""
        if (pub or {}).get("miniatura_error"):
            privado += (" 🖼️ La miniatura no entró: YouTube pide verificar tu teléfono en youtube.com/verify para usar "
                        "miniaturas propias. Ya verificado, dale «Poner miniatura» en Proyectos.")
        self.avisar_jefe(f"¡Publicado! {titulo} ya está {donde} 🎉" + privado
                         + (" El blog no se pudo subir; queda pendiente con el botón «Subir blog»." if p["blog_pendiente"] else "")
                         + (f"\n{pub.get('youtube')}" if (pub or {}).get("youtube") else ""))

    def _subir_blog(self, app_id: str) -> None:
        import canal

        titulo = self.proyectos[app_id]["titulo"]
        t = self.nueva_tarea("community", "publicar_blog", app_id, titulo)
        with self.turnos["community"]:
            self.tarea(t, estado="trabajando", inicio=time.time())
            self.poner("community", estado="trabajando", proyecto=app_id)
            self.decir("community", "Subiendo el blog que quedó pendiente…", al_log=False)
            try:
                pub = canal.publicar_blog(app_id)
            except Exception as exc:  # noqa: BLE001
                self.tarea(t, estado="fallo", fin=time.time(), error=str(exc)[:300])
                self.poner("community", estado="libre", proyecto=None)
                self.decir("community", f"El blog sigue fallando: {str(exc)[:120]}")
                with self.lock:
                    self.proyectos[app_id]["blog_pendiente"] = True
                    self.proyectos[app_id].setdefault("publicado", {})["blog_error"] = str(exc)[:300]
                    self._tocar()
                return
            self.tarea(t, estado="hecha", fin=time.time())
            self.poner("community", estado="libre", proyecto=None)
        with self.lock:
            p = self.proyectos[app_id]
            p["publicado"], p["blog_pendiente"] = pub, False
            self._tocar()
        self.avisar_jefe(f"¡Listo! El blog de {titulo} ya está arriba y enlazado con el video 📝")

    # ---------- estilo ----------
    def estudiar(self, que: str, urls: list[str] | None = None, canal: str = "principal") -> None:
        agente, etapa = {"miniaturas": ("disenadora", "estilo_miniaturas"), "video": ("editor", "estilo_video"),
                         "manual": ("productora", "estilo_manual")}.get(que, ("redactora", "estilo_blog"))
        threading.Thread(target=self._estudiar, args=(agente, etapa, urls or [], canal), daemon=True).start()

    def _estudiar(self, agente: str, etapa: str, urls: list[str], canal: str = "principal") -> None:
        t = self.nueva_tarea(agente, etapa, titulo="Tu estilo")
        with self.turnos[agente]:
            self.tarea(t, estado="trabajando", inicio=time.time())
            self.poner(agente, estado="trabajando")
            self.decir(agente, {"disenadora": "¡Déjame ver tus miniaturas!", "editor": "A ver cómo está editado ese video…",
                                "productora": "Voy a escribir el manual del canal con lo que te gusta 📘"}
                       .get(agente, "Voy a leer tus entradas…"))
            ia.contexto.proyecto, ia.contexto.etapa, ia.contexto.tarea = None, etapa, t
            ia.contexto.canal = canal
            try:
                if agente == "disenadora":
                    r = estilo.estudiar_miniaturas()
                    resumen = r["descripcion"]
                elif agente == "editor":
                    if urls:
                        self.decir(agente, "Bajando el video del enlace…")
                    r = estilo.estudiar_video(urls[0] if urls else "")
                    resumen = f"{r['descripcion']} (≈{r['cortes_por_minuto']:.0f} cortes por minuto)"
                    try:  # con lo que vio, se actualiza el manual del canal (lo leen todos)
                        self.decir(agente, "Ahora lo paso al manual del canal 📘")
                        m = manual_canal.escribir(self.preferencias)
                        resumen += " · Manual actualizado: " + "; ".join(m["cambios"][:3])
                    except Exception as exc:  # noqa: BLE001 — el estudio ya sirvió aunque el manual no se actualice
                        print(f"aviso: manual: {exc}")
                elif agente == "productora":
                    r = manual_canal.escribir(self.preferencias, urls[0] if urls else "")
                    resumen = "Manual del canal listo. " + "; ".join(r["cambios"][:4])
                else:
                    r = estilo.estudiar_blog(urls)
                    resumen = f"Leí {r['leidas']} entradas. {r['resumen']}"
            except Exception as exc:  # noqa: BLE001
                self.tarea(t, estado="fallo", fin=time.time(), error=str(exc)[:300])
                self.poner(agente, estado="libre")
                self.decir(agente, f"No pude: {str(exc)[:120]}")
                return
            self.tarea(t, estado="hecha", fin=time.time(), resultado=resumen[:200])
            self.poner(agente, estado="libre")
            self.decir(agente, "¡Ya entendí tu estilo! " + resumen[:140])
        self.avisar_chat(agente, "Aprendí tu estilo: " + resumen[:300], importante=True)

    def estilo_resumen(self) -> dict:
        r = estilo.resumen()
        r["youtube"] = {"conectado": (config.BASE / "youtube_token.json").exists(),
                        "secreto": (config.BASE / config.env("YT_CLIENT_SECRETS", "client_secret.json")).exists(),
                        "privacidad": config.env("YT_PRIVACIDAD", "private")}
        r["seo_google"] = bool(config.env("SERPER_API_KEY"))
        return r

    def elegir_miniatura(self, app_id: str, n: int) -> dict:
        import shutil

        carpeta = config.SALIDA / app_id
        f = carpeta / "miniaturas.json"
        if not f.exists():
            return {"error": "Este video no tiene opciones de miniatura."}
        datos = json.loads(f.read_text(encoding="utf-8"))
        if not 0 <= n < len(datos["opciones"]):
            return {"error": "Esa opción no existe."}
        shutil.copyfile(carpeta / datos["opciones"][n]["archivo"], carpeta / "miniatura.jpg")
        datos["elegida"], datos["razon"] = n, "La elegiste tú."
        f.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        return {"ok": True}

    def detalle(self, app_id: str) -> dict:
        carpeta = config.SALIDA / app_id

        def leer(n):
            f = carpeta / n
            return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

        exp, guion, blog = leer("expediente.json") or {}, leer("guion.json") or {}, leer("blog.json") or {}
        base = f"/salida/{app_id}/"
        return {
            "proyecto": self.proyectos.get(app_id),
            "video": base + "video.mp4" if (carpeta / "video.mp4").exists() else None,
            "miniatura": base + "miniatura.jpg" if (carpeta / "miniatura.jpg").exists() else None,
            "blog_preview": base + "blog_preview.html" if (carpeta / "blog_preview.html").exists() else None,
            "veredicto": exp.get("veredicto"), "resumen": exp.get("resumen"), "senales": exp.get("senales", []),
            "pendiente": exp.get("pendiente_de_probar", []), "fuentes": exp.get("fuentes_web", []),
            "titulos": guion.get("titulos", []), "escenas": [e["narracion"] for e in guion.get("escenas", [])],
            "blog_titulo": blog.get("titulo"),
            "palabra_clave": blog.get("palabra_clave"), "palabras_secundarias": blog.get("palabras_secundarias", []),
            "meta_descripcion": blog.get("meta_descripcion"),
            "miniaturas": [{"url": base + o["archivo"], "texto": o["texto"]} for o in (leer("miniaturas.json") or {}).get("opciones", [])],
            "miniatura_elegida": (leer("miniaturas.json") or {}).get("elegida", 0),
            "miniatura_razon": (leer("miniaturas.json") or {}).get("razon", ""),
            "paquetes": [{**{k: x.get(k) for k in ("titulo", "texto_miniatura", "escena_miniatura", "angulo", "por_que",
                                                   "puntaje")},
                          "url": base + x["archivo"] if x.get("archivo") and (carpeta / x["archivo"]).exists() else None}
                         for x in guion.get("paquetes") or []],
        }


def configurar_telegram() -> None:
    """Asistente: valida el token de @BotFather, espera tu primer mensaje y guarda tu chat."""
    import getpass
    import os
    import re as _re

    env = config.BASE / ".env"
    texto = env.read_text(encoding="utf-8") if env.exists() else ""

    def pon(clave, valor):
        nonlocal texto
        if _re.search(rf"^{clave}=", texto, flags=_re.M):
            texto = _re.sub(rf"^{clave}=.*$", lambda _: f"{clave}={valor}", texto, flags=_re.M)
        else:
            texto = texto.rstrip("\n") + f"\n{clave}={valor}\n"

    print("Configurar Telegram.\n1) En Telegram busca @BotFather, escríbele /newbot y sigue los pasos.")
    token = getpass.getpass("2) Pega aquí el token que te dio (no se ve al pegarlo): ").strip()
    try:
        bot = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=20).json()
    except requests.RequestException as exc:
        raise SystemExit(f"No pude hablar con Telegram: {exc}")
    if not bot.get("ok"):
        raise SystemExit("Ese token no sirve. Cópialo completo de @BotFather e inténtalo otra vez.")
    usuario = bot["result"]["username"]
    print(f"\n✔ Tu bot es @{usuario}")
    print(f"3) En tu celular abre  https://t.me/{usuario}  y dale INICIAR (o mándale 'hola').")
    print("   Esperando tu mensaje (hasta 3 minutos)…")
    chat = None
    for _ in range(6):
        r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", params={"timeout": 30}, timeout=45).json()
        if not r.get("ok"):
            if r.get("error_code") == 409:
                raise SystemExit("La oficina está usando este bot. Detenla: sudo systemctl stop oficina, y repite.")
            continue
        mensajes = [u["message"] for u in r.get("result", []) if "message" in u]
        if mensajes:
            chat = mensajes[-1]["chat"]
            break
    if not chat:
        raise SystemExit("No me llegó tu mensaje. Vuelve a correr esto y mándale 'hola' a tu bot.")
    pon("TELEGRAM_TOKEN", token)
    pon("TELEGRAM_CHAT_ID", str(chat["id"]))
    env.write_text(texto, encoding="utf-8")
    os.chmod(env, 0o600)
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=20, json={
        "chat_id": chat["id"], "reply_markup": tg.TECLADO,
        "text": "¡Hola jefe! 👋 Soy Paola. Desde aquí el equipo te va a avisar y tú nos puedes contestar. "
                "Reinicia la oficina y escríbeme 'ayuda'."})
    print(f"\n✔ Listo, {chat.get('first_name', 'jefe')}. Te mandé un mensaje de bienvenida.")
    print("4) Reinicia la oficina:  sudo systemctl restart oficina")


def configurar_whatsapp() -> None:
    """Asistente: pide los datos de Meta, los guarda en .env y dice qué pegar en Meta."""
    import getpass
    import os
    import re
    import secrets

    env = config.BASE / ".env"
    texto = env.read_text(encoding="utf-8") if env.exists() else ""

    def actual(clave):
        valores = [v.strip() for v in re.findall(rf"^{clave}=(.*)$", texto, flags=re.M) if v.strip()]
        return valores[-1] if valores else ""

    def pon(clave, valor):
        nonlocal texto
        if re.search(rf"^{clave}=", texto, flags=re.M):
            texto = re.sub(rf"^{clave}=.*$", lambda _: f"{clave}={valor}", texto, flags=re.M)
        else:
            texto = texto.rstrip("\n") + f"\n{clave}={valor}\n"

    print("Configurar WhatsApp. Deja vacío y da Enter para conservar lo que ya está.\n")
    preguntas = [
        ("WHATSAPP_PHONE_ID", "Identificador del número de teléfono (Phone number ID)", False),
        ("WHATSAPP_TOKEN", "Token de acceso (no se ve al pegarlo)", True),
        ("WHATSAPP_APP_SECRET", "Clave secreta de la app (App Secret, no se ve al pegarla)", True),
        ("WHATSAPP_JEFE", "Tu número de WhatsApp con lada, solo dígitos (ej. 5216641234567)", False),
    ]
    for clave, pregunta, oculta in preguntas:
        tiene = " [ya hay uno]" if actual(clave) else ""
        valor = (getpass.getpass if oculta else input)(f"{pregunta}{tiene}: ").strip()
        if valor:
            pon(clave, re.sub(r"\D", "", valor) if clave == "WHATSAPP_JEFE" else valor)
    if not actual("WHATSAPP_VERIFY_TOKEN"):
        pon("WHATSAPP_VERIFY_TOKEN", secrets.token_urlsafe(18))
    for clave, defecto in [("WHATSAPP_PLANTILLA", "novedad_oficina"), ("WHATSAPP_IDIOMA", "es_MX"), ("WHATSAPP_NIVEL", "importante")]:
        if not actual(clave):
            pon(clave, defecto)
    env.write_text(texto, encoding="utf-8")
    os.chmod(env, 0o600)
    url = actual("OFICINA_URL") or "https://TU-DIRECCION"
    print("\n✔ Guardado en .env\n")
    print("Ahora en Meta → WhatsApp → Configuración → Webhook, pega esto:")
    print(f"  URL de devolución de llamada:  {url}/whatsapp/webhook")
    print(f"  Token de verificación:          {actual('WHATSAPP_VERIFY_TOKEN')}")
    print("  y suscríbete al campo: messages\n")
    print("Después reinicia la oficina:  sudo systemctl restart oficina")


def configurar_tampico() -> None:
    """🌮 Asistente de Tampiqueando: con el token corto del Explorador de Meta saca solo el token de página que no
    caduca, el id de la página y el de Instagram, y lo guarda en .env. Nada de esto sale en pantalla."""
    import getpass
    import os
    import re

    env = config.BASE / ".env"
    texto = env.read_text(encoding="utf-8") if env.exists() else ""

    def actual(clave):
        valores = [v.strip() for v in re.findall(rf"^{clave}=(.*)$", texto, flags=re.M) if v.strip()]
        return valores[-1] if valores else ""

    def pon(clave, valor):
        nonlocal texto
        if re.search(rf"^{clave}=", texto, flags=re.M):
            texto = re.sub(rf"^{clave}=.*$", lambda _: f"{clave}={valor}", texto, flags=re.M)
        else:
            texto = texto.rstrip("\n") + f"\n{clave}={valor}\n"

    def graph(ruta, **params):
        r = requests.get(f"https://graph.facebook.com/v21.0/{ruta}", params=params, timeout=60)
        datos = r.json() if r.content else {}
        if r.status_code >= 400:
            raise SystemExit("✖ Meta dijo: " + (datos.get("error", {}).get("message") or r.text[:200]))
        return datos

    print("🌮 Conectar Tampiqueando. Deja vacío y da Enter para saltarte un paso.\n")
    print("— Facebook e Instagram —")
    app_id = input("App ID (número de tu app en developers.facebook.com): ").strip()
    if app_id:
        secreto = getpass.getpass("App Secret (Configuración → Básica; no se ve al pegarlo): ").strip()
        corto = getpass.getpass("Token del Explorador de la API Graph (no se ve al pegarlo): ").strip()
        if not (secreto and corto):
            raise SystemExit("✖ Faltó el App Secret o el token.")
        largo = graph("oauth/access_token", grant_type="fb_exchange_token", client_id=app_id,
                      client_secret=secreto, fb_exchange_token=corto)["access_token"]
        paginas = graph("me/accounts", access_token=largo, fields="id,name,access_token").get("data", [])
        if not paginas:
            raise SystemExit("✖ Ese token no ve ninguna página. En el Explorador, al generar el token, marca tu página "
                             "de Tampiqueando y los permisos pages_show_list y pages_manage_posts.")
        for i, pg in enumerate(paginas, 1):
            print(f"  {i}. {pg['name']}")
        n = input("¿Cuál es la de Tampiqueando? (número) [1]: ").strip() or "1"
        pagina = paginas[max(0, min(len(paginas), int(n) if n.isdigit() else 1) - 1)]
        pon("TAMPICO_FB_PAGINA", pagina["id"])
        pon("TAMPICO_FB_TOKEN", pagina["access_token"])  # sale del token largo: no caduca
        print(f"✔ Página: {pagina['name']}")
        ig = graph(pagina["id"], fields="instagram_business_account{username}",
                   access_token=pagina["access_token"]).get("instagram_business_account")
        if ig:
            pon("TAMPICO_IG_ID", ig["id"])
            print(f"✔ Instagram: @{ig.get('username', '')}")
        else:
            print("⚠️  Esa página no tiene Instagram de empresa vinculado. En Instagram: Configuración → Tipo de cuenta → "
                  "cambia a Empresa/Creador y vincúlala a la página. Luego corre este asistente otra vez.")
        if not actual("OFICINA_URL"):
            print("⚠️  Falta OFICINA_URL en .env (la dirección pública de tu oficina): Instagram la necesita para bajar el video.")
    print("\n— WhatsApp —")
    plantilla = input(f"Nombre de la plantilla aprobada [{actual('TAMPICO_WA_PLANTILLA') or 'tampiqueando_colaboracion'}]: ").strip()
    if plantilla or not actual("TAMPICO_WA_PLANTILLA"):
        pon("TAMPICO_WA_PLANTILLA", plantilla or "tampiqueando_colaboracion")
    if not (actual("WHATSAPP_PHONE_ID") and actual("WHATSAPP_TOKEN")):
        print("⚠️  El WhatsApp de la oficina no está configurado: corre también --configurar-whatsapp.")
    env.write_text(texto, encoding="utf-8")
    os.chmod(env, 0o600)
    print("\n✔ Guardado. Reinicia la oficina:  sudo systemctl restart oficina")
    print("  y en la pestaña 🌮 Tampico deben salir las palomitas ✅.")


def probar_wordpress() -> None:
    """Revisa la conexión con tu WordPress y explica qué falla, sin mostrar tu contraseña."""
    url = config.env("WP_URL").rstrip("/")
    usuario, clave = config.env("WP_USUARIO"), config.env("WP_APP_PASSWORD").replace(" ", "")
    faltan = [n for n, v in [("WP_URL", url), ("WP_USUARIO", usuario), ("WP_APP_PASSWORD", clave)] if not v]
    if faltan:
        raise SystemExit("Faltan en .env: " + ", ".join(faltan))
    print(f"Blog: {url}  ·  usuario: {usuario}  ·  contraseña de aplicación: {len(clave)} caracteres")
    if len(clave) != 24:
        print("⚠️  Una contraseña de aplicación tiene 24 caracteres (sin contar espacios). Revisa que la pegaste completa.")
    try:
        api = requests.get(f"{url}/wp-json/", timeout=30)
    except requests.RequestException as exc:
        raise SystemExit(f"✖ No pude abrir tu blog: {exc}")
    if api.status_code != 200 or "namespaces" not in api.text:
        raise SystemExit(f"✖ La API de WordPress no responde ({api.status_code}). Algún plugin la desactivó o la dirección está mal.")
    if "application-passwords" not in api.text and "authentication" not in api.text:
        print("⚠️  Tu WordPress no anuncia contraseñas de aplicación: puede que un plugin de seguridad las haya desactivado.")
    from agentes import blog
    cabeceras = blog.cabecera_respaldo(usuario, clave)
    # ¿Está el plugin «AutoCanal – Conexión»? Su prueba dice qué le llega (solo sí/no)
    try:
        ping = requests.get(f"{url}/wp-json/autocanal/v1/ping", auth=(usuario, clave), headers=cabeceras, timeout=30)
        info = ping.json() if ping.status_code == 200 else None
    except (requests.RequestException, ValueError):
        info = None
    if info is None:
        print("•  Plugin «AutoCanal – Conexión»: NO está activo (o no se instaló).")
    else:
        print(f"✔ Plugin «AutoCanal – Conexión» activo (v{info.get('plugin')}).")
        print(f"   · cabecera normal de acceso: {'llega' if info.get('llega_authorization') else 'tu hosting la BORRA'}")
        print(f"   · cabecera de respaldo:      {'llega' if info.get('llega_autocanal') else 'tu hosting también la BORRA'}")
        if not info.get("contrasenas_aplicacion"):
            print("✖ WordPress tiene APAGADAS las contraseñas de aplicación. Las apaga algún plugin de seguridad")
            print("  (Wordfence, iThemes/Solid Security, All In One WP Security…) o falta HTTPS. Búscalo en sus ajustes:")
            print("  «Application Passwords» / «Contraseñas de aplicación» → permitir.")
        elif not info.get("llega_autocanal") and not info.get("llega_authorization"):
            print("✖ Tu hosting borra las dos cabeceras. Avísame y lo resolvemos de otra forma.")
    if info is not None:
        print(f"   · usuario listo para WordPress: {'sí' if info.get('usuario_listo') else 'no'}")
        if "reconocido" in info:
            motivo = info.get("error_contrasena") or (info.get("plugin_entro") if info.get("plugin_entro") not in ("", "entro") else "")
            print(f"   · WordPress te reconoce: {'SÍ' if info.get('reconocido') else 'NO'}" + (f" (motivo: {motivo})" if motivo else "")
                  + (" — lo arregló el plugin" if info.get("plugin_entro") == "entro" else ""))
            if info.get("en_uso") is False:
                print("✖ WordPress dice que en tu blog no hay contraseñas de aplicación creadas. Crea una en Usuarios →")
                print("  Perfil → Contraseñas de aplicación y ponla en WP_APP_PASSWORD del .env del servidor.")
        elif info.get("plugin", "") < "1.3":
            print("•  Tu plugin es versión vieja: reinstálalo desde Proyectos → 🔌 Plugin para el blog (va en 1.3).")

    def detalle(resp) -> str:
        tipo = resp.headers.get("content-type", "")
        if tipo.startswith("application/json"):
            try:
                d = resp.json()
                return f"{resp.status_code} · {d.get('code', '')} · {str(d.get('message', ''))[:160]}"
            except ValueError:
                pass
        texto = " ".join(resp.text.split())[:160]
        servidor = resp.headers.get("server", "?")
        return f"{resp.status_code} · respuesta que NO es de WordPress ({tipo or 'sin tipo'}, servidor {servidor}): {texto}"

    # Lo que de verdad se necesita para publicar: leer borradores (no crea ni cambia nada)
    borr = requests.get(f"{url}/wp-json/wp/v2/posts", params={"status": "draft", "per_page": 1, "context": "edit"},
                        auth=(usuario, clave), timeout=30, headers=cabeceras)
    if borr.status_code == 200:
        print("✔ Prueba de publicar (leer tus borradores): FUNCIONA. Tu blog sí acepta a la oficina.")
    else:
        print(f"✖ Prueba de publicar (leer tus borradores): {detalle(borr)}")
        if "rest_invalid_param" in borr.text:
            print("  → Eso quiere decir que WordPress te trató como VISITANTE: recibió tus datos pero no los revisó.")
            print("    Pasa cuando otro plugin pregunta por el usuario antes de tiempo. El plugin 1.3 lo arregla:")
            print("    reinstálalo desde Proyectos → 🔌 Plugin para el blog.")
        if not borr.headers.get("content-type", "").startswith("application/json"):
            print("  → Eso lo responde el FIREWALL de tu hosting (no WordPress): bloquea a tu servidor. En el panel de")
            print("    tu hosting busca «Firewall», «ModSecurity», «Imunify360» o «Protección contra bots» y agrega a la")
            print("    lista blanca la IP de tu servidor: 51.195.201.84. Si no lo encuentras, pídeselo a su soporte.")
        elif (info or {}).get("error_contrasena") in ("incorrect_password", "invalid_username", "invalid_email") \
                or "incorrect_password" in borr.text:
            print("  → La contraseña de aplicación ya no sirve. En WordPress: Usuarios → Perfil → Contraseñas de")
            print("    aplicación → crea una nueva («Oficina»), y ponla en el servidor con:")
            print("      sudo nano /opt/canal/autocanal/.env      (línea WP_APP_PASSWORD=)")
            print("    luego: sudo systemctl restart oficina")
    r = requests.get(f"{url}/wp-json/wp/v2/users/me", params={"context": "edit"}, auth=(usuario, clave), timeout=30,
                     headers=cabeceras)
    if r.status_code != 200:
        print(f"   · ¿quién soy? (users/me): {detalle(r)}")
        if borr.status_code == 200:
            print("  Tu plugin de seguridad bloquea solo la consulta de usuarios; publicar sí funciona. Dale «Subir blog».")
            return
    datos = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code == 200:
        roles = datos.get("roles", [])
        puede = any(x in roles for x in ("administrator", "editor", "author"))
        print(f"✔ WordPress te reconoce como «{datos.get('name')}» con rol: {', '.join(roles) or '?'}")
        if puede:
            print("✔ Ese usuario puede crear entradas. Si aún falla, mándame el error exacto.")
        else:
            print("✖ Ese rol no puede crear entradas. En WordPress → Usuarios, ponle rol Administrador o Editor.")
        return
    codigo = datos.get("code", "")
    if codigo == "incorrect_password":
        print("✖ La contraseña de aplicación no es correcta. Crea una nueva en Usuarios → Perfil → Contraseñas de aplicación.")
    elif codigo == "invalid_username":
        print("✖ Ese usuario no existe. Usa tu nombre de usuario de WordPress (el de entrar a wp-admin) o tu correo.")
    elif codigo in ("rest_not_logged_in", "rest_cannot_create", "") and info is not None:
        print("✖ Con el plugin activo WordPress sigue sin reconocerte. Revisa lo marcado arriba con ✖ y mándame")
        print("  todo este mensaje.")
    elif codigo in ("rest_not_logged_in", "rest_cannot_create", ""):
        print("✖ WordPress no está recibiendo tu usuario y contraseña: tu hosting borra la cabecera de acceso.")
        print("  Arreglo SIN tocar .htaccess: en tu oficina, pestaña Proyectos → «Plugin para el blog», baja")
        print("  autocanal-conexion.zip y en WordPress ve a Plugins → Añadir nuevo → Subir plugin → Activar.")
        print("  (Si prefieres .htaccess: agrega arriba de '# BEGIN WordPress' la línea")
        print("      SetEnvIf Authorization \"(.*)\" HTTP_AUTHORIZATION=$1 )")
        print("  Si usas un plugin de seguridad (Wordfence, iThemes, All In One WP Security…), revisa que no")
        print("  bloquee las contraseñas de aplicación ni la API REST.")
    else:
        print(f"✖ WordPress respondió {r.status_code}: {codigo} — {datos.get('message', '')[:200]}")


def probar_whatsapp() -> None:
    faltan = [n for n, v in [("WHATSAPP_TOKEN", wa.TOKEN), ("WHATSAPP_PHONE_ID", wa.PHONE_ID), ("WHATSAPP_JEFE", wa.JEFE)] if not v]
    if faltan:
        raise SystemExit("Faltan en .env: " + ", ".join(faltan))
    try:
        r = wa.enviar_plantilla(wa.JEFE, "Prueba: tu oficina ya te puede escribir por WhatsApp ✅")
        print(f"✔ Enviado con la plantilla '{wa.PLANTILLA}'. Revisa tu WhatsApp. ({r.get('messages', [{}])[0].get('id', '')})")
    except wa.ErrorWhatsApp as exc:
        print(f"✖ No se pudo: {exc}")
        if "132001" in str(exc) or "template" in str(exc).lower():
            print("  Revisa que la plantilla exista, esté APROBADA y se llame igual que WHATSAPP_PLANTILLA (idioma WHATSAPP_IDIOMA).")
        if "131030" in str(exc):
            print("  Con el número de prueba de Meta, tu número debe estar en la lista de destinatarios permitidos.")
        if "190" in str(exc) or "OAuth" in str(exc):
            print("  El token no sirve o caducó: usa un token permanente de usuario del sistema.")


def crear_servidor(oficina: Oficina, puerto: int, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _autorizado(self) -> bool:
            """Usuario y contraseña (HTTP Basic). Sin OFICINA_PASSWORD no se pide (solo uso local)."""
            if not PASSWORD:
                return True
            cabecera = self.headers.get("Authorization", "")
            if cabecera.startswith("Basic "):
                try:
                    usuario, _, clave = base64.b64decode(cabecera[6:]).decode().partition(":")
                except (ValueError, UnicodeDecodeError):
                    usuario, clave = "", ""
                if hmac.compare_digest(usuario.encode(), USUARIO.encode()) and \
                        hmac.compare_digest(clave.encode(), PASSWORD.encode()):
                    return True
            time.sleep(1)  # frena intentos de adivinar la contraseña
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Oficina AutoCanal", charset="UTF-8"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return False

        def _mismo_origen(self) -> bool:
            """Evita que otra página use tu sesión para aprobar o publicar (CSRF)."""
            if "application/json" not in self.headers.get("Content-Type", ""):
                return False
            origen = self.headers.get("Origin")
            return not origen or urlparse(origen).netloc == self.headers.get("Host")

        def _json(self, datos, codigo=200):
            cuerpo = json.dumps(datos, ensure_ascii=False).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def _archivo(self, ruta: Path, raiz: Path):
            ruta = ruta.resolve()
            if not ruta.is_relative_to(raiz.resolve()) or not ruta.is_file():
                return self._json({"error": "no encontrado"}, 404)
            tam = ruta.stat().st_size
            ini, fin = 0, tam - 1
            rango = self.headers.get("Range")
            if rango and rango.startswith("bytes="):  # para poder adelantar el video
                a, _, b = rango[6:].partition("-")
                ini = int(a) if a else max(0, tam - int(b))
                fin = int(b) if a and b else tam - 1
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {ini}-{fin}/{tam}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(ruta.name)[0] or "application/octet-stream")
                             + ("; charset=utf-8" if ruta.suffix in (".html", ".js", ".css") else ""))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(fin - ini + 1))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            with open(ruta, "rb") as f:
                f.seek(ini)
                restante = fin - ini + 1
                try:
                    while restante > 0:
                        trozo = f.read(min(65536, restante))
                        if not trozo:
                            break
                        self.wfile.write(trozo)
                        restante -= len(trozo)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def _subir(self):
            """Sube un archivo de estilo. Va en binario (application/octet-stream): ese tipo no lo
            puede mandar otra página sin permiso del navegador, así que también protege contra CSRF."""
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            q = parse_qs(urlparse(self.path).query)
            tipo, nombre = q.get("tipo", [""])[0], q.get("nombre", [""])[0]
            largo = int(self.headers.get("Content-Length") or 0)
            if tipo not in estilo.TIPOS:
                return self._json({"error": "tipo de archivo no válido"}, 400)
            if largo <= 0 or largo > estilo.TIPOS[tipo][2] * 1024 * 1024:
                return self._json({"error": f"El archivo debe pesar menos de {estilo.TIPOS[tipo][2]} MB."}, 400)
            try:
                p = estilo.guardar_archivo(tipo, nombre, self.rfile.read(largo))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"ok": True, "archivo": p.name})

        def _importar_expediente(self):
            """🕵️ El paquete de producción de un expediente (HTML de claude.ai o ZIP con los .md)."""
            from agentes import paquete_expediente
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            nombre = parse_qs(urlparse(self.path).query).get("nombre", ["paquete.html"])[0][:200]
            if not nombre.lower().endswith((".html", ".htm", ".zip", ".md")):
                return self._json({"error": "Sube el paquete en .html o .zip"}, 400)
            largo = int(self.headers.get("Content-Length") or 0)
            if largo <= 0 or largo > paquete_expediente.MAX_ZIP:
                return self._json({"error": "El paquete debe pesar menos de 25 MB."}, 400)
            try:
                return self._json(expedientes.importar(nombre, self.rfile.read(largo)))
            except paquete_expediente.ErrorPaquete as exc:
                return self._json({"error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                return self._json({"error": f"No pude leer el paquete: {str(exc)[:200]}"}, 500)

        def _subir_mi_voz(self):
            """🎙️ Tu grabación leyendo los párrafos (para clonar tu voz en ¿Quién MATÓ a…?)."""
            from agentes import quienmato
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            ext = Path(parse_qs(urlparse(self.path).query).get("nombre", ["voz.webm"])[0]).suffix.lower()
            if ext not in quienmato.EXT_GRABACION:
                return self._json({"error": "Sube un audio (.webm, .ogg, .m4a, .wav o .mp3)."}, 400)
            largo = int(self.headers.get("Content-Length") or 0)
            if largo <= 0 or largo > 60 * 1024 * 1024:
                return self._json({"error": "La grabación debe pesar menos de 60 MB."}, 400)
            quienmato.MI_VOZ.mkdir(parents=True, exist_ok=True)
            destino = quienmato.MI_VOZ / f"subida_{uuid.uuid4().hex[:8]}{ext}"
            restante = largo
            with open(destino, "wb") as f:
                while restante > 0:
                    trozo = self.rfile.read(min(1024 * 1024, restante))
                    if not trozo:
                        break
                    f.write(trozo)
                    restante -= len(trozo)
            if restante:
                destino.unlink(missing_ok=True)
                return self._json({"error": "La subida se cortó; inténtalo otra vez."}, 400)
            r = quienmato.guardar_grabacion(destino)
            return self._json(r, 400 if r.get("error") else 200)

        def _subir_miniatura_qm(self):
            """🎨 Tu miniatura hecha en Gemini para un caso de ¿Quién MATÓ a…?"""
            from agentes import quienmato
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            q = parse_qs(urlparse(self.path).query)
            cid = q.get("caso", [""])[0]
            if not re.fullmatch(r"[\w-]{1,80}", cid) or cid not in quienmato.estado()["casos"]:
                return self._json({"error": "No existe ese caso."}, 400)
            ext = Path(q.get("nombre", ["mini.jpg"])[0]).suffix.lower()
            if ext not in quienmato.EXT_MINIATURA:
                return self._json({"error": "Sube una imagen (.jpg, .png o .webp)."}, 400)
            largo = int(self.headers.get("Content-Length") or 0)
            if largo <= 0 or largo > 30 * 1024 * 1024:
                return self._json({"error": "La imagen debe pesar menos de 30 MB."}, 400)
            destino = quienmato.carpeta(cid) / f"subida_mini_{uuid.uuid4().hex[:8]}{ext}"
            datos = self.rfile.read(largo)
            if len(datos) != largo:
                return self._json({"error": "La subida se cortó; inténtalo otra vez."}, 400)
            destino.write_bytes(datos)
            r = quienmato.guardar_miniatura(cid, destino)
            return self._json(r, 400 if r.get("error") else 200)

        def _subir_narracion(self):
            """🎙️ Tu audio leyendo el guion de un caso de ¿Quién MATÓ a…? (se limpia y se corta por escenas)."""
            from agentes import quienmato
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            q = parse_qs(urlparse(self.path).query)
            cid = q.get("caso", [""])[0]
            if not re.fullmatch(r"[\w-]{1,80}", cid) or cid not in quienmato.estado()["casos"]:
                return self._json({"error": "No existe ese caso."}, 400)
            ext = Path(q.get("nombre", ["voz.m4a"])[0]).suffix.lower()
            if ext not in quienmato.EXT_NARRACION:
                return self._json({"error": "Sube un audio (.m4a, .mp3, .wav, .ogg…)."}, 400)
            largo = int(self.headers.get("Content-Length") or 0)
            if largo <= 0 or largo > 400 * 1024 * 1024:
                return self._json({"error": "El audio debe pesar menos de 400 MB."}, 400)
            ndir = quienmato.carpeta(cid) / "narracion"
            ndir.mkdir(parents=True, exist_ok=True)
            destino = ndir / f"subida_{uuid.uuid4().hex[:8]}{ext}"
            restante = largo
            with open(destino, "wb") as f:
                while restante > 0:
                    trozo = self.rfile.read(min(1024 * 1024, restante))
                    if not trozo:
                        break
                    f.write(trozo)
                    restante -= len(trozo)
            if restante:
                destino.unlink(missing_ok=True)
                return self._json({"error": "La subida se cortó; inténtalo otra vez."}, 400)
            r = quienmato.guardar_narracion(cid, destino)
            return self._json(r, 400 if r.get("error") else 200)

        def _subir_tampico(self):
            """🌮 Un video o foto para publicar en Tampiqueando (Facebook, Instagram y TikTok)."""
            from agentes import tampico
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            q = parse_qs(urlparse(self.path).query)
            ext = Path(q.get("nombre", ["x.mp4"])[0]).suffix.lower()
            if ext not in (".mp4", ".mov", ".m4v", ".jpg", ".jpeg", ".png"):
                return self._json({"error": "Sube un video (.mp4/.mov) o una foto (.jpg/.png)."}, 400)
            largo = int(self.headers.get("Content-Length") or 0)
            if largo <= 0 or largo > 1024 ** 3:
                return self._json({"error": "Debe pesar menos de 1 GB."}, 400)
            tampico.MEDIOS.mkdir(parents=True, exist_ok=True)
            destino = tampico.MEDIOS / f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}{ext}"
            restante = largo
            with open(destino.with_suffix(destino.suffix + ".subiendo"), "wb") as f:
                while restante > 0:
                    trozo = self.rfile.read(min(1024 * 1024, restante))
                    if not trozo:
                        break
                    f.write(trozo)
                    restante -= len(trozo)
            if restante:
                destino.with_suffix(destino.suffix + ".subiendo").unlink(missing_ok=True)
                return self._json({"error": "La subida se cortó; inténtalo otra vez."}, 400)
            destino.with_suffix(destino.suffix + ".subiendo").rename(destino)
            redes = [r for r in q.get("redes", ["facebook,instagram,tiktok"])[0].split(",") if r in ("facebook", "instagram", "tiktok")]
            textos = {r: q.get(r, [""])[0][:2200] for r in ("facebook", "instagram", "tiktok")}
            pub = tampico.nueva_publicacion(destino, q.get("titulo", [""])[0], textos, redes)
            if q.get("ya", ["1"])[0] == "1":
                threading.Thread(target=tampico.publicar, args=(pub["id"],), daemon=True).start()
            oficina._tocar()
            return self._json({"ok": True, "id": pub["id"]})

        def _subir_video_chat(self):
            """📎 Un video para que Paola lo analice (va en trozos directo al disco)."""
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            q = parse_qs(urlparse(self.path).query)
            nombre = Path(q.get("nombre", ["video.mp4"])[0]).name
            ext = Path(nombre).suffix.lower()
            pregunta = q.get("pregunta", [""])[0].strip()[:600]
            largo = int(self.headers.get("Content-Length") or 0)
            if ext not in (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"):
                return self._json({"error": "Sube un video (.mp4, .mov, .mkv o .webm)."}, 400)
            if largo <= 0 or largo > 2 * 1024 ** 3:
                return self._json({"error": "El video debe pesar menos de 2 GB."}, 400)
            carpeta = config.ENTRADA / "_analizar"
            carpeta.mkdir(parents=True, exist_ok=True)
            limpio = re.sub(r"[^\w.-]+", "_", Path(nombre).stem)[:60] or "video"
            destino = carpeta / f"{time.strftime('%Y%m%d_%H%M%S')}_{limpio}{ext}"
            temporal = destino.with_name(destino.name + ".subiendo")
            restante = largo
            with open(temporal, "wb") as f:
                while restante > 0:
                    trozo = self.rfile.read(min(1024 * 1024, restante))
                    if not trozo:
                        break
                    f.write(trozo)
                    restante -= len(trozo)
            if restante:
                temporal.unlink(missing_ok=True)
                return self._json({"error": "La subida se cortó; inténtalo otra vez."}, 400)
            temporal.rename(destino)
            threading.Thread(target=oficina.analizar_archivo, args=(destino, pregunta), daemon=True).start()
            return self._json({"ok": True})

        def _subir_grabacion(self):
            """📱 Tu grabación de pantalla probando una app: a un proyecto (?proyecto=id) o para uno nuevo (?app=nombre).
            Va en trozos directo al disco (puede pesar cientos de MB)."""
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            q = parse_qs(urlparse(self.path).query)
            proyecto, app = q.get("proyecto", [""])[0], q.get("app", [""])[0].strip()[:80]
            ext = Path(q.get("nombre", ["grabacion.mp4"])[0]).suffix.lower()
            largo = int(self.headers.get("Content-Length") or 0)
            if ext not in (".mp4", ".mov", ".mkv", ".webm"):
                return self._json({"error": "Sube un video (.mp4, .mov, .mkv o .webm)."}, 400)
            if largo <= 0 or largo > 1536 * 1024 * 1024:
                return self._json({"error": "La grabación debe pesar menos de 1.5 GB."}, 400)
            if proyecto and proyecto not in oficina.proyectos:
                return self._json({"error": "No existe ese proyecto."}, 400)
            if not proyecto and len(app) < 2:
                return self._json({"error": "Escribe el nombre de la app que probaste."}, 400)
            carpeta = config.ENTRADA / (proyecto or "_por_asignar")
            carpeta.mkdir(parents=True, exist_ok=True)
            destino = carpeta / f"grabacion_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
            temporal = destino.with_name(destino.name + ".subiendo")
            restante = largo
            with open(temporal, "wb") as f:
                while restante > 0:
                    trozo = self.rfile.read(min(1024 * 1024, restante))
                    if not trozo:
                        break
                    f.write(trozo)
                    restante -= len(trozo)
            if restante:
                temporal.unlink(missing_ok=True)
                return self._json({"error": "La subida se cortó; inténtalo otra vez."}, 400)
            temporal.rename(destino)
            if proyecto:
                return self._json(oficina.grabacion_nueva(proyecto))
            threading.Thread(target=oficina.probe_app, args=(app, destino), daemon=True).start()
            return self._json({"ok": True, "mensaje": f"Paola está buscando «{app}» para armar el video con tu grabación."})

        def _tienda(self, metodo: str, cuerpo=None, tipo: str = "application/json", largo: int | None = None):
            """Pasa la petición a la oficina de TikTok Shop (misma contraseña que esta). Los videos y los clips
            pasan en trozos, sin cargarlos completos en memoria."""
            ruta = urlparse(self.path)
            if ruta.path.startswith(("/sala/api/", "/sala/descargar/", "/sala/salida/")):
                destino = SALA_URL + self.path[len("/sala"):]
            elif ruta.path.startswith(("/tiktok/api/", "/tiktok/salida/")):
                destino = TIENDA_URL + self.path[len("/tiktok"):]
            else:  # lo interno (/interno/…) nunca se pasa desde internet
                return self._json({"error": "no encontrado"}, 404)
            cabeceras = {"Content-Type": tipo} if cuerpo is not None else {}
            if self.headers.get("X-Compu-Token"):
                cabeceras["X-Compu-Token"] = self.headers["X-Compu-Token"]
            if largo is not None:
                cabeceras["Content-Length"] = str(largo)
            if self.headers.get("Range"):
                cabeceras["Range"] = self.headers["Range"]
            try:
                r = requests.request(metodo, destino, data=cuerpo, headers=cabeceras, stream=True,
                                     timeout=(10, 1800 if largo else 60))
            except requests.RequestException:
                quien = "La sala de edición" if ruta.path.startswith("/sala/") else "La oficina de TikTok Shop"
                return self._json({"error": f"{quien} está apagada.", "apagada": True}, 503)
            self.send_response(r.status_code)
            for clave in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Cache-Control", "Content-Disposition"):
                if r.headers.get(clave):
                    self.send_header(clave, r.headers[clave])
            self.end_headers()
            try:
                for trozo in r.iter_content(65536):
                    self.wfile.write(trozo)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                r.close()

        def _tienda_subir(self):
            """Un clip desde el cel → oficina de TikTok (o un video terminado de tus compus → sala), en trozos.
            Va en binario: otra página no lo puede mandar sin permiso del navegador (protege contra CSRF)."""
            if "application/octet-stream" not in self.headers.get("Content-Type", ""):
                return self._json({"error": "tipo no permitido"}, 403)
            origen = self.headers.get("Origin")
            if origen and urlparse(origen).netloc != self.headers.get("Host"):
                return self._json({"error": "origen no permitido"}, 403)
            largo = int(self.headers.get("Content-Length") or 0)

            class Lector:  # requests lo manda con su tamaño exacto, leyendo de a poco
                def __init__(self, f, n):
                    self.f, self.n = f, n

                def __len__(self):
                    return self.n

                def read(self, cuantos=-1):
                    if self.n <= 0:
                        return b""
                    trozo = self.f.read(self.n if cuantos is None or cuantos < 0 else min(cuantos, self.n))
                    self.n -= len(trozo)
                    return trozo

            return self._tienda("POST", Lector(self.rfile, largo), "application/octet-stream", largo)

        def _plugin_wordpress(self):
            import io
            import zipfile
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                origen = config.BASE / "wordpress" / "autocanal-conexion.php"
                z.writestr("autocanal-conexion/autocanal-conexion.php", origen.read_text(encoding="utf-8"))
            cuerpo = buf.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="autocanal-conexion.zip"')
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def _texto(self, texto: str, codigo: int = 200):
            cuerpo = texto.encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/whatsapp/webhook":  # Meta verifica la dirección al configurarla
                q = parse_qs(url.query)
                if q.get("hub.mode") == ["subscribe"] and wa.VERIFY_TOKEN and \
                        hmac.compare_digest(q.get("hub.verify_token", [""])[0], wa.VERIFY_TOKEN):
                    return self._texto(q.get("hub.challenge", [""])[0])
                return self._texto("token inválido", 403)
            if urlparse(self.path).path.startswith("/sala/api/maquina/"):  # tus compus: la sala revisa su llave
                return self._tienda("GET")
            if url.path.startswith("/publico/tampico/"):  # 🌮 Instagram baja de aquí el video (solo con su clave)
                from agentes import tampico
                partes = unquote(url.path).split("/")
                if len(partes) == 5:
                    clave, nombre = partes[3], Path(partes[4]).name
                    pub = next((x for x in tampico.cargar()["publicaciones"]
                                if hmac.compare_digest(x.get("token", ""), clave) and x["archivo"] == nombre), None)
                    if pub and time.time() - pub["t"] < 3 * 86400:
                        return self._archivo(tampico.MEDIOS / nombre, tampico.MEDIOS)
                return self._texto("no encontrado", 404)
            if not self._autorizado():
                return
            ruta = unquote(urlparse(self.path).path)
            if ruta == "/":
                return self._archivo(WEB / "index.html", WEB)
            if ruta.startswith("/static/"):
                return self._archivo(WEB / ruta[len("/static/"):], WEB)
            if ruta.startswith("/salida/"):
                return self._archivo(config.SALIDA / ruta[len("/salida/"):], config.SALIDA)
            if ruta.startswith("/estilo/"):
                return self._archivo(estilo.DIR / ruta[len("/estilo/"):], estilo.DIR)
            if ruta == "/api/identidad":  # 🪪 portada, foto de perfil y descripción del canal
                from agentes import canales as canales_mod, identidad
                cid = parse_qs(urlparse(self.path).query).get("canal", ["principal"])[0]
                if not canales_mod.existe(cid):
                    return self._json({"error": "Ese canal no existe"}, 404)
                info = canales_mod.get(cid)
                return self._json({**identidad.estado(cid), "nombre": info.get("nombre"),
                                   "conectado": canales_mod.conectado(cid) and not oficina.demo})
            if ruta == "/api/tampico":  # 🌮 Tampiqueando
                from agentes import tampico
                return self._json(tampico.resumen())
            if ruta == "/api/expedientes":  # 🕵️ Expedientes («¿Quién MATÓ a…?»)
                return self._json(expedientes.resumen())
            if ruta == "/api/expedientes/fabrica":  # 🏭 temas, casos en producción y estado de la fábrica
                from agentes import expedientes_fabrica
                return self._json(expedientes_fabrica.resumen())
            if ruta.startswith("/expedientes-render/"):  # 🎬 el video, las miniaturas y los subtítulos que hizo tu compu
                from agentes import expedientes_fabrica
                partes = ruta.split("/")
                try:
                    archivo = expedientes_fabrica.archivo_render(partes[2], partes[3]) if len(partes) == 4 else None
                except ValueError:
                    archivo = None
                if not archivo:
                    return self._json({"error": "no encontrado"}, 404)
                return self._archivo(archivo, archivo.parent)
            if ruta == "/api/expedientes/agenda":  # 📅 canales y días de publicación
                from agentes import expedientes_agenda
                return self._json(expedientes_agenda.agenda())
            if ruta.startswith("/api/expedientes/"):
                try:
                    return self._json(expedientes.detalle(ruta.rsplit("/", 1)[-1]))
                except ValueError as exc:
                    return self._json({"error": str(exc)}, 404)
            if ruta in ("/expedientes", "/expedientes/"):  # 🕵️ la agencia de Expedientes, en su propia página
                return self._archivo(WEB / "expedientes.html", WEB)
            if ruta in ("/tiktok-shop", "/tiktok-shop/", "/sala-oficina", "/sala-oficina/"):
                # 🛒 TikTok Shop y 💻 el cuarto de edición: la misma app del edificio, mostrando solo esa oficina
                cual = "tiktok" if ruta.startswith("/tiktok-shop") else "sala"
                cuerpo = (WEB / "index.html").read_text(encoding="utf-8").replace("<body>", f'<body data-oficina="{cual}">', 1).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(cuerpo)
                return
            if ruta in ("/quienmato", "/quienmato/"):  # 🕵️ la oficina nueva de ¿Quién MATÓ a…?
                return self._archivo(WEB / "quienmato.html", WEB)
            if ruta == "/api/quienmato":
                from agentes import quienmato
                return self._json(quienmato.resumen())
            if ruta.startswith("/quienmato-archivo/"):
                from agentes import quienmato
                partes = ruta.split("/")
                p = quienmato.archivo(partes[2], partes[3]) if len(partes) == 4 else None
                return self._archivo(p, quienmato.CARPETA) if p else self._json({"error": "no encontrado"}, 404)
            if ruta in ("/director", "/director/"):  # 🎯 el director de producción
                return self._archivo(WEB / "director.html", WEB)
            if ruta == "/api/director":
                from agentes import director
                e = director.estado()
                return self._json({"orden": e["orden"], "enfoque": e["enfoque"], "notas": e["notas"],
                                   "autonomo": e["autonomo"],
                                   "ordenes": [o for o in e["ordenes"] if o["t"] > e.get("ordenes_vistas_desde", 0)][-20:],
                                   "guias": e["guias"], "revisiones": e["revisiones"][-12:],
                                   "chat": e["chat"][-40:], "pensando": e.get("pensando", 0), "memoria": e["memoria"][-20:],
                                   "fallas": e["fallas"], "con_quien": e["con_quien"], "taller": e.get("taller"),
                                   "puede_programar": __import__("agentes.director_taller", fromlist=["x"]).listo(),
                                   "uso_ia": {**director._uso(), "tope": director.TOPE_DIA, "tope_rev": director.TOPE_REVISIONES, "puede": director.puede_gastar()},
                                   "informe": (e["informes"] or [None])[-1], "categorias": director.CATEGORIAS,
                                   "pendientes": director.pendientes(oficina), "ahora": time.time()})
            if ruta in ("/tampico", "/tampico/"):  # 🌮 Tampiqueando en su propia página
                return self._archivo(WEB / "tampico.html", WEB)
            if ruta in ("/edicion", "/edicion/"):  # 🎬 la sala de edición central (todas las compus y el servidor)
                return self._archivo(WEB / "edicion.html", WEB)
            if ruta == "/api/edicion":
                return self._json(oficina.edicion_central())
            if ruta.startswith("/expedientes/"):  # el PDF de la narración y las partes del paquete
                partes = ruta.split("/")
                try:
                    archivo = expedientes.archivo(partes[2], partes[3]) if len(partes) == 4 else None
                except ValueError:
                    archivo = None
                if not archivo:
                    return self._json({"error": "no encontrado"}, 404)
                return self._archivo(archivo, expedientes.CARPETA)
            if ruta.startswith("/tampico/medio/"):  # bajar un video/foto (para subirlo tú a TikTok)
                from agentes import tampico
                return self._archivo(tampico.MEDIOS / Path(ruta).name, tampico.MEDIOS)
            if ruta == "/api/manual":
                cid = parse_qs(urlparse(self.path).query).get("canal", ["principal"])[0]
                return self._json({"texto": manual_canal.leer(cid), "propio": manual_canal.archivo(cid).exists()})
            if ruta == "/descargar/manual-skill.md":  # para usarlo como skill en tus chats de Claude
                cid = parse_qs(urlparse(self.path).query).get("canal", ["principal"])[0]
                cuerpo = manual_canal.como_skill(cid).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="SKILL.md"')
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                return self.wfile.write(cuerpo)
            if ruta == "/api/estilo":
                return self._json(oficina.estilo_resumen())
            if ruta == "/api/estado":
                return self._json(oficina.snapshot())
            if ruta.startswith("/api/proyecto/"):
                return self._json({**oficina.detalle(ruta.rsplit("/", 1)[-1]),
                                   "yt_privacidad": config.env("YT_PRIVACIDAD", "private")})
            if ruta == "/descargar/autocanal-conexion.zip":  # plugin para que el blog acepte publicar
                return self._plugin_wordpress()
            if ruta == "/eventos":
                return self._eventos()
            if ruta.startswith(("/tiktok/", "/sala/")):
                return self._tienda("GET")
            self._json({"error": "no encontrado"}, 404)

        def _eventos(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            visto = -1
            try:
                while True:
                    with oficina.cambio:
                        if oficina.version == visto:
                            oficina.cambio.wait(timeout=15)
                    if oficina.version != visto:
                        datos = oficina.snapshot()
                        visto = datos["version"]
                        self.wfile.write(f"data: {json.dumps(datos, ensure_ascii=False)}\n\n".encode())
                        self.wfile.flush()
                        time.sleep(1)  # ⚡ máx. 1 envío por segundo: los cambios seguidos se juntan en uno
                    else:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def do_POST(self):
            if urlparse(self.path).path == "/whatsapp/webhook":
                crudo = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1_000_000))
                if not wa.firma_valida(crudo, self.headers.get("X-Hub-Signature-256", "")):
                    return self._texto("firma inválida", 403)
                self._texto("ok")  # contestar rápido; el trabajo sigue en otro hilo
                try:
                    for m in wa.mensajes_entrantes(json.loads(crudo)):
                        threading.Thread(target=oficina.recibir_whatsapp, args=(m,), daemon=True).start()
                except (json.JSONDecodeError, AttributeError):
                    pass
                return
            if urlparse(self.path).path.startswith("/sala/api/maquina/"):  # tus compus: la sala revisa su llave
                if urlparse(self.path).path.startswith("/sala/api/maquina/subir/"):
                    return self._tienda_subir()
                largo = int(self.headers.get("Content-Length") or 0)
                return self._tienda("POST", self.rfile.read(min(largo, 2_000_000)))
            if urlparse(self.path).path.startswith("/interno/robot/"):  # 📱 la sala pregunta el siguiente toque del robot
                local = self.client_address[0] in ("127.0.0.1", "::1") and not (
                    self.headers.get("X-Forwarded-For") or self.headers.get("X-Real-IP"))
                if not local:
                    return self._json({"error": "solo desde la sala"}, 403)
                try:
                    datos = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 8_000_000)) or b"{}")
                    from agentes import robot_cerebro
                    ia.contexto.proyecto = unquote(urlparse(self.path).path).split("/", 3)[3] or None
                    ia.contexto.etapa, ia.contexto.tarea = "investigar", None
                    return self._json(robot_cerebro.decidir(datos))
                except Exception as exc:  # noqa: BLE001
                    return self._json({"error": f"El cerebro del robot falló: {str(exc)[:200]}"}, 500)
            if not self._autorizado():
                return
            if urlparse(self.path).path == "/api/estilo/subir":
                return self._subir()
            if urlparse(self.path).path == "/api/grabacion":
                return self._subir_grabacion()
            if urlparse(self.path).path == "/api/chat/video":
                return self._subir_video_chat()
            if urlparse(self.path).path == "/api/quienmato/miniatura":
                return self._subir_miniatura_qm()
            if urlparse(self.path).path == "/api/quienmato/narracion":
                return self._subir_narracion()
            if urlparse(self.path).path == "/api/quienmato/voz":
                return self._subir_mi_voz()
            if urlparse(self.path).path == "/api/tampico/subir":
                return self._subir_tampico()
            if urlparse(self.path).path == "/api/expedientes/importar":
                return self._importar_expediente()
            if urlparse(self.path).path in ("/tiktok/api/subir", "/sala/api/subir"):
                return self._tienda_subir()
            if not self._mismo_origen():
                return self._json({"error": "origen no permitido"}, 403)
            largo = int(self.headers.get("Content-Length") or 0)
            if urlparse(self.path).path.startswith(("/tiktok/", "/sala/")):
                return self._tienda("POST", self.rfile.read(min(largo, 100_000)), largo=None)
            try:
                datos = json.loads(self.rfile.read(largo) or b"{}")
            except json.JSONDecodeError:
                return self._json({"error": "JSON inválido"}, 400)
            ruta = unquote(urlparse(self.path).path)  # ids como "web:app" llegan codificados
            if ruta == "/api/ideas/descartar":
                return self._json(oficina.descartar_ideas())
            if ruta == "/api/tareas/limpiar":
                agente = datos.get("agente")
                return self._json(oficina.limpiar_tareas(agente if agente in oficina.agentes else None))
            if ruta == "/api/estilo/estudiar":
                que = datos.get("que")
                if que not in ("miniaturas", "blog", "video", "manual"):
                    return self._json({"error": "¿qué estudio?"}, 400)
                if que == "video" and not estilo.archivo("referencia") and not datos.get("urls"):
                    return self._json({"error": "Primero sube un video de referencia o pega su enlace."}, 400)
                if que == "miniaturas" and not estilo.referencias():
                    return self._json({"error": "Primero sube ejemplos de miniaturas."}, 400)
                urls = [str(u)[:500] for u in datos.get("urls", [])][:6]
                if que == "blog" and not urls:
                    return self._json({"error": "Pega al menos un enlace."}, 400)
                oficina.estudiar(que, urls, str(datos.get("canal") or "principal"))
                return self._json({"ok": True})
            if ruta == "/api/estilo/ajustes":
                return self._json({"ajustes": estilo.ajustar(datos)})
            if ruta == "/api/edicion/ajustes":  # ⚡ usar todas las compus + servidor, cerebro de edición
                return self._json(oficina.edicion_ajustes(datos))
            if ruta == "/api/quienmato":  # 🕵️ prender/pausar, reintentar paso, rehacer video, saltar
                from agentes import quienmato
                r = quienmato.accion(datos)
                return self._json(r, 400 if "error" in r else 200)
            if ruta == "/api/director":  # 🎯 prioridades, enfoque, notas o pedir el informe ya
                from agentes import director
                if datos.get("mensaje"):  # 💬 el chat de su página: piensa en segundo plano, la página pregunta
                    from agentes import director_chat
                    threading.Thread(target=director_chat.contestar, args=(oficina, str(datos["mensaje"])[:2000], "pagina"),
                                     daemon=True).start()
                    return self._json({"ok": True})
                if datos.get("aplicar_arreglo"):  # ✅ OK del jefe a un arreglo delicado
                    from agentes import director_chat, director_taller
                    threading.Thread(target=director_taller.aplicar_pendiente,
                                     args=(oficina, lambda t: director_chat.avisar(oficina, t)), daemon=True).start()
                    return self._json({"ok": True})
                if datos.get("informe"):
                    r = director.informe(oficina, forzar=True)
                    return self._json(r, 400 if r.get("error") and not r.get("resumen") else 200)
                return self._json(director.ajustar(datos))
            if ruta == "/api/edicion/continuar":  # ▶ reintentar lo que falló, desde donde iba
                return self._json(oficina.edicion_continuar())
            if ruta == "/api/edicion/reinicio":  # 🔄 reinicio forzoso de todo lo trabado
                return self._json(oficina.edicion_reinicio())
            if ruta == "/api/manual":  # lo corriges a mano en la pestaña Estilo
                texto = str(datos.get("texto", ""))
                if len(texto.strip()) < 200:
                    return self._json({"error": "El manual quedó muy corto; no lo guardé."}, 400)
                manual_canal.guardar(texto, str(datos.get("canal") or "principal"))
                return self._json({"ok": True})
            if ruta == "/api/estilo/borrar":
                estilo.borrar(str(datos.get("tipo")), str(datos.get("nombre", "")))
                return self._json({"ok": True})
            if ruta.startswith("/api/deseo/"):  # ⭐ lista de deseos: probar ahora / quitar
                accion = str(datos.get("accion"))
                if accion not in ("probar", "quitar"):
                    return self._json({"error": "¿qué hago?"}, 400)
                r = oficina.accion_deseo(ruta.rsplit("/", 1)[-1], accion)
                return self._json(r, 400 if "error" in r else 200)
            if ruta == "/api/regla/quitar":  # 📌 quitar una regla permanente de Paola
                with oficina.lock:
                    n = int(datos.get("n", -1))
                    if 0 <= n < len(oficina.reglas):
                        oficina.reglas.pop(n)
                        oficina._tocar()
                return self._json({"ok": True})
            if ruta == "/api/chat":  # 💻 chat con el equipo desde la oficina
                texto = str(datos.get("texto", "")).strip()[:1500]
                if texto:
                    threading.Thread(target=oficina.chat_oficina, args=(texto,), daemon=True).start()
                return self._json({"ok": True})
            if ruta == "/api/identidad":
                from agentes import canales as canales_mod, identidad
                cid = str(datos.get("canal") or "principal")
                if not canales_mod.existe(cid):
                    return self._json({"error": "Ese canal no existe"}, 404)
                try:
                    ia.contexto.canal = cid
                    if datos.get("accion") == "aplicar":
                        if oficina.demo:
                            return self._json({"error": "En modo demo no se sube nada a YouTube."}, 400)
                        r = identidad.aplicar(cid, datos.get("descripcion"))
                        oficina.decir("community", f"🪪 Le puse portada y descripción nuevas a {canales_mod.get(cid).get('nombre')}")
                    else:
                        r = identidad.generar(cid)
                except Exception as exc:  # noqa: BLE001
                    return self._json({"error": f"No se pudo: {str(exc)[:300]}"}, 500)
                return self._json(r)
            if ruta == "/api/tampico":
                try:
                    return self._json(oficina.tampico_accion(datos))
                except Exception as exc:  # noqa: BLE001
                    return self._json({"error": str(exc)[:300]}, 500)
            if ruta == "/api/expedientes/fabrica":  # 🏭 prender/pausar, temas, producir ya, revisar el video
                from agentes import expedientes_fabrica as fb
                a = str(datos.get("accion") or "")
                try:
                    if a in ("ajustar", "compu"):
                        r = fb.ajustar(datos)
                    elif a == "tema":
                        r = fb.mover_tema(datos)
                    elif a == "proponer":
                        r = fb.proponer_temas(str(datos.get("canal") or "quien_mato"))
                    elif a == "producir":
                        r = fb.producir(str(datos.get("id") or ""))
                    elif a == "continuar":
                        r = fb.continuar()
                    elif a == "reinicio":  # 🔄 reinicio forzoso (también suelta lo trabado en la sala)
                        r = oficina.edicion_reinicio()
                    elif a == "reintentar":
                        r = fb.reintentar(str(datos.get("eid") or ""))
                    elif a == "hacer_video":
                        r = fb.convertir(str(datos.get("eid") or ""))
                    elif a == "chat":
                        r = fb.chat_agencia(str(datos.get("texto") or ""))
                    elif a in ("programar", "privado", "rehacer_video"):
                        r = fb.revisar(str(datos.get("eid") or ""), datos)
                    else:
                        r = {"error": "¿Qué hago?"}
                except ValueError as exc:
                    r = {"error": str(exc)}
                except Exception as exc:  # noqa: BLE001
                    r = {"error": str(exc)[:300]}
                return self._json(r, 400 if "error" in r else 200)
            if ruta == "/api/expedientes/canal":  # 📺 crear/cambiar un canal de la agencia
                from agentes import expedientes_agenda
                r = expedientes_agenda.guardar_canal(datos)
                return self._json(r, 400 if "error" in r else 200)
            if ruta == "/api/expedientes/ajustes":  # 💳 que el equipo de Expedientes pueda usar la API
                return self._json(expedientes.cambiar_ajustes(datos))
            if ruta.startswith("/api/expedientes/"):
                eid = ruta.rsplit("/", 1)[-1]
                try:
                    r = expedientes.borrar(eid) if datos.get("accion") == "borrar" else expedientes.accion(eid, datos)
                except ValueError as exc:
                    return self._json({"error": str(exc)}, 404)
                except Exception as exc:  # noqa: BLE001
                    return self._json({"error": str(exc)[:300]}, 500)
                return self._json(r, 400 if "error" in r and not r.get("confirmar") else 200)
            if ruta == "/api/sala/probar_ssh":  # 🔑 ¿esa compu ya entra al servidor con su llave?
                r = oficina.probar_ssh(str(datos.get("compu") or ""))
                return self._json(r, 400 if "error" in r else 200)
            if ruta == "/api/servidor/actualizar":  # 🔄 que el servidor agarre la versión nueva ya (en ~1 min)
                try:
                    (config.BASE.parent / ".actualizar_ya").write_text(str(time.time()), encoding="utf-8")
                except OSError as exc:
                    return self._json({"error": f"No pude pedirlo: {exc}"}, 500)
                oficina._tocar()
                return self._json({"ok": True})
            if ruta == "/api/resultados/actualizar":  # 📊 traer los números ahora
                threading.Thread(target=oficina.revisar_resultados, args=(True,), daemon=True).start()
                return self._json({"ok": True})
            if ruta == "/api/leccion/quitar":
                from agentes import lecciones
                lecciones.quitar(str(datos.get("id", "")))
                oficina._tocar()
                return self._json({"ok": True})
            if ruta == "/api/piloto":  # 🚀 piloto automático: prender / apagar
                with oficina.lock:
                    oficina.piloto = bool(datos.get("activo"))
                    oficina._tocar()
                return self._json({"ok": True, "activo": oficina.piloto})
            if ruta == "/api/ideas/auto":  # ☀️ ideas solas cada mañana: prender / apagar
                with oficina.lock:
                    oficina.ideas_auto = bool(datos.get("activo"))
                    oficina._tocar()
                return self._json({"ok": True, "activo": oficina.ideas_auto})
            if ruta == "/api/ideas":
                oficina.pedir_ideas(str(datos.get("guia", ""))[:500], str(datos.get("canal", ""))[:40])
                return self._json({"ok": True})
            if ruta.startswith("/api/idea/"):
                accion = datos.get("accion")
                if accion not in ("aprobar", "rechazar", "comentar"):
                    return self._json({"error": "acción inválida"}, 400)
                r = oficina.responder_idea(ruta.rsplit("/", 1)[-1], accion, str(datos.get("texto", ""))[:1000])
                return self._json(r, 400 if "error" in r else 200)
            if ruta.startswith("/api/proyecto/"):
                r = oficina.accion_proyecto(ruta.rsplit("/", 1)[-1], str(datos.get("accion")),
                                            str(datos.get("texto", ""))[:2000], int(datos.get("titulo", 1) or 1),
                                            str(datos.get("privacidad", "")), str(datos.get("titulo_libre", ""))[:150])
                return self._json(r, 400 if "error" in r else 200)
            self._json({"error": "no encontrado"}, 404)

    return ThreadingHTTPServer((host, puerto), Manejador)


def prender_tienda_demo() -> None:
    """En modo demo prende también la oficina de TikTok Shop (si no está ya prendida), para ver el edificio completo."""
    import atexit
    import subprocess
    import sys

    if config.env("DEMO_SIN_EXTRAS"):  # 🛠️ la prueba del taller del director: solo la oficina
        return
    for script, url, defecto in ((config.BASE.parent / "tiktokshop" / "tienda.py", TIENDA_URL, 8766),
                                 (config.BASE.parent / "salaedicion" / "sala.py", SALA_URL, 8767)):
        if not script.exists():
            continue
        try:
            requests.get(url + "/api/estado", timeout=1)
            continue  # ya está prendida
        except requests.RequestException:
            pass
        puerto = urlparse(url).port or defecto
        proceso = subprocess.Popen([sys.executable, str(script), "--demo", "--puerto", str(puerto)], cwd=script.parent)
        atexit.register(proceso.terminate)


def configurar_suscripcion() -> None:
    """Asistente: conecta tu plan de Claude (Pro/Max) para que la oficina lo use en vez de los créditos de la API."""
    import getpass
    import os
    import re as _re
    import subprocess

    cli = ia.claude_cli()
    if not cli:
        raise SystemExit("No encontré Claude Code en el servidor. Corre primero:\n"
                         "  sudo bash /opt/canal/autocanal/despliegue/actualizar.sh")
    print("Conectar tu suscripción de Claude.\n"
          "1) Ahorita se abre el inicio de sesión de Claude Code. Copia el enlace que salga, ábrelo en tu navegador,\n"
          "   entra con tu cuenta de Claude (la del plan) y pega aquí el código que te dé.\n"
          "2) Al final te mostrará un token largo (empieza con sk-ant-oat…). Cópialo completo.\n")
    input("Dale Enter para empezar…")
    casa = ia._env_suscripcion()
    casa.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    subprocess.run([cli, "setup-token"], check=False, env=casa)
    token = getpass.getpass("\n3) Pega aquí el token que te mostró (no se ve al pegarlo): ").strip()
    if not token.startswith("sk-ant-"):
        raise SystemExit("Eso no parece el token. Vuelve a correr esto y copia el que empieza con sk-ant-oat.")
    env = config.BASE / ".env"
    texto = env.read_text(encoding="utf-8") if env.exists() else ""
    for clave, valor in (("CLAUDE_CODE_OAUTH_TOKEN", token), ("MOTOR_IA", "auto")):
        if _re.search(rf"^{clave}=", texto, flags=_re.M):
            texto = _re.sub(rf"^{clave}=.*$", lambda _: f"{clave}={valor}", texto, flags=_re.M)
        else:
            texto = texto.rstrip("\n") + f"\n{clave}={valor}\n"
    env.write_text(texto, encoding="utf-8")
    os.chmod(env, 0o600)
    os.environ["CLAUDE_CODE_OAUTH_TOKEN"], os.environ["MOTOR_IA"] = token, "auto"
    print("\n4) Probando…")
    try:
        r = ia._por_suscripcion("Respondes en español.", "Saluda al jefe en 5 palabras.",
                                {"type": "object", "properties": {"saludo": {"type": "string"}},
                                 "required": ["saludo"], "additionalProperties": False}, "whatsapp", "prueba", "low",
                                espera=90)
    except ia.ErrorIA as exc:
        raise SystemExit(f"No funcionó: {exc}")
    print(f"\n✔ ¡Funciona! Claude dice: {r['saludo']}")
    print("La oficina ahora usa tu plan; si se acaba el límite, sigue con los créditos de la API.")
    print("5) Reinicia la oficina:  sudo systemctl restart oficina")


def probar_miniatura() -> None:
    """Prueba la miniatura ilustrada con Gemini y deja el resultado en salida/_prueba_miniatura.jpg."""
    from agentes import ilustrador

    if not ilustrador.disponible():
        raise SystemExit("Falta instalar cairosvg: corre sudo bash /opt/canal/autocanal/despliegue/actualizar.sh")
    carpeta = config.SALIDA
    carpeta.mkdir(exist_ok=True)
    fondo = carpeta / "_prueba_fondo.jpg"
    print("Dibujando (tarda 1 o 2 minutos)…")
    try:
        escena = ("A very happy cartoon man holding a smartphone that shows a slot machine game, gold coins and "
                  "dollar bills flying around, casino city at night background")
        (ilustrador.dibujar(escena, [], fondo) if ilustrador.motor() == "gemini" else ilustrador.dibujar_svg(escena, [], fondo))
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"✖ {exc}")
    ilustrador.componer(fondo, None, "¿Paga o estafa?", "blanco", carpeta / "_prueba_miniatura.jpg")
    print("✔ ¡Funciona! Mírala en tu oficina: /salida/_prueba_miniatura.jpg")


def main() -> None:
    global ESTADO
    p = argparse.ArgumentParser(description="Oficina visual de agentes")
    p.add_argument("--demo", action="store_true", help="simula Claude, Play Store y la publicación")
    p.add_argument("--puerto", type=int, default=8765)
    p.add_argument("--host", default="127.0.0.1",
                   help="0.0.0.0 para aceptar conexiones de fuera (exige OFICINA_PASSWORD)")
    p.add_argument("--sin-navegador", action="store_true")
    p.add_argument("--configurar-telegram", "--telegram-id", action="store_true", dest="configurar_telegram",
                   help="asistente para conectar tu Telegram")
    p.add_argument("--probar-whatsapp", action="store_true", help="te manda un WhatsApp de prueba y sale")
    p.add_argument("--probar-wordpress", action="store_true", help="revisa la conexión con tu blog y sale")
    p.add_argument("--configurar-whatsapp", action="store_true", help="asistente para poner los datos de WhatsApp")
    p.add_argument("--configurar-github", action="store_true", help="token de GitHub para que el director suba sus arreglos")
    p.add_argument("--configurar-tampico", action="store_true", help="conecta Facebook, Instagram y WhatsApp de Tampiqueando")
    p.add_argument("--configurar-suscripcion", action="store_true",
                   help="conecta tu plan de Claude (Pro/Max) para no gastar créditos de la API")
    p.add_argument("--probar-miniatura", action="store_true", help="prueba la miniatura ilustrada con Gemini y sale")
    a = p.parse_args()
    if a.probar_miniatura:
        return probar_miniatura()
    if a.configurar_suscripcion:
        return configurar_suscripcion()
    if a.configurar_whatsapp:
        return configurar_whatsapp()
    if a.configurar_tampico:
        return configurar_tampico()
    if a.configurar_telegram:
        return configurar_telegram()
    if a.configurar_github:
        from agentes import director_taller
        return director_taller.configurar()
    if a.probar_whatsapp:
        return probar_whatsapp()
    if a.probar_wordpress:
        return probar_wordpress()
    a.demo = a.demo or config.env("OFICINA_DEMO") == "1"
    if a.host not in ("127.0.0.1", "localhost") and not PASSWORD:
        raise SystemExit("Para abrir la oficina a internet pon OFICINA_PASSWORD en .env.")
    if a.demo:
        from agentes import simulado

        simulado.activar()
        ESTADO = config.BASE / "oficina_estado_demo.json"
        prender_tienda_demo()
    oficina = Oficina(a.demo)
    from agentes import prueba as prueba_mod
    prueba_mod.OFICINA_LOCAL = f"http://127.0.0.1:{a.puerto}"  # para que la sala le pregunte al cerebro del robot
    servidor = crear_servidor(oficina, a.puerto, a.host)
    url = f"http://localhost:{a.puerto}"
    print(f"🏢 Oficina abierta en {url}" + ("  (modo demo)" if a.demo else "")
          + (f"  · ideas diarias a las {IDEAS_HORA} ({IDEAS_ZONA}) {'prendidas' if oficina.ideas_auto else 'apagadas'}"
             if IDEAS_HORA else "")
          + ("  · Telegram" if tg.activo() else "") + ("  · WhatsApp" if wa.activo() else "")
          + (f" (avisos: {NIVEL_AVISOS})" if tg.activo() or wa.activo() else "")
          + "  — Ctrl+C para cerrar", flush=True)
    if not a.sin_navegador:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nOficina cerrada.")


if __name__ == "__main__":
    main()
