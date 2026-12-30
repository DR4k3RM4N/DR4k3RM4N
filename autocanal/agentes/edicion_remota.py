"""🖥️ Edu en tus compus: los videos de YouTube se editan en las compus de la sala de edición (más rápido y varios a la
vez); el servidor edita uno a la vez si no hay compu prendida.

Servidor: `editar_en_sala(...)` arma un paquete (audios, tiempos de palabras, imágenes, grabaciones, tu estilo y el
plan de efectos ya hecho), lo deja en la fila de la sala como trabajo "edu" y espera el video.
Compu: `python -m agentes.edicion_remota <carpeta>` (lo llama salaedicion/compu.py) arma el mismo video con el mismo
editor y deja video.mp4 en la carpeta.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

from . import config

SALA_URL = config.env("SALA_URL", "http://127.0.0.1:8767").rstrip("/")
ESTILO_ARCHIVOS = ("estilo.json", "fondo_relleno", "mascota.png", "musica.mp3", "whoosh.mp3", "intro.mp4", "outro.mp4",
                   "fuente_negrita.ttf", "cara.png")


def cerebro_ahora() -> str:
    """«hibrido» si se eligió Claude y el plan tiene uso ahorita; si el plan está en pausa (límite), «auto»."""
    import time

    from . import claude as ia
    from . import estilo as estilo_mod
    elegido = estilo_mod.cargar()["ajustes"].get("cerebro_edicion", "hibrido")
    if elegido == "auto":
        return "auto"
    if time.time() < getattr(ia, "_suscripcion_pausada_hasta", 0):
        return "auto"  # 🔁 se acabó el plan: el director toma el relevo hasta que vuelva
    return "hibrido"


class EsperandoCompuClaude(Exception):
    """⏸ El video espera a una compu de Miguel (no es falla): su categoría se edita solo en sus compus, o es de Cuida
    Tu Lana sin regla de máquina, con plan de Claude y sin compu con Claude prendida."""


ESPERA_COMPU_CLAUDE = "⏸ Esperando tu compu con Claude para editar"
ESPERA_COMPU = "⏸ Esperando tu compu para editar"


def compus_libres(tipo: str = "edu", maquina: str = "") -> int:
    """Compus prendidas que saben hacer ese tipo (maquina: «servidor», «compu» o vacío = todas)."""
    return lugares(tipo, maquina)[0]


def tipo_en_compu() -> str | None:
    """La mejor edición que pueden hacer ahorita las compus de Miguel (sin contar el servidor); None = ninguna prendida."""
    tipos = (["edu_ia"] if cerebro_ahora() == "hibrido" else []) + ["edu_estilo", "edu"]
    return next((t for t in tipos if compus_libres(t, "compu")), None)


SOLO_GRABACION_EDICION = """FORMATO 100% GRABACIÓN DEL CEL (lo más importante de este video):
- El protagonista es la grabación de pantalla de principio a fin. Cada escena lleva de fondo la grabación
  (`fondo.tipo: "video"`, `archivo` = la grabación, `desde` = el segundo que dice el guion, `ajuste: "contener"`,
  `movimiento: "fijo"` o un `acercar` muy suave): se ve completa, al centro, sobre su versión desenfocada.
- NADA de fondos degradados, imágenes externas, chats inventados ni comparativas que tapen el cel. Las capas solo
  ayudan a entender lo que se ve y van a los lados: `circulo`/`flecha` a lo que se toca o al saldo, `cintillo` con lo
  que pasa ("Me pide ver 30 anuncios"), `dato` chiquito para cifras (pago mínimo, saldo), `sello` al final con el
  veredicto. 1 capa a la vez, breve.
