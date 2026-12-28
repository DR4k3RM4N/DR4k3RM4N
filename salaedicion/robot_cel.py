"""📱 El robot probador: tu Android viejo conectado por USB a esta compu.

La oficina manda un trabajo "probar_app". Esta compu:
1. empieza a grabar la pantalla del cel (adb screenrecord, en trozos de ~3 min);
2. le da el cel a Claude Code (tu plan) con las reglas de CLAUDE.md y los comandos de cel.py: instala la app de
   Play Store, la usa como una persona, ve los anuncios y anota de qué apps son, busca el pago mínimo y el retiro;
3. para la grabación, la junta, desinstala la app y sube prueba.mp4 + notas.json a la oficina.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import cel

AQUI = Path(__file__).resolve().parent
SIN_VENTANA = 0x08000000 if os.name == "nt" else 0

REGLAS = """# Eres el probador de apps del canal "Apps que sí pagan"

Manejas un celular Android de PRUEBAS por cable con `./cel` (lee `./cel` sin argumentos si dudas). La pantalla se
está grabando: lo que hagas sale en un video de YouTube. Trabaja como una persona curiosa que quiere saber si la app
de verdad paga.

## Tu misión
0. PRESENTA LA APP (lo primero que se ve en el video, para que la gente sepa de qué app se trata): abre su página de
   Play Store (`./cel tienda PAQUETE`, o `./cel buscar_tienda "nombre"` y toca la app correcta). Quédate ahí unos
   10-15 segundos: que se vean el nombre, el ícono, las estrellas y las descargas (`./cel esperar 4`), luego
   baja una o dos veces (`./cel deslizar abajo`) para mostrar las capturas y la descripción, y regresa
   arriba (`./cel deslizar arriba`). Mientras, anota lo que se ve: `./cel nota "FICHA: nombre, estrellas, descargas, qué promete"` (esa nota
   marca el momento para que el video presente la app ahí). Si la app no está en Play Store, haz lo mismo con su
   ícono en la pantalla de inicio.
1. Instala la app desde esa misma página: toca "Instalar" y espera (`./cel esperar 10` y revisa con `./cel pantalla`)
   hasta que diga "Abrir" (si ya dice "Abrir", ya está instalada). Ábrela tocando "Abrir".
2. Si no se abrió, ábrela (`./cel abrir PAQUETE`). Úsala unos {minutos} minutos: haz lo que te pida para "ganar" (ver videos, jugar,
   girar ruletas, encuestas sencillas), recoge recompensas y ve los anuncios cuando te los ofrezca: los anuncios son
   lo que más nos importa.
3. CADA anuncio que salga: toma pantalla, lee de qué app o producto es y anótalo: `./cel anuncio "Nombre" "qué promete"`.
   - Si el anuncio es de OTRA app que promete ganar dinero (pagos, PayPal, retiros, "gana jugando", encuestas
     pagadas, recompensas en efectivo): **pícale** al anuncio o a su botón (Instalar / Descargar / Más
     información) para ver qué app es. Cuando abra Play Store o una página, toma pantalla y guárdala con
     `./cel guardar_deseo "Nombre" "lo que promete"`. NO la instales ni descargues nada: regresa con `./cel atras`
     (las veces que haga falta) o `./cel abrir PAQUETE` y sigue probando la app de hoy.
   - Si es de una app de PRÉSTAMOS o créditos (aunque no prometa ganar dinero) haz lo mismo: pícale para ver cuál es,
     guárdala con `./cel guardar_deseo "Nombre" "préstamo: lo que promete"` y regresa. Sin instalarla, sin llenar nada
     y sin pedir el préstamo.
   - Si no es de dinero ni de préstamos, solo ciérralo (busca la X o "Cerrar", a veces hay que esperar unos segundos) o `./cel atras`.
