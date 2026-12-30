"""Automatización del canal: de la idea al video publicado.

Uso rápido:
    python canal.py ideas                      # sugiere apps para investigar
    python canal.py crear com.ejemplo.app      # investiga, escribe, narra, edita (todo local)
    python canal.py publicar com.ejemplo.app   # sube blog a WordPress y video a YouTube
    python canal.py automatico --n 2           # ideas + crear las 2 mejores (sin publicar)
    python canal.py demo                       # prueba la edición sin APIs ni internet
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from agentes import config

# Qué necesita cada etapa para empezar. Las que no dependen entre sí corren al mismo tiempo
# en la oficina (por ejemplo, el blog se escribe mientras se hace el guion).
DEPENDE = {
    "investigar": [],
    "guion": ["investigar"],
    "blog": ["investigar"],
    "voz": ["guion"],
    "miniatura": ["guion"],
    "video": ["voz"],
}
ETAPAS = ["investigar", "guion", "voz", "miniatura", "video", "blog"]  # orden si se hace de una en una


def _leer(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


class GuionRechazado(RuntimeError):
    """Gabi se negó a escribir el guion («NO PUBLICAR»: casino, préstamos…). No es falla: no se reintenta."""


def leer_guion(carpeta: Path) -> dict | None:
    """El guion guardado; uno sin escenas (Gabi se negó o falló) cuenta como si no existiera."""
    guion = _leer(carpeta / "guion.json")
    return guion if guion and guion.get("escenas") else None


def _guardar(p: Path, datos) -> None:
    p.write_text(json.dumps(datos, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _clips(app_id: str) -> list[str]:
    carpeta = config.ENTRADA / app_id
    if not carpeta.exists():
        return []
    return [str(p) for p in sorted(carpeta.iterdir()) if p.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm")]


def _slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")[:60] or "app"


def afectadas(desde: str | None) -> set[str]:
    """Etapas que hay que rehacer si se pide rehacer desde `desde` (ella y todo lo que depende de ella)."""
    if desde is None:
        return set()
    if desde == "recolectar":
        desde = "investigar"
    salida, pendientes = set(), [desde]
    while pendientes:
        e = pendientes.pop()
        if e not in salida:
            salida.add(e)
            pendientes += [k for k, deps in DEPENDE.items() if e in deps]
    return salida


class Produccion:
    """Todo lo que se va armando de un video. Cada método es una etapa (un agente)."""

    def __init__(self, app_id: str, con_web: bool = True, minutos: int = 6, voz: str | None = None,
                 desde: str | None = None, notas: str = ""):
        # "com.app~2" = segundo video de la misma app: misma app en Play Store, otra carpeta
        self.app_id, self.con_web, self.minutos, self.voz, self.notas = app_id.split("~")[0], con_web, minutos, voz, notas
        self.rehacer = afectadas(desde)
        self.carpeta = config.SALIDA / app_id
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.clips = _clips(app_id) or _clips(self.app_id)
        self.prueba = None
        self.ficha = self.imagenes = self.expediente = self.guion = self.entrada = None
        self.video = self.mini = None

    def investigar(self) -> None:
        from agentes import investigador

        c = self.carpeta
        from agentes import temas

        es_tema = self.app_id.startswith("tema:")
        origen = _leer(c / "origen.json") or {}
        if (c / "ficha.json").exists() and "investigar" not in self.rehacer:
            datos = {"ficha": _leer(c / "ficha.json"), "resenas": _leer(c / "resenas.json"),
                     "imagenes": _leer(c / "imagenes.json")}
        else:
            print("  · recolectando datos")
            datos = (temas.recolectar(self.app_id, c, origen) if es_tema
                     else investigador.recolectar(self.app_id, c, origen.get("nombre", "")))
        self.ficha, self.imagenes = datos["ficha"], datos["imagenes"]
        self.prueba = None
        if not es_tema:  # 📱 la prueba propia: tu grabación o la del Android viejo
            from agentes import editor, estilo, prueba

            nombre = (self.ficha or {}).get("title") or self.app_id
            solo = self.solo_grabacion()
            if (not prueba.grabaciones(c.name)
                    and (estilo.cargar()["ajustes"].get("probar_en_cel") or origen.get("grabar_cel") or solo)
                    and prueba.celular_disponible()):
                print("  · le pido al celular que la pruebe")
                paquete = "" if self.app_id.startswith("web:") else self.app_id.split("~")[0]
                prueba.pedir_al_celular(c.name, origen.get("nombre") if origen.get("ya_instalada") else nombre, paquete,
                                        avance=editor._avance, ya_instalada=bool(origen.get("ya_instalada")))
            self.clips = [str(p) for p in prueba.grabaciones(c.name)] or self.clips
            if solo and not self.clips:  # 📱 este canal es 100% grabación: sin grabación no hay video
                motivo = prueba.ULTIMO_ERROR["texto"]
                raise RuntimeError("No pude grabar la app en el cel" + (f" ({motivo})" if motivo else "") + ". Este canal "
                                   "es 100% grabación: revisa en Sala que tu cel salga 📱 (desbloqueado) y dale "
                                   "Reintentar, o sube tu grabación con «📱 Subir mi grabación».")
            if self.clips:
                print(f"  · viendo {len(self.clips)} grabación(es) de la prueba")
                self.prueba = prueba.analizar(c.name, c, nombre)
                datos["prueba"] = self.prueba
        self.expediente = _leer(c / "expediente.json")
        firma_prueba = (self.prueba or {}).get("firma")
        if self.expediente is not None and firma_prueba and self.expediente.get("prueba_firma") != firma_prueba:
            self.expediente = None  # llegó una grabación nueva: se rehace el expediente con ella
        if self.expediente is None or "investigar" in self.rehacer:
            self.expediente = (temas.analizar(datos, c, con_web=self.con_web) if es_tema
                               else investigador.analizar(datos, c, con_web=self.con_web))
        print(f"    veredicto: {self.expediente['veredicto']}" if not es_tema
              else f"    tema: {self.ficha['title']} — {self.ficha.get('angulo', '')}")

    def _musica_libre(self) -> None:
        """🎵 Música de fondo sin copyright para este video (si no subiste la tuya en Estilo): una pista de dominio
        público (CC0) de Openverse, para no tener que dar crédito. Si no se puede, el video va sin música."""
        import subprocess
        import sys

        from agentes import estilo
        destino = self.carpeta / "musica.mp3"
        if destino.exists() or estilo.archivo("musica"):
            return
        try:
            sys.path.insert(0, str(config.BASE.parent / "salaedicion"))
            import musica_libre
            for consulta in ("lofi chill", "background calm beat", "upbeat instrumental"):
                pistas = [o for o in musica_libre.buscar(consulta, 120, 10) if o["licencia"] in ("cc0", "pdm")]
                if pistas:
                    nombre = musica_libre.descargar(pistas[0], self.carpeta / "_musica")
                    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(self.carpeta / "_musica" / nombre),
                                    "-vn", "-ac", "2", "-ar", "44100", "-b:a", "160k", str(destino)], check=True)
                    print(f"  · música libre (dominio público): «{pistas[0]['titulo']}» de {pistas[0]['autor']}", flush=True)
                    return
        except Exception as exc:  # noqa: BLE001 — sin música el video sale igual
            print(f"  · no conseguí música libre ({exc}); va sin música", flush=True)

    def solo_grabacion(self) -> bool:
        """📱 Videos de apps de «Apps que sí pagan»: 100% la grabación del cel, narrada (ajuste en Estilo)."""
        import os

        from agentes import estilo
        if os.environ.get("AUTOCANAL_DEMO"):  # en la demo no hay cel
            return False
        return (not self.app_id.startswith("tema:") and _canal_de(self.carpeta.name) == "principal"
                and bool(estilo.cargar()["ajustes"].get("solo_grabacion", True)))

    def guionizar(self) -> None:
        from agentes import guionista

        self.guion = leer_guion(self.carpeta)
        if self.guion is None or "guion" in self.rehacer:
            prueba = _leer(self.carpeta / "prueba.json") or {}
            info = []
            for i, x in enumerate(self.clips, 1):
                g = {"indice": i, "archivo": Path(x).name}
                d = next((x for x in prueba.get("grabaciones", []) if x["archivo"] == g["archivo"]), None)
                if d:  # el guion puede elegir el segundo exacto de cada momento
                    g["segundos"] = d["segundos"]
                    g["momentos"] = [{"segundo": m["segundo"], "que_se_ve": m["que_se_ve"]}
                                     for m in prueba.get("momentos", []) if m.get("grabacion") == d["indice"]]
                info.append(g)
            notas, minutos = self.notas, self.minutos
            if self.solo_grabacion() and info:  # 📱 la voz narra la grabación de principio a fin
                largo = sum(float(g.get("segundos") or 0) for g in info)
                if largo:
                    minutos = max(3, min(8, round(largo / 60)))
                notas = (notas + "\n\n" + guionista.SOLO_GRABACION).strip()
            guion = guionista.escribir(self.ficha, self.expediente, info, minutos, notas)
            if not guion.get("escenas"):  # 🚫 sin escenas no se guarda ni se manda a editar
                descripcion = " ".join((guion.get("descripcion") or "").split())
                titulo = next(iter(guion.get("titulos") or []), "")
                if any(re.match(r"\W*NO PUBLICAR", x, flags=re.I) for x in (descripcion, titulo)):
                    raise GuionRechazado((descripcion or titulo)[:300])
                raise RuntimeError("El guionista no escribió ninguna escena")
            self.guion = guion
            _guardar(self.carpeta / "guion.json", self.guion)

    def narrar(self) -> None:
        from agentes import voz as voz_mod

        if "voz" in self.rehacer:
            for f in [*(self.carpeta / "audio").glob("*.mp3"), *(self.carpeta / "audio").glob("*.json")]:
                f.unlink()
        voz_mod.narrar(self.guion["escenas"], self.carpeta, self.voz)
        _guardar(self.carpeta / "guion.json", self.guion)

    def miniatura(self) -> None:
        """Dani hace varias opciones con tu estilo y elige la que más se parece a tus referencias."""
        import shutil

        from agentes import estilo, graficos

        from agentes import ilustrador

        datos = estilo.cargar()
        refs = estilo.referencias()
        # 🎨 videos de apps: 3 miniaturas ilustradas (caricatura con IA + tu plantilla), si hay clave de Gemini
        if (not self.app_id.startswith("tema:") and ilustrador.disponible() and datos["ajustes"].get("miniaturas_ia", True)
                and _canal_de(self.carpeta.name) == "principal"):  # ese estilo es solo de "Apps que sí pagan"
            try:
                opciones = ilustrador.miniaturas(self.ficha, self.expediente, self.guion, self.imagenes, self.carpeta)
            except Exception as exc:  # noqa: BLE001 — si falla, Dani hace las de siempre
                print(f"  · las miniaturas ilustradas fallaron ({exc}); hago las de siempre", flush=True)
                opciones = []
            if opciones:
                elegida, razon = 0, opciones[0]["por_que"]
                if len(opciones) > 1:
                    elegida, razon = elegir_miniatura([self.carpeta / o["archivo"] for o in opciones], refs)
                shutil.copyfile(self.carpeta / opciones[elegida]["archivo"], self.carpeta / "miniatura.jpg")
                _guardar(self.carpeta / "miniaturas.json", {"opciones": opciones, "elegida": elegida, "razon": razon})
                self._ligar_paquetes(opciones, elegida)
                self.mini = self.carpeta / "miniatura.jpg"
                return
        spec, n = datos.get("miniaturas"), int(datos["ajustes"].get("opciones_miniatura", 3))
        from agentes import canales
        canal = _canal_de(self.carpeta.name)
        # en canales con mascota (Lanudo), ella sale en la miniatura con cara de sorpresa
        cara_canal = str(canales.mascota(canal, "sorprendido")) if canal != canales.PRINCIPAL and canales.mascota(canal) else None
        caps = self.imagenes.get("capturas") or []
        textos = [t for t in (self.guion.get("textos_miniatura") or []) if t.strip()] or [self.guion["texto_miniatura"]]
        opciones = []
        if canales.get(canal).get("nicho") == "fraudes" or canal == "fraudes":
            # 🐑 fraudes: diseño propio del canal (logo + nombre de la app + gancho + Lanudo), sin capturas del video
            opciones = miniaturas_marca(self.carpeta, self.ficha, self.imagenes, self.guion, canal, max(n, 1))
        for i in range(n if not opciones else 0):
            texto = textos[i % len(textos)]
            espejo = i >= len(textos) or (i == 1 and len(textos) == 1)
            captura = caps[i % len(caps)] if caps else None
            p = self.carpeta / f"miniatura_{i + 1}.jpg"
            graficos.miniatura(texto, self.guion["sello_miniatura"], self.imagenes.get("icono"), captura, p, spec, espejo=espejo,
                               cara_ruta=cara_canal)
            opciones.append({"archivo": p.name, "texto": texto})
        elegida, razon = 0, "La primera opción."
        if len(opciones) > 1 and refs:
            elegida, razon = elegir_miniatura([self.carpeta / o["archivo"] for o in opciones], refs)
        shutil.copyfile(self.carpeta / opciones[elegida]["archivo"], self.carpeta / "miniatura.jpg")
        _guardar(self.carpeta / "miniaturas.json", {"opciones": opciones, "elegida": elegida, "razon": razon})
        self._ligar_paquetes(opciones, elegida)
        self.mini = self.carpeta / "miniatura.jpg"

    def _ligar_paquetes(self, opciones: list[dict], elegida: int) -> None:
        """🎁 cada paquete de empaque con su miniatura; el título que se publica va con la miniatura elegida."""
        from agentes import empaque
        if self.guion and self.guion.get("paquetes"):
            self.guion = empaque.ligar_miniaturas(self.guion, opciones, elegida)
            _guardar(self.carpeta / "guion.json", self.guion)

    def editar(self) -> None:
        from agentes import edicion_remota, editor

        ctx = {"ficha": self.ficha, "expediente": self.expediente, "imagenes": self.imagenes,
               "solo_grabacion": self.solo_grabacion()}
        if ctx["solo_grabacion"]:
            self._musica_libre()
        # 🖥️ si hay una compu de la sala libre, edita ella (más rápida); si no, el servidor
        self.video = edicion_remota.editar_en_sala(self.guion["escenas"], ctx, self.carpeta, self.clips,
                                                   avance=editor._avance)
        if self.video:
            return
        original = getattr(editor.contexto, "al_avanzar", None)
        if original:  # que se vea dónde se está editando
            editor.contexto.al_avanzar = lambda paso, f: original(paso if paso.startswith("☁️") else f"☁️ Servidor: {paso}", f)
        try:
            self.video = editor.editar(self.guion["escenas"], ctx, self.carpeta, self.clips)
        finally:
            editor.contexto.al_avanzar = original

    def redactar(self) -> None:
        from agentes import blog

        self.entrada = _leer(self.carpeta / "blog.json")
        if self.entrada is None or "blog" in self.rehacer:
            self.entrada = blog.escribir(self.ficha, self.expediente, len(self.imagenes.get("capturas") or []))
            _guardar(self.carpeta / "blog.json", self.entrada)
        (self.carpeta / "blog_preview.html").write_text(
            f"<meta charset='utf-8'><h1>{self.entrada['titulo']}</h1>{self.entrada['html']}", encoding="utf-8")

    def cargar(self, nombre: str) -> None:
        """Toma lo que ya se hizo antes en esa etapa, sin rehacerlo (para reintentos y cambios)."""
        c = self.carpeta
        if nombre == "investigar":
            self.ficha, self.imagenes = _leer(c / "ficha.json"), _leer(c / "imagenes.json")
            self.expediente = _leer(c / "expediente.json")
        elif nombre == "guion":
            self.guion = leer_guion(c)
        elif nombre == "miniatura":
            self.mini = c / "miniatura.jpg"
        elif nombre == "video":
            self.video = c / "video.mp4"
        elif nombre == "blog":
            self.entrada = _leer(c / "blog.json")
        faltan = {"investigar": self.expediente, "guion": self.guion, "blog": self.entrada}.get(nombre, True)
        if faltan is None:
            raise RuntimeError(f"No encontré lo que ya se había hecho en la etapa '{nombre}'.")

    def etapa(self, nombre: str) -> None:
        {"investigar": self.investigar, "guion": self.guionizar, "voz": self.narrar,
         "miniatura": self.miniatura, "video": self.editar, "blog": self.redactar}[nombre]()

    def cerrar(self) -> Path:
        _reporte(self.carpeta, self.ficha, self.expediente, self.guion, self.entrada, self.video, self.mini)
        return self.carpeta


ELEGIR = {
    "type": "object",
    "properties": {"opcion": {"type": "integer", "description": "Número de la opción elegida (empieza en 1)"},
                   "razon": {"type": "string"}},
    "required": ["opcion", "razon"],
    "additionalProperties": False,
}


def elegir_miniatura(opciones: list[Path], referencias: list[Path]) -> tuple[int, str]:
    """Haiku compara las opciones con tus referencias y elige la más parecida y llamativa."""
    from agentes import claude, estilo

    contenido = [{"type": "text", "text": "REFERENCIAS DEL ESTILO DEL CANAL:"}]
    contenido += [estilo.imagen_bloque(r, 480) for r in referencias[:4]]
    for i, o in enumerate(opciones, 1):
        contenido += [{"type": "text", "text": f"OPCIÓN {i}:"}, estilo.imagen_bloque(o, 640)]
    contenido.append({"type": "text", "text": "¿Qué opción se parece más al estilo de las referencias y es más llamativa "
                                              "y legible en tamaño chico? Responde el número y por qué en una frase."})
    try:
        r = claude.json_estructurado("Eres diseñadora de miniaturas de YouTube.", contenido, ELEGIR,
                                     tarea="miniatura", que="elegir miniatura")
        n = int(r["opcion"]) - 1
        return (n if 0 <= n < len(opciones) else 0), r["razon"]
    except Exception as exc:  # noqa: BLE001 — si no se puede elegir, se queda la primera
        return 0, f"No pude comparar ({exc}); quedó la primera."


def crear(app_id: str, con_web: bool = True, minutos: int = 6, voz: str | None = None,
          desde: str | None = None, notas: str = "") -> Path:
    """Hace el video completo, una etapa tras otra (desde la terminal)."""
    p = Produccion(app_id, con_web, minutos, voz, desde, notas)
    print(f"\n▶ {app_id}  ({len(p.clips)} clip(s) tuyos en entrada/{app_id}/)")
    for i, etapa in enumerate(ETAPAS, 1):
        print(f"{i}/{len(ETAPAS)} {etapa}")
        p.etapa(etapa)
    p.cerrar()
    print(f"\n✔ Listo. Revisa {p.carpeta / 'REVISAR.md'} antes de publicar.")
    return p.carpeta


def _reporte(carpeta, ficha, exp, guion, entrada, video, mini) -> None:
    dur = sum(e.get("duracion", 0) for e in guion["escenas"])
    l = [f"# Revisión: {ficha['title']}", "",
         f"- Video: `{video.name}` ({dur / 60:.1f} min) · Miniatura: `{mini.name}` · Blog: `blog_preview.html`",
         (f"- **Tema:** {exp.get('angulo', '')}" if exp.get("tipo") == "tema" else f"- **Veredicto:** {exp['veredicto']}"),
         f"- {exp['resumen']}",
         f"- Búsqueda en internet: {exp.get('investigacion_web', 'hecha')}", "",
         "## Antes de publicar, comprueba tú mismo", *[f"- [ ] {p}" for p in exp["pendiente_de_probar"]],
         "- [ ] Cada afirmación del guion está respaldada abajo", "",
         "## Señales y evidencia"]
    for s in exp["senales"]:
        l.append(f"- **[{s['gravedad']}] {s['senal']}** — {s['evidencia']} _(fuente: {s['fuente']})_")
    l += ["", "## Fuentes web", *[f"- [{f['titulo']}]({f['url']})" for f in exp.get("fuentes_web", [])], "",
          "## Títulos propuestos", *[f"{i}. {t}" for i, t in enumerate(guion["titulos"], 1)], "",
          f"## Blog: {entrada['titulo']}", entrada["meta_descripcion"],
          f"- Palabra clave: **{entrada.get('palabra_clave', '')}** · secundarias: {', '.join(entrada.get('palabras_secundarias', []))}", "",
          "## Guion"]
    for i, e in enumerate(guion["escenas"], 1):
        l.append(f"{i}. _[{e['visual']} {e.get('indice', '')} {e.get('texto', '')}]_ {e['narracion']}")
    (carpeta / "REVISAR.md").write_text("\n".join(l), encoding="utf-8")


def logo_app(carpeta: Path, ficha: dict | None, imagenes: dict | None) -> str | None:
    """🏷️ El logo de verdad de la app: el de Play Store. En los temas (la imagen es un recorte de una foto de internet)
    se busca la app por su nombre en Play Store; si no aparece, la miniatura lleva el nombre en vez del logo."""
    from agentes import graficos, playstore

    ficha, imagenes = ficha or {}, imagenes or {}
    if not ficha.get("tema") and imagenes.get("icono") and Path(imagenes["icono"]).exists():
        return imagenes["icono"]
    guardado = carpeta / "img" / "logo_play.png"
    if guardado.exists():
        return str(guardado)
    nombre = graficos.nombre_corto(ficha.get("title") or "")
    llave = re.sub(r"[^a-z0-9]", "", nombre.lower())
    if len(llave) < 3:
        return None
    try:
        for r in playstore.buscar(nombre, n=5):
            titulo = re.sub(r"[^a-z0-9]", "", str(r.get("title") or "").lower())
            if titulo.startswith(llave) and r.get("icon"):
                guardado.parent.mkdir(parents=True, exist_ok=True)
                if playstore.descargar(r["icon"], guardado, 512):
                    return str(guardado)
                break
    except Exception as exc:  # noqa: BLE001 — sin Play Store va el nombre
        print(f"  · no encontré el logo de {nombre} en Play Store ({exc})", flush=True)
    return None


def miniaturas_marca(carpeta: Path, ficha: dict | None, imagenes: dict | None, guion: dict, canal: str,
                     n: int = 3) -> list[dict]:
    """🐑 Las opciones de miniatura de Cuida Tu Lana con el diseño del canal (una por paquete de empaque)."""
    from agentes import canales, empaque, graficos

    nombre = graficos.nombre_corto((ficha or {}).get("title") or "")
    logo = logo_app(carpeta, ficha, imagenes)
    paquetes = [p for p in (guion.get("paquetes") or []) if (p.get("texto_miniatura") or "").strip()]
    if not paquetes:
        textos = [t for t in (guion.get("textos_miniatura") or []) if t.strip()] or [guion.get("texto_miniatura") or nombre]
        paquetes = [{"texto_miniatura": t, "sello": guion.get("sello_miniatura") or ""} for t in textos]
    emociones = ("asustado", "enojado", "preocupado")
    opciones = []
    for i in range(n):
        paq = paquetes[i % len(paquetes)]
        emo = paq.get("emocion_lanudo") or emociones[i % 3]
        cara = str(canales.mascota(canal, emo)) if canales.mascota(canal) else None
        sello = empaque.recortar_sello(paq.get("sello") or "") or guion.get("sello_miniatura") or ""
        p = carpeta / f"miniatura_{i + 1}.jpg"
        graficos.miniatura_marca(nombre, paq["texto_miniatura"], sello, logo, p, cara, variante=i,
                                 marca=canales.get(canal).get("nombre", "").upper() or "CUIDA TU LANA")
        opciones.append({"archivo": p.name, "texto": paq["texto_miniatura"]})
    return opciones


def _canal_de(app_id: str) -> str:
    from agentes import canales
    return (_leer(config.SALIDA / app_id / "origen.json") or {}).get("canal") or canales.PRINCIPAL


def _hora_programada(privacidad: str, app_id: str = "") -> tuple[str | None, str]:
    """Si pediste público, el horario en que sale: el 📅 gestor de horarios (si está prendido) o la hora fija de la
    pestaña Estilo. Devuelve (UTC para YouTube, texto para ti)."""
    import datetime as dt
    from zoneinfo import ZoneInfo

    from agentes import agenda, estilo

    if privacidad == "public" and app_id and agenda.reglas()["activa"]:
        t = agenda.siguiente(app_id, agenda.tipo_de(app_id), canal=_canal_de(app_id))
        return t.strftime("%Y-%m-%dT%H:%M:%SZ"), agenda.texto(t)

    hora = estilo.cargar()["ajustes"].get("publicar_hora") or ""
    if privacidad != "public" or not hora:
        return None, ""
    zona = ZoneInfo(config.env("IDEAS_ZONA", "America/Mexico_City"))
    ahora = dt.datetime.now(zona)
    hh, mm = (int(x) for x in hora.split(":"))
    cuando = ahora.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if cuando < ahora + dt.timedelta(minutes=45):  # YouTube necesita margen; si ya pasó, mañana
        cuando += dt.timedelta(days=1)
    dia = "hoy" if cuando.date() == ahora.date() else "mañana"
    return cuando.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), f"{dia} a las {cuando:%H:%M}"


def publicar(app_id: str, titulo_n: int = 1, privacidad: str | None = None) -> dict:
    from agentes import blog, buscador, youtube

    carpeta = config.SALIDA / app_id
    guion, entrada = _leer(carpeta / "guion.json"), _leer(carpeta / "blog.json")
    imagenes = _leer(carpeta / "imagenes.json")
    if not (guion and entrada and (carpeta / "video.mp4").exists()):
        raise RuntimeError(f"Falta el video o el blog. Primero ejecuta: python canal.py crear {app_id}")
    pub = _leer(carpeta / "publicado.json") or {}
    from agentes import canales
    canal = pub.get("canal") or (_leer(carpeta / "origen.json") or {}).get("canal") or canales.PRINCIPAL
    pub["canal"] = canal

    con_blog = bool(config.env("WP_URL") and config.env("WP_USUARIO") and config.env("WP_APP_PASSWORD")) \
        and bool(canales.get(canal).get("blog"))  # el blog es del canal principal
    if "blog" not in pub:
        if con_blog:
            print("Subiendo entrada a WordPress…")
            try:
                wp = blog.WordPress()
                pub["blog"] = wp.publicar(entrada, imagenes, str(carpeta / "miniatura.jpg"), _slug(entrada["slug"]))
                pub.pop("blog_error", None)
                print(f"  · {pub['blog']['link']} ({pub['blog']['estado']})")
            except Exception as exc:  # noqa: BLE001 — el blog no detiene a YouTube; queda pendiente
                pub["blog"], pub["blog_error"] = None, str(exc)[:300]
                print(f"  · el blog falló ({exc}); sigo con YouTube y el blog queda pendiente")
        else:  # sin WordPress todavía: se sube solo a YouTube
            print("WordPress no está configurado: subo solo a YouTube.")
            pub["blog"] = None
        _guardar(carpeta / "publicado.json", pub)

    if "youtube" not in pub:
        print("Subiendo video a YouTube…")
        enlace = (pub.get("blog") or {}).get("link")
        if enlace:
            desc = guion["descripcion"].replace("{{BLOG_URL}}", enlace)
            if enlace not in desc:
                desc += f"\n\nAnálisis completo: {enlace}"
        else:
            desc = "\n".join(l for l in guion["descripcion"].splitlines() if "{{BLOG_URL}}" not in l)
        sintetico = config.env("VOZ_MOTOR", "edge") != "propia"
        publicar_en, programado = _hora_programada(privacidad or config.env("YT_PRIVACIDAD", "private"), app_id)
        previo = (pub.get("anterior") or {})  # 🔁 un video rehecho conserva la fecha que ya tenía (si no ha pasado)
        if publicar_en and previo.get("programado_utc"):
            import datetime as dt
            cuando = dt.datetime.strptime(previo["programado_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
            if cuando > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=45):
                publicar_en, programado = previo["programado_utc"], previo.get("programado") or programado
        pub["youtube"] = youtube.subir(carpeta / "video.mp4", carpeta / "miniatura.jpg",
                                       guion["titulos"][titulo_n - 1], desc, guion["etiquetas"], sintetico, privacidad,
                                       publicar_en, canal=canal)
        if programado:
            from agentes import agenda
            pub["programado"], pub["programado_utc"] = programado, publicar_en
            pub["tipo_video"], pub["titulo"] = agenda.tipo_de(app_id), guion["titulos"][titulo_n - 1]
            print(f"  · programado para hacerse público: {programado}")
        pub["privacidad_pedida"] = privacidad or config.env("YT_PRIVACIDAD", "private")
        try:
            pub["privacidad"] = youtube.privacidad_real(pub["youtube"], canal=canal)
        except Exception as exc:  # noqa: BLE001 — saberlo es un extra
            print(f"  · no pude revisar cómo quedó el video: {exc}")
        _guardar(carpeta / "publicado.json", pub)
        print(f"  · {pub['youtube']} ({pub.get('privacidad') or '?'})")

    if pub.get("youtube") and not pub.get("miniatura_puesta") and (carpeta / "miniatura.jpg").exists():
        try:  # aparte del video: si YouTube no la acepta, el video ya quedó arriba y no se vuelve a subir
            youtube.poner_miniatura(pub["youtube"], carpeta / "miniatura.jpg", canal=canal)
            pub["miniatura_puesta"], pub["miniatura_error"] = True, None
        except Exception as exc:  # noqa: BLE001
            pub["miniatura_error"] = str(exc)[:300]
            print(f"  · la miniatura no se pudo poner: {exc}")
        _guardar(carpeta / "publicado.json", pub)

    if pub.get("blog") and not pub.get("video_en_blog"):
        try:
            blog.WordPress().insertar_video(pub["blog"]["id"], pub["youtube"])
            pub["video_en_blog"] = True
        except Exception as exc:  # noqa: BLE001 — el video ya está en YouTube; esto queda pendiente
            pub["blog_error"] = f"No pude poner el video en el blog: {exc}"[:300]
        _guardar(carpeta / "publicado.json", pub)
    buscador.marcar_hecha(app_id.split("~")[0])
    print("✔ Publicado.")
    return pub


def publicar_blog(app_id: str) -> dict:
    """Sube después el blog que quedó pendiente, pone el video dentro y agrega el enlace a YouTube."""
    from agentes import blog, youtube

    carpeta = config.SALIDA / app_id
    entrada, imagenes = _leer(carpeta / "blog.json"), _leer(carpeta / "imagenes.json")
    pub = _leer(carpeta / "publicado.json") or {}
    if not entrada:
        raise RuntimeError("Este video no tiene entrada de blog escrita.")
    if not pub.get("blog"):
        wp = blog.WordPress()
        pub["blog"] = wp.publicar(entrada, imagenes, str(carpeta / "miniatura.jpg"), _slug(entrada["slug"]))
        pub.pop("blog_error", None)
        _guardar(carpeta / "publicado.json", pub)
    if pub.get("youtube") and not pub.get("video_en_blog"):
        blog.WordPress().insertar_video(pub["blog"]["id"], pub["youtube"])
        pub["video_en_blog"] = True
        _guardar(carpeta / "publicado.json", pub)
    if pub.get("youtube") and not pub.get("enlace_en_youtube"):
        try:
            youtube.agregar_a_descripcion(pub["youtube"], f"Análisis completo: {pub['blog']['link']}",
                                          canal=pub.get("canal"))
            pub["enlace_en_youtube"] = True
            _guardar(carpeta / "publicado.json", pub)
        except Exception as exc:  # noqa: BLE001 — el blog ya está; esto es un extra
            print(f"  · no pude poner el enlace en YouTube: {exc}")
    return pub


def demo() -> None:
    """Genera un video de prueba con datos inventados, sin APIs: verifica que ffmpeg y Pillow funcionan."""
    from PIL import Image, ImageDraw

    from agentes import editor, graficos, voz

    carpeta = config.SALIDA / "_demo"
    img = carpeta / "img"
    img.mkdir(parents=True, exist_ok=True)
    icono = Image.new("RGB", (512, 512), (255, 196, 0))
    ImageDraw.Draw(icono).text((150, 170), "$$", font=graficos.fuente(180), fill=(0, 120, 0))
    icono.save(img / "icono.png")
    caps = []
    for i in range(1, 4):
        c = Image.new("RGB", (1080, 2340), (30 + i * 40, 60, 120))
        d = ImageDraw.Draw(c)
        d.text((120, 900), f"GANA $500\nAL DÍA #{i}", font=graficos.fuente(130), fill=(255, 255, 255))
        c.save(img / f"captura_{i}.png")
        caps.append(str(img / f"captura_{i}.png"))
    imagenes = {"icono": str(img / "icono.png"), "portada": None, "capturas": caps}
    expediente = {"veredicto": "senales_de_alerta", "resenas_citadas": [
        {"usuario": "Laura M.", "estrellas": 1, "fecha": "2026-10-01", "likes": 312,
         "texto": "Llegué a los 50 dólares y al querer retirar me pidió ver 200 anuncios más. Nunca pagó."}]}
    escenas = [
        {"narracion": "Esta app promete quinientos pesos al día solo por jugar. ¿Será cierto?", "visual": "titulo", "indice": 0, "texto": "¿Paga de verdad?"},
        {"narracion": "Así se ve por dentro. Todo son monedas y premios gigantes.", "visual": "captura", "indice": 1, "texto": ""},
        {"narracion": "Pero mira lo que dicen los usuarios.", "visual": "resena", "indice": 0, "texto": ""},
        {"narracion": "El pago mínimo es de cincuenta dólares.", "visual": "dato", "indice": 0, "texto": "Pago mínimo: 50 USD"},
        {"narracion": "Mi veredicto: no pierdas tu tiempo.", "visual": "veredicto", "indice": 0, "texto": "No pierdas tu tiempo"},
    ]
    escenas = voz.narrar(escenas, carpeta, "silencio")
    graficos.miniatura("¿Te paga?", "NO PAGA", imagenes["icono"], caps[0], carpeta / "miniatura.jpg")
    video = editor.editar(escenas, {"ficha": {"title": "Demo"}, "expediente": expediente, "imagenes": imagenes},
                          carpeta, [])
    print(f"✔ Demo lista: {video} y {carpeta / 'miniatura.jpg'}")


def main() -> None:
    p = argparse.ArgumentParser(description="Automatización del canal de apps")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ideas"); s.add_argument("--n", type=int, default=5)
    s = sub.add_parser("crear"); s.add_argument("app_id")
    s.add_argument("--sin-web", action="store_true", help="no buscar en internet (más barato)")
    s.add_argument("--minutos", type=int, default=6)
    s.add_argument("--voz", choices=["edge", "elevenlabs", "silencio"])
    s.add_argument("--desde", choices=ETAPAS, help="rehacer esta etapa y las que dependen de ella")
    s = sub.add_parser("publicar"); s.add_argument("app_id")
    s.add_argument("--titulo", type=int, default=1, help="cuál de los 3 títulos usar")
    s = sub.add_parser("automatico"); s.add_argument("--n", type=int, default=1)
    s.add_argument("--publicar", action="store_true", help="publicar sin revisión humana (no recomendado)")
    sub.add_parser("demo")
    s = sub.add_parser("autorizar-youtube", help="da permiso a tu canal (crea youtube_token.json)")
    s.add_argument("--puerto", type=int, default=0, help="en un servidor usa 8090 con un túnel SSH")
    s.add_argument("--canal", default="principal",
                   help="id del canal (principal = el de siempre; otro nombre = canal extra en canales/<id>/)")
    s.add_argument("--nicho", choices=["apps", "fraudes", "libre"], default=None, help="de qué trata ese canal")
    s.add_argument("--sin-navegador", action="store_true", help="solo muestra el enlace (para servidores)")
    s.add_argument("--de-nuevo", action="store_true",
                   help="vuelve a pedir permiso aunque ya esté autorizado (para sumar las estadísticas)")
    a = p.parse_args()

    if a.cmd == "ideas":
        from agentes import buscador
        for i, c in enumerate(buscador.ideas(a.n), 1):
            print(f"{i}. [{c['potencial_vistas']}] {c['titulo']}  →  python canal.py crear {c['app_id']}\n"
                  f"   Video: {c['angulo']}\n   {c['por_que']}")
    elif a.cmd == "crear":
        crear(a.app_id, not a.sin_web, a.minutos, a.voz, a.desde)
    elif a.cmd == "publicar":
        publicar(a.app_id, a.titulo)
    elif a.cmd == "automatico":
        from agentes import buscador
        for c in buscador.ideas(a.n):
            try:
                crear(c["app_id"])
                if a.publicar:
                    publicar(c["app_id"])
            except Exception as exc:  # noqa: BLE001 — una app fallida no detiene las demás
                print(f"✖ {c['app_id']}: {exc}")
    elif a.cmd == "demo":
        demo()
    elif a.cmd == "autorizar-youtube":
        from agentes import canales, youtube
        cid = canales.slug(a.canal) if a.canal != canales.PRINCIPAL else canales.PRINCIPAL
        canales.carpeta(cid).mkdir(parents=True, exist_ok=True)
        if not canales.secreto(cid).exists():
            raise SystemExit(f"Falta {canales.secreto(cid)}: pon ahí el client_secret.json de ese canal.")
        canal_info = youtube._servicio(a.puerto, not a.sin_navegador, canal=cid, autorizar=True, de_nuevo=a.de_nuevo) \
            .channels().list(part="snippet", mine=True).execute()
        nombre = (canal_info.get("items") or [{}])[0].get("snippet", {}).get("title", "?")
        if cid != canales.PRINCIPAL:
            canales.guardar(cid, nombre=nombre, nicho=a.nicho or canales.get(cid).get("nicho") or "libre",
                            blog=False)
        print(f"✔ Listo, autorizado el canal: {nombre} (id en la oficina: {cid}). Se creó {canales.token(cid)}")
        print("📊 Estadísticas: " + ("conectadas, la oficina ya puede ver cómo le va a cada video."
                                    if youtube.tiene_analitica(cid) else
                                    "todavía no (vuelve a correr este comando con --de-nuevo)."))


if __name__ == "__main__":
    main()