- Música de fondo bajita (la de estilo/musica.mp3, volumen 0.05-0.07) y pocos efectos de sonido.
- La escena 1 (gancho) puede abrir con `texto` golpe corto encima de la grabación."""


def lugares(tipo: str, maquina: str = "") -> tuple[int, int]:
    """(compus prendidas que saben hacer ese tipo, lugares libres que tienen ahorita)."""
    import requests
    try:
        j = requests.get(f"{SALA_URL}/interno/disponible", params={"tipo": tipo, "maquina": maquina}, timeout=3).json()
        compus = int(j.get("compus") or 0)
        return compus, int(j.get("libres", compus) or 0)
    except (requests.RequestException, ValueError):
        return 0, 0


def _direccion() -> str:
    """Lo que Claude (el editor de tu compu) debe respetar: manual del canal, tus correcciones y tus números."""
    from . import lecciones, manual
    try:
        return manual.para_agente()[:6000] + lecciones.para("editor", "disenadora")
    except Exception:  # noqa: BLE001
        return ""


def _preparar(escenas: list[dict], ctx: dict, carpeta: Path, clips: list[str]) -> tuple[list[str], dict]:
    """Junta todo en carpeta/remota/envio (dentro de salida/, donde la sala puede leer) con nombres únicos."""
    from . import estilo as estilo_mod
    from . import voz

    envio = carpeta / "remota" / "envio"
    shutil.rmtree(envio, ignore_errors=True)
    envio.mkdir(parents=True)
    mapa, entradas = {}, []

    def poner(origen: str | Path | None, relativa: str) -> str | None:
        if not origen or not Path(origen).exists():
            return None
        nombre = f"f{len(entradas):03d}_{Path(relativa).name}"
        destino = envio / nombre
        try:
            os.link(origen, destino)
        except OSError:
            shutil.copyfile(origen, destino)
        entradas.append(str(destino))
        mapa[nombre] = relativa
        return relativa

    escenas_r = []
    for i, e in enumerate(escenas, 1):
        e2 = dict(e)
        e2["audio"] = poner(e.get("audio"), f"audio/escena_{i:02d}{Path(e.get('audio') or 'a.mp3').suffix}")
        if e.get("audio"):
            poner(voz.tiempos(e["audio"]), f"audio/escena_{i:02d}.palabras.json")
        escenas_r.append(e2)
    img = ctx.get("imagenes") or {}
    imagenes_r = {"icono": poner(img.get("icono"), f"img/icono{Path(img.get('icono') or 'x.png').suffix}"),
                  "portada": None,
                  "capturas": [r for r in (poner(c, f"img/captura_{k}{Path(c).suffix}")
                                           for k, c in enumerate(img.get("capturas") or [], 1)) if r]}
    clips_r = [r for r in (poner(c, f"clips/clip_{k}{Path(c).suffix}") for k, c in enumerate(clips, 1)) if r]
    from . import canales
    for nombre in ESTILO_ARCHIVOS:
        if nombre == "musica.mp3" and (carpeta / "musica.mp3").exists():
            poner(carpeta / "musica.mp3", "estilo/musica.mp3")  # la música libre de este video
        elif nombre != "mascota.png":
            poner(config.ESTILO_DIR / nombre, f"estilo/{nombre}")
    masc = canales.mascota(canales.actual())
    poner(masc, "estilo/mascota.png")  # la del canal del video
    if masc and masc.parent.parent.name == "mascotas":  # mascota con varias caras (Lanudo): todas, para el editor IA
        for cara in sorted(masc.parent.glob("*.png")):
            if not cara.name.startswith("boca_"):
                poner(cara, f"mascota/{cara.name}")
    sfx = config.ESTILO_DIR / "sfx"
    for f in sorted(sfx.glob("*")) if sfx.exists() else []:
        poner(f, f"estilo/sfx/{f.name}")
    poner(carpeta / "plan_edicion.json", "plan_edicion.json")
    exp = ctx.get("expediente") or {}
    info_canal = canales.get(canales.actual())
    try:
        acento = (estilo_mod.cargar().get("miniaturas") or {}).get("color_acento") or "#FFD23F"
    except Exception:  # noqa: BLE001
        acento = "#FFD23F"
    prueba = {}
    try:
        prueba = json.loads((carpeta / "prueba.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    manifiesto = {"escenas": escenas_r, "clips": clips_r, "mapa": mapa,
                  "ctx": {"ficha": {k: (ctx.get("ficha") or {}).get(k) for k in ("title", "score", "installs", "developer")},
                          "expediente": exp, "imagenes": imagenes_r},
                  # 🎬 para el editor IA (Claude en tu compu)
                  "canal_nombre": info_canal.get("nombre"), "acento": acento, "direccion": _direccion(),
                  "datos": json.dumps({k: v for k, v in exp.items() if k not in ("informe_web", "fuentes_web")},
                                      ensure_ascii=False, default=str)[:8000],
                  "prueba": {"momentos": prueba.get("momentos") or []},
                  "solo_grabacion": bool(ctx.get("solo_grabacion"))}
    manifiesto["estilo_edicion"] = "lana" if canales.get(canales.actual()).get("nicho") == "fraudes" else "pro"
    manifiesto["cerebro"] = cerebro_ahora()  # "hibrido" (Claude con relevo del director) o "auto"
    if manifiesto["solo_grabacion"]:
        manifiesto["direccion"] = SOLO_GRABACION_EDICION + "\n\n" + manifiesto["direccion"]
    return entradas, manifiesto


def editar_en_sala(escenas: list[dict], ctx: dict, carpeta: Path, clips: list[str], avance=None) -> Path | None:
    """Manda la edición a una compu de la sala. Regresa el video o None (y el servidor la hace).
    Con la regla «compu» del director nunca regresa None: espera (EsperandoCompuClaude) o falla con el motivo."""
    import requests

    from . import canales, director, editor, efectos

    if not escenas:  # si no, la compu entrega un video vacío y parece culpa suya
        raise RuntimeError("El guion no tiene escenas")
    categoria = director.categoria_canal(canales.actual())
    # 🖥️ dónde pidió Miguel que se edite esta categoría (en la demo no hay sala: se edita aquí como siempre)
    regla = None if os.environ.get("AUTOCANAL_DEMO") else director.maquina(categoria)
    # 🎬 si tu compu puede (Claude Code + Remotion) y está prendido en Estilo, la edición la dirige Claude
    cerebro = cerebro_ahora()
    # 🧠 híbrido: Claude dirige (puliendo la base del director) mientras haya plan; sin plan, el director automático.
    # Cuida Tu Lana también: Claude pule la base de su estilo (cel + recortes). Una máquina que no para.
    hay_ia = not regla and cerebro == "hibrido" and compus_libres("edu_ia")
    if not regla and cerebro == "hibrido" and not hay_ia and categoria == "fraudes":
        # ⏸ Cuida Tu Lana: con plan, lo edita Claude en tu compu; el automático solo entra si se acabó el plan
        raise EsperandoCompuClaude(ESPERA_COMPU_CLAUDE)
    if regla == "servidor":
        # sin Node/Remotion en el servidor, lo edita la oficina misma (uno a la vez). No se manda «edu» a la compu
        # interna: ahí corre sin cola y el servidor tiene poca RAM.
        if not compus_libres("edu_estilo", "servidor"):
            return None
        tipo = "edu_estilo"
    elif regla == "compu":
        tipo = tipo_en_compu()
        if not tipo:
            raise EsperandoCompuClaude(ESPERA_COMPU)
    elif hay_ia:
        tipo = "edu_ia"
    elif compus_libres("edu_estilo"):
        tipo = "edu_estilo"
    else:
        tipo = "edu"
    if not regla and tipo == "edu" and not compus_libres():
        return None
    efectos.planear(escenas, carpeta)  # el plan de efectos se hace aquí (la compu no tiene tus claves)
    entradas, manifiesto = _preparar(escenas, ctx, carpeta, clips)
    if regla == "servidor":
        manifiesto["cerebro"] = "auto"
    salida = carpeta / "remota" / "salida"
    shutil.rmtree(salida, ignore_errors=True)
    salida.mkdir(parents=True)
    try:
        r = requests.post(f"{SALA_URL}/interno/trabajo", timeout=15, json={
            "tipo": tipo, "origen": "youtube", "categoria": categoria,
            "etiqueta": f"{'🎬 Claude' if tipo == 'edu_ia' else '🐑 Estilo' if tipo == 'edu_estilo' else 'Edu'}: {manifiesto['ctx']['ficha']['title']}"[:80],
            "parametros": {"manifiesto": manifiesto}, "entradas": entradas, "salida": str(salida)}).json()
        tid = r.get("id")
    except (requests.RequestException, ValueError) as exc:
        if regla != "compu":
            return None
        shutil.rmtree(carpeta / "remota", ignore_errors=True)
        if isinstance(exc, requests.ConnectionError):  # la sala se está reiniciando: se retoma en cuanto conteste
            raise EsperandoCompuClaude(ESPERA_COMPU) from exc
        raise RuntimeError(f"La sala de edición no aceptó el video: {str(exc)[:200]}") from exc
    if not tid:
        print(f"  · la sala no aceptó la edición: {r.get('error')}", flush=True)
        if regla == "compu":
            shutil.rmtree(carpeta / "remota", ignore_errors=True)
            raise RuntimeError(f"La sala de edición no aceptó el video: {r.get('error')}")
        return None
    print("  · la edición va a una compu de la sala" + (" (la dirige Claude)" if tipo == "edu_ia" else ""), flush=True)
    inicio, en_cola_desde, fila_desde = time.time(), time.time(), None
    libre_desde = None  # desde cuándo hay lugar libre y nadie lo toma (regla «compu»)
    esperar, motivo = False, "tardó más de 3 horas"  # regla «compu»: ¿espera a otra compu o es error de verdad?
    while time.time() - inicio < 3 * 3600:
        time.sleep(3)
        try:
            e = requests.get(f"{SALA_URL}/interno/trabajo/{tid}", timeout=5).json()
        except (requests.RequestException, ValueError):
            continue
        estado = e.get("estado")
        if estado == "listo":
            video = salida / "video.mp4"
            if video.exists() and video.stat().st_size > 10_000:
                final = carpeta / "video.mp4"
                shutil.move(str(video), final)
                # subtítulos .srt para YouTube (se hacen aquí en un instante)
                ajustes = __import__("agentes.estilo", fromlist=["cargar"]).cargar()["ajustes"]
                grande = ajustes["subtitulos"] == "grande"
                editor.subtitulos(escenas, carpeta / "subtitulos.srt",
                                  int(ajustes.get("palabras_subtitulo") or 0) or (3 if grande else 7),
                                  bool(ajustes.get("mayusculas_subtitulo")))
                shutil.rmtree(carpeta / "remota", ignore_errors=True)
                print(f"  · {e.get('compu') or 'la compu'} lo editó en {round((time.time() - inicio) / 60)} min", flush=True)
                return final
            motivo = "entregó el video vacío"
            break
        if estado in ("error", "cancelado"):
            motivo = str(e.get("error") or estado)
            esperar = estado == "cancelado" or motivo.startswith("La compu se apagó")  # (texto de Sala.ver)
            print(f"  · la compu no pudo editarlo ({motivo})" + ("" if regla == "compu" else "; lo edito aquí"), flush=True)
            break
        if estado == "en_cola":
            # 🖥️ el video espera su turno en tus compus (son más rápidas), pero sin quedarse atorado:
            # - si no hay NINGUNA compu prendida para esto en 3 min → lo edita el servidor;
            # - si hay lugar libre y en 8 min nadie lo toma (compu trabada o versión vieja) → el servidor;
            # - si están ocupadas, espera hasta 25 min en fila → luego el servidor.
            # Con la regla «compu» nunca va al servidor: sigue en fila, o queda en espera y la agenda lo retoma.
            fila_desde = fila_desde or time.time()
            en_fila = time.time() - fila_desde
            compus, libres = lugares(tipo, regla or "")
            libre_desde = (libre_desde or time.time()) if libres else None
            if not compus:
                if time.time() - en_cola_desde > 180:
                    esperar = True
                    break
            elif regla == "compu":
                en_cola_desde = time.time()
                if libre_desde and time.time() - libre_desde > 480:
                    print("  · ninguna compu lo tomó a tiempo; queda en espera", flush=True)
                    esperar = True
                    break
                if avance:
                    avance(f"🖥️ En fila para tu compu ({round(en_fila / 60)} min)", 0.02)
            else:
                en_cola_desde = time.time()
                if (libres and en_fila > 480) or en_fila > 1500:
                    print("  · ninguna compu lo tomó a tiempo; lo edito aquí", flush=True)
                    break
                if avance:
                    avance(f"🖥️ En fila para {'el servidor' if regla else 'tu compu'} ({round(en_fila / 60)} min; si tarda más de 25, lo hago aquí)", 0.02)
            continue
        en_cola_desde, fila_desde, libre_desde = time.time(), None, None
        if avance:
            avance(f"🖥️ {e.get('compu') or 'Compu'}: {e.get('paso') or 'editando'}", float(e.get("avance") or 0))
    try:
        requests.post(f"{SALA_URL}/interno/cancelar/{tid}", json={}, timeout=5)
    except requests.RequestException:
        pass
    shutil.rmtree(carpeta / "remota", ignore_errors=True)
    if regla == "compu":
        if esperar:
            raise EsperandoCompuClaude(ESPERA_COMPU)
        raise RuntimeError(f"Tu compu no pudo editar el video: {motivo}")
    return None


# ---------- del lado de la compu ----------
def correr(carpeta: Path) -> Path:
    """Arma el video con el paquete que ya está acomodado en `carpeta` (manifiesto.json + archivos)."""
    from . import editor

    m = json.loads((carpeta / "manifiesto.json").read_text(encoding="utf-8"))
    escenas = []
    for e in m["escenas"]:
        e = dict(e)
        if e.get("audio"):
            e["audio"] = str(carpeta / e["audio"])
        escenas.append(e)
    ctx = m["ctx"]
    img = ctx["imagenes"]
    img["icono"] = str(carpeta / img["icono"]) if img.get("icono") else None
    img["capturas"] = [str(carpeta / c) for c in img.get("capturas") or []]
    clips = [str(carpeta / c) for c in m.get("clips") or []]

    def avisar(paso: str, fraccion: float) -> None:
        print(f"AVANCE {fraccion:.3f} {paso}", flush=True)

    editor.contexto.al_avanzar = avisar
    return editor.editar(escenas, ctx, carpeta, clips)


if __name__ == "__main__":
    video = correr(Path(sys.argv[1]))
    print(f"LISTO {video}", flush=True)