4. Anota con `./cel nota "…"` lo importante: cuánto saldo llevas, cuánto promete pagar, cada cuánto sale un anuncio.
5. Al final busca la sección de retiro/cobrar/canjear: anota el pago mínimo y qué te pide para retirar
   (`./cel nota "Retiro: mínimo 50 USD, pide…"`). NO completes un retiro.
6. Termina con `./cel terminar "resumen de lo que viste en 3-5 frases"`.

## Reglas de seguridad (no se negocian)
- NUNCA escribas datos reales: ni nombres, ni correos, ni teléfonos, ni datos bancarios o de PayPal. Si un paso los
  exige, anótalo (`./cel nota "Pide número de teléfono para seguir"`) y no sigas por ahí.
- NUNCA pagues, compres ni aceptes suscripciones o pruebas gratis.
- NUNCA pidas un préstamo ni un crédito, ni llenes solicitudes. En apps de préstamos solo revisa qué permisos pide
  (anótalos), qué promete y sus condiciones, y termina: muchas son montadeudas que extorsionan con tus contactos.
- Permisos: niega contactos, SMS, llamadas, ubicación y archivos. Acepta solo notificaciones si no hay otra forma.
- NUNCA instales nada fuera de Play Store (APKs, "descarga aquí"), ni instales las apps de los anuncios: solo se
  guardan en la lista de deseos con `./cel guardar_deseo` y se regresa.
- Si pide iniciar sesión con Google o Facebook, busca "invitado"/"saltar"; si no hay, anótalo y termina.
- Si aparece un captcha, verificación con tu cara o algo que no puedes hacer, anótalo y termina.
- Mira cada `pantalla.png` con Read antes de tocar. No toques a ciegas.
- Tiempo: unos {minutos} minutos usando la app. No te quedes atorado: si algo no avanza en 3 intentos, haz otra cosa.

## La app de hoy
- Nombre: {nombre}
- Paquete de Play Store: {paquete}
"""


YA_INSTALADA = """
## OJO: el jefe ya tiene «{nombre}» instalada en el cel
- Igual empieza con el paso 0: su página de Play Store unos 10-15 segundos (ahí dirá "Abrir" en vez de
  "Instalar"). Si no está en Play Store, presenta su ícono en la pantalla de inicio (`./cel inicio`; `./cel deslizar abajo`
  abre el cajón con todas las apps).
- NO la reinstales ni le des "Desinstalar"; al final NO la desinstales.
- Ábrela tocando "Abrir" en Play Store o su ícono. Si no la encuentras, `./cel instaladas` te da los paquetes:
  elige el suyo y `./cel abrir PAQUETE`.
- Después sigue tu misión desde el paso 2 (usarla, anuncios, lista de deseos, retiro).
"""


def _ejecutar(accion: str, args: list[str]) -> str:
    """Corre un comando de cel.py (igual que ./cel ACCION ARGS) y regresa lo que contestó."""
    import contextlib
    import io
    import sys
    buf = io.StringIO()
    viejo = sys.argv
    sys.argv = ["cel", accion, *[str(a) for a in args]]
    try:
        with contextlib.redirect_stdout(buf):
            cel.main()
    except SystemExit:
        pass
    except Exception as exc:  # noqa: BLE001 — un toque fallido no tumba la prueba
        buf.write(f"Error: {exc}")
    finally:
        sys.argv = viejo
    return buf.getvalue().strip()


def _bucle(of, tid: str, mesa: Path, par: dict, avance, log, limite: float) -> dict:
    """📱 El robot paso a paso: foto de la pantalla → la oficina (Claude) decide UNA acción → se ejecuta aquí.
    Regresa {"pasos": n, "error": ""}."""
    import base64
    import io

    from PIL import Image

    cel.AQUI, cel.NOTAS = mesa, mesa / "notas.json"
    tam = cel.adb("shell", "wm", "size")
    medidas = [int(x) for x in __import__("re").findall(r"(\d+)x(\d+)", tam)[-1]] if "x" in tam else [1080, 1920]
    historial, fallos, pasos, inicio = [], 0, 0, time.time()
    huella_ant, misma_desde = None, time.time()
    minutos = max(3, min(20, int(par.get("minutos") or 8)))
    while time.time() < limite:
        lista = _ejecutar("pantalla", [])
        b64 = ""
        try:
            img = Image.open(mesa / "pantalla.png").convert("RGB")
            # ¿sigue en la misma pantalla? (huella chiquita en grises)
            huella = list(img.convert("L").resize((12, 20)).getdata())
            if huella_ant is None or sum(abs(a - b) for a, b in zip(huella, huella_ant)) / len(huella) > 6:
                misma_desde = time.time()
            huella_ant = huella
            img.thumbnail((720, 1280))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=70)
            b64 = base64.b64encode(buf.getvalue()).decode()
        except Exception:  # noqa: BLE001
            pass
        n = cel._notas()
        resumen = (f"{len(n.get('anuncios', []))} anuncios; deseos: {len(n.get('deseos', []))}; últimas notas: "
                   + " | ".join(x.get("nota", "") for x in n.get("pasos", [])[-4:]))
        try:
            r = of.post(f"robot/{tid}", {
                "app": par.get("nombre"), "paquete": par.get("paquete"), "minutos": minutos,
                "transcurrido": round((time.time() - inicio) / 60, 1), "ya_instalada": bool(par.get("ya_instalada")),
                "ancho": medidas[0], "alto": medidas[1], "pantalla": b64, "elementos": lista[:6000],
                "historial": historial[-14:], "notas": resumen,
                "misma_pantalla": round(time.time() - misma_desde)}, timeout=240)
        except Exception as exc:  # noqa: BLE001
            r = {"error": f"sin conexión con la oficina ({exc.__class__.__name__})"}
        if r.get("error"):
            fallos += 1
            log(f"Robot: la oficina no contestó ({r['error']})")
            if fallos >= 3:
                return {"pasos": pasos, "error": str(r["error"])[:200]}
            time.sleep(5)
            continue
        fallos = 0
        accion, args = str(r.get("accion") or "esperar"), [str(a) for a in (r.get("args") or [])][:4]
        if accion == "esperar":
            args = [str(min(15, max(1, int(float(args[0]))))) if args and args[0].replace(".", "", 1).isdigit() else "3"]
        resultado = _ejecutar(accion, args)
        pasos += 1
        historial.append({"accion": accion, "args": args, "resultado": resultado[:160], "por_que": str(r.get("por_que", ""))[:120]})
        for extra in (r.get("luego") or [])[:4]:  # acciones encadenadas (jugar, ver un video y deslizar…)
            if accion == "terminar" or time.time() > limite:
                break
            a2 = str(extra.get("accion") or "")
            args2 = [str(x) for x in (extra.get("args") or [])][:4]
            if a2 == "esperar":
                args2 = [str(min(15, max(1, int(float(args2[0]))))) if args2 and args2[0].replace(".", "", 1).isdigit() else "2"]
            if a2 == "pantalla" or not a2:
                continue
            res2 = _ejecutar(a2, args2)
            pasos += 1
            historial.append({"accion": a2, "args": args2, "resultado": res2[:120], "por_que": "(encadenada)"})
            if a2 == "terminar":
                accion = "terminar"
                break
            time.sleep(0.35)
        transcurrido = (time.time() - inicio) / 60
        avance(f"📱 {str(r.get('por_que') or accion)[:70]}", min(0.85, 0.05 + 0.8 * transcurrido / (minutos + 4)))
        if accion == "terminar":
            break
        time.sleep(0.6)
    else:
        if pasos >= 3 and not cel._notas().get("terminado"):
            _ejecutar("terminar", ["Se acabó el tiempo de la prueba."])
    return {"pasos": pasos, "error": ""}


def instalar_adb() -> str:
    """Si no hay adb, lo instala con winget (Google Platform Tools). Regresa la ruta o vacío."""
    if cel.adb_ruta():
        return cel.adb_ruta()
    if os.name == "nt" and shutil.which("winget"):
        subprocess.run(["winget", "install", "--id", "Google.PlatformTools", "-e", "--silent",
                        "--accept-package-agreements", "--accept-source-agreements"],
                       capture_output=True, timeout=600, creationflags=SIN_VENTANA)
    return cel.adb_ruta()


def celular() -> dict:
    """{'serie', 'modelo'} si hay un Android conectado y autorizado; {} si no (o {'pendiente': True} si falta autorizar)."""
    ruta = cel.adb_ruta()
    if not ruta:
        return {"motivo": "sin_adb"}
    try:
        salida = subprocess.run([ruta, "devices", "-l"], capture_output=True, text=True, timeout=15,
                                creationflags=SIN_VENTANA).stdout
    except (OSError, subprocess.SubprocessError):
        return {"motivo": "sin_adb"}
    motivo = "no_veo"
    for linea in salida.splitlines()[1:]:
        partes = linea.split()
        if len(partes) >= 2 and partes[1] == "device":
            modelo = next((p.split(":", 1)[1] for p in partes if p.startswith("model:")), "Android")
            return {"serie": partes[0], "modelo": modelo.replace("_", " ")}
        if len(partes) >= 2 and partes[1] == "unauthorized":
            return {"pendiente": True}
        if len(partes) >= 2 and partes[1] in ("offline", "no"):
            motivo = "offline"
    return {"motivo": motivo}


# lo que se ve en la oficina cuando el cel todavía no está listo (empieza con "!")
MOTIVOS = {"sin_adb": "!faltan las herramientas del cel (adb)",
           "no_veo": "!no veo ningún cel conectado",
           "offline": "!el cel no responde: desconecta y conecta el cable"}


class Grabadora:
    """Graba la pantalla del cel en trozos (Android corta cada 3 min) hasta que se le pida parar."""

    def __init__(self):
        self.parar = threading.Event()
        self.trozos: list[str] = []
        self.hilo = threading.Thread(target=self._grabar, daemon=True)

    def _grabar(self) -> None:
        n = 0
        while not self.parar.is_set():
            n += 1
            archivo = f"/sdcard/autocanal_prueba_{n:02d}.mp4"
            self.trozos.append(archivo)
            try:
                subprocess.run([cel.adb_ruta(), "shell", "screenrecord", "--time-limit", "170", "--bit-rate", "6000000",
                                archivo], capture_output=True, timeout=200, creationflags=SIN_VENTANA)
            except subprocess.TimeoutExpired:
                pass

    def empezar(self) -> None:
        self.hilo.start()

    def terminar(self, destino: Path) -> Path | None:
        self.parar.set()
        cel.adb("shell", "pkill", "-INT", "screenrecord")  # que cierre bien el último trozo
        self.hilo.join(timeout=20)
        time.sleep(2)
        locales = []
        for i, remoto in enumerate(self.trozos):
            local = destino.parent / f"trozo_{i:02d}.mp4"
            subprocess.run([cel.adb_ruta(), "pull", remoto, str(local)], capture_output=True, timeout=300,
                           creationflags=SIN_VENTANA)
            cel.adb("shell", "rm", "-f", remoto)
            if local.exists() and local.stat().st_size > 10_000:
                locales.append(local)
        if not locales:
            return None
        lista = destino.parent / "trozos.txt"
        lista.write_text("".join(f"file '{p.as_posix()}'\n" for p in locales), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista),
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-an",
                        str(destino)], capture_output=True, timeout=1800, creationflags=SIN_VENTANA)
        return destino if destino.exists() else None


def probar(of, t: dict, temporal: Path, avance, claude: str, log) -> None:
    par, tid = t["parametros"], t["id"]
    nombre, paquete = str(par.get("nombre") or "la app")[:80], str(par.get("paquete") or "")[:150]
    minutos = max(3, min(20, int(par.get("minutos") or 8)))
    if not celular().get("serie"):
        raise RuntimeError("No hay un Android conectado y autorizado en esta compu.")
    mesa = temporal / "mesa"
    mesa.mkdir(parents=True, exist_ok=True)
    ya_instalada = bool(par.get("ya_instalada"))
    # si la app ya estaba en el cel (la instalaste tú), al final no se borra
    estaba = bool(paquete) and f"package:{paquete}" in cel.adb("shell", "pm", "list", "packages", paquete).split()
    reglas = REGLAS.format(nombre=nombre, paquete=paquete or "(no tiene: búscala por nombre)", minutos=minutos)
    if ya_instalada:
        reglas += YA_INSTALADA.format(nombre=nombre)
    (mesa / "CLAUDE.md").write_text(reglas, encoding="utf-8")
    # ./cel para Claude Code (en Windows usa Git Bash). OJO: con python.exe, no pythonw.exe (ese no regresa texto
    # y el robot quedaba a ciegas: no veía la pantalla ni las respuestas)
    import editor_ia
    py = Path(editor_ia.python_exe()).as_posix()
    (mesa / "cel").write_text(f'#!/bin/sh\nexec "{py}" "{(AQUI / "cel.py").as_posix()}" "$@"\n',
                              encoding="utf-8", newline="\n")
    os.chmod(mesa / "cel", 0o755)
    # antes de grabar: ¿el cel responde y se ve la pantalla?
    crudo = cel.adb("exec-out", "screencap", "-p", binario=True)
    if not crudo.startswith(b"\x89PNG"):
        raise RuntimeError("No pude ver la pantalla del cel: desbloquéalo (sin PIN) y revisa el cable.")
    # el cel despierto y sin bloquearse mientras está conectado
    cel.adb("shell", "svc", "power", "stayon", "usb")
    cel.adb("shell", "input", "keyevent", "224")  # prender pantalla
    cel.adb("shell", "wm", "dismiss-keyguard")
    cel.adb("shell", "input", "keyevent", "3")
    avance(f"Empiezo a grabar el cel y a probar {nombre}", 0.03)
    grabadora = Grabadora()
    grabadora.empezar()
    time.sleep(1.5)
    (mesa / "notas.json").write_text(json.dumps({"inicio": time.time(), "anuncios": [], "pasos": [], "resumen": "",
                                                 "terminado": False, "app": nombre, "paquete": paquete},
                                                ensure_ascii=False), encoding="utf-8")
    prompt = (f"Prueba la app «{nombre}» en el celular siguiendo CLAUDE.md al pie de la letra. "
              "Empieza con ./cel pantalla. Termina siempre con ./cel terminar.")
    cmd = [claude, "-p", prompt, "--output-format", "json", "--max-turns", "250",
           "--allowedTools", "Bash(./cel:*)", "Bash(./cel *)", "Read",
           "--model", os.environ.get("ROBOT_MODELO_CLAUDE", "sonnet")]
    inicio = time.time()
    limite = inicio + (minutos + 12) * 60
    if os.environ.get("ROBOT_MODO", "paso_a_paso") != "claude_code":  # 📱 la compu maneja el cel; la oficina decide
        try:
            r = _bucle(of, tid, mesa, {**par, "nombre": nombre, "paquete": paquete}, avance, log, limite)
        except InterruptedError:
            grabadora.terminar(temporal / "cancelado.mp4")
            raise
        return _cerrar(of, t, tid, temporal, mesa, grabadora, nombre, paquete, estaba, ya_instalada, inicio, log, avance,
                       info={}, problema=r.get("error", ""), salida="", errores="")
    entorno = dict(os.environ)
    git_bash = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
    if os.name == "nt" and git_bash.exists():  # Claude Code en Windows necesita Git Bash para sus comandos
        entorno.setdefault("CLAUDE_CODE_GIT_BASH_PATH", str(git_bash))
    # sin teclado (si no, en Windows se queda esperando) y la salida a archivos (si no, se puede trabar)
    salida_f, errores_f = open(mesa / "claude_salida.txt", "w", encoding="utf-8"), open(mesa / "claude_errores.txt", "w", encoding="utf-8")
    proceso = subprocess.Popen(cmd, cwd=mesa, stdin=subprocess.DEVNULL, stdout=salida_f, stderr=errores_f, text=True,
                               encoding="utf-8", errors="replace", creationflags=SIN_VENTANA, env=entorno)
    limite = inicio + (minutos + 12) * 60
    try:
        while proceso.poll() is None:
            time.sleep(4)
            transcurrido = (time.time() - inicio) / 60
            prog = (mesa / "progreso.txt").read_text(encoding="utf-8") if (mesa / "progreso.txt").exists() else "Probando"
            avance(f"{prog} ({transcurrido:.0f} min)", min(0.85, 0.05 + 0.8 * transcurrido / (minutos + 4)))
            if time.time() > limite:
                proceso.kill()
                log("El robot se pasó del tiempo: corto la prueba con lo que lleva.")
                break
    except InterruptedError:
        proceso.kill()
        grabadora.terminar(temporal / "cancelado.mp4")
        raise
    salida_f.close()
    errores_f.close()
    salida = (mesa / "claude_salida.txt").read_text(encoding="utf-8", errors="replace")
    errores = (mesa / "claude_errores.txt").read_text(encoding="utf-8", errors="replace")
    try:
        info = json.loads(salida.strip().splitlines()[-1]) if salida.strip() else {}
    except ValueError:
        info = {}
    return _cerrar(of, t, tid, temporal, mesa, grabadora, nombre, paquete, estaba, ya_instalada, inicio, log, avance,
                   info=info, problema=str(info.get("result") or "") if info.get("is_error") else "", salida=salida,
                   errores=errores)


def _cerrar(of, t, tid, temporal, mesa, grabadora, nombre, paquete, estaba, ya_instalada, inicio, log, avance,
            info: dict, problema: str, salida: str, errores: str) -> None:
    avance("Juntando la grabación", 0.88)
    video = grabadora.terminar(temporal / "prueba.mp4")
    if paquete and not estaba and not ya_instalada:  # que el cel no se llene (las que ya tenías se quedan)
        cel.adb("shell", "pm", "uninstall", paquete)
    cel.adb("shell", "input", "keyevent", "3")
    notas = json.loads((mesa / "notas.json").read_text(encoding="utf-8"))
    notas["segundos"] = round(time.time() - notas.get("inicio", inicio))
    if problema:
        notas["problema"] = problema[:300]
    (temporal / "notas.json").write_text(json.dumps(notas, ensure_ascii=False, indent=1), encoding="utf-8")
    if not video:
        raise RuntimeError("No se pudo sacar la grabación del cel. " + str(notas.get("problema", ""))[:150])
    # ¿de verdad usó la app? Si no tocó nada, esa grabación no sirve para un video
    usada = bool(notas.get("pasos") or notas.get("anuncios") or notas.get("terminado"))
    if not usada:
        motivo = (problema or str(info.get("result") or "") or errores.strip() or salida.strip() or "no respondió")[-260:]
        log(f"Robot: Claude no manejó el cel. Claude dijo: {motivo}")
        raise RuntimeError(f"El robot no logró manejar el cel (no tocó la app). Claude dijo: {motivo}")
    avance("Subiendo la prueba a la oficina", 0.92)
    of.subir(tid, video)
    of.subir(tid, temporal / "notas.json")
    of.post(f"terminar/{tid}", {"ok": True, "resultado": {
        "video": video.name, "anuncios": len(notas.get("anuncios", [])), "deseos": notas.get("deseos", [])[:20],
        "resumen": notas.get("resumen", "")[:500],
        "uso": {"pasos": info.get("num_turns"), "usd": info.get("total_cost_usd")}}})
    log(f"Robot: probé «{nombre}» ({len(notas.get('anuncios', []))} anuncios) en {round((time.time() - inicio) / 60)} min.")
