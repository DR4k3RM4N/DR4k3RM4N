"""Modo demo de la oficina: simula Play Store, Claude y la publicación (sin APIs ni costos).

La edición de video sí es real (ffmpeg), con voz en silencio.
"""
from __future__ import annotations

import json
import os
import random
import re
import time
from pathlib import Path

from . import buscador, claude, config, playstore

APPS = [
    ("com.demo.cashgato", "Cash Gato: Gana Jugando", (255, 170, 40)),
    ("com.demo.monedasfelices", "Monedas Felices", (80, 200, 120)),
    ("com.demo.pagaya", "PagaYa Encuestas", (90, 140, 255)),
    ("com.demo.caminaygana", "Camina y Gana MX", (240, 90, 120)),
    ("com.demo.ruedapro", "Rueda de la Fortuna Pro", (180, 100, 240)),
    ("com.demo.tikcash", "VideoCash: Gana Viendo", (40, 200, 220)),
    ("com.demo.bloquesoro", "Bloques de Oro", (230, 200, 60)),
]
ANGULOS = ["Probé {t} 7 días: ¿cuánto me pagó?", "{t}: la verdad del pago mínimo",
           "¿{t} paga o es pérdida de tiempo?", "Le pedí el retiro a {t} y pasó esto"]
RAZONES = ["Subió al top de descargas esta semana y las reseñas de 1★ dicen que no paga.",
           "Promete 500 pesos al día; el desarrollador no tiene sitio web.",
           "Mucha gente la está buscando y nadie en YouTube la ha analizado.",
           "Pago mínimo de 50 USD y muchos anuncios: buena para un video de prueba."]


def _pausa(a=3.0, b=6.0):
    time.sleep(random.uniform(a, b))


def _datos(app_id: str):
    for a in APPS:
        if a[0] == app_id:
            return a
    return (app_id, app_id.split(".")[-1].title(), (200, 120, 60))


def ideas(cuantas: int = 5, guia: str = "", pedido: str = "") -> list[dict]:
    _pausa(4, 7)
    if pedido and not re.search(r"\bapps?\b|paga|dinero|estafa|tarjeta|card|cash|pr[eé]stamo|cobr|recomiend", pedido, re.I):
        # tema libre (ej. "hazme un video de Marvel Rivals"): ideas con varios enfoques
        tema = re.sub(r"^(hazme|haz|quiero|un|una|video|de|del|sobre|\s)+", "", pedido, flags=re.I).strip() or pedido
        tema = tema[:1].upper() + tema[1:]
        slug = re.sub(r"[^a-z0-9]+", "-", tema.lower()).strip("-")[:24]
        enfoques = [("top", f"Los 5 secretos de {tema} que nadie te dice"), ("guia", f"Guía de {tema} para principiantes"),
                    ("noticias", f"Todo lo nuevo de {tema} este mes"), ("opinion", f"¿{tema} vale la pena en 2026?")]
        return [{"app_id": f"tema:{slug}-{k}", "titulo": tema, "angulo": t, "tema": tema, "formato": f,
                 "inspiracion": {"titulo": f"Nadie te dice esto de {tema} (demo)", "url": "https://www.youtube.com/",
                                 "multiplicador": 23.5} if k == 0 else None,
                 "por_que": "💡 Es de lo que más busca la gente ahora (demo).", "potencial_vistas": "alto" if k < 2 else "medio",
                 "personalizada": True, "idea_jefe": pedido} for k, (f, t) in enumerate(enfoques[:cuantas])]
    if pedido and ("video" in pedido.lower() or "?" in pedido or "por qu" in pedido.lower()):
        app_id, titulo, _ = random.choice(APPS)
        return [{"app_id": app_id, "titulo": titulo, "angulo": f"Tu idea: {pedido}", "por_que": f"💡 Idea tuya: {pedido}",
                 "potencial_vistas": "alto", "personalizada": True, "idea_jefe": pedido}]
    hechas = set(buscador.historial())
    pool = [a for a in APPS if a[0] not in hechas] or APPS
    salida = []
    for app_id, titulo, _ in random.sample(pool, min(cuantas, len(pool))):
        salida.append({"app_id": app_id, "titulo": titulo, "por_que": random.choice(RAZONES),
                       "angulo": random.choice(ANGULOS).format(t=titulo),
                       "potencial_vistas": random.choice(["alto", "alto", "medio", "bajo"])})
    return salida


def ficha(app_id: str) -> dict:
    _, titulo, _ = _datos(app_id)
    return {"appId": app_id, "title": titulo, "summary": "¡Gana dinero real todos los días!",
            "developer": "Lucky Fun Studio", "installs": "1,000,000+", "score": 4.2,
            "developerWebsite": None, "screenshots": ["1", "2", "3"], "icon": "x", "headerImage": None}


def resenas(app_id: str) -> list[dict]:
    return [
        {"usuario": "Laura M.", "estrellas": 1, "fecha": "2026-10-21", "likes": 312, "respuesta_dev": "",
         "texto": "Llegué a los 50 dólares y al querer retirar me pidió ver 200 anuncios más. Nunca pagó."},
        {"usuario": "Jorge R.", "estrellas": 1, "fecha": "2026-10-18", "likes": 128, "respuesta_dev": "",
         "texto": "Al principio subes rápido y luego te dan centavos. Pura publicidad."},
        {"usuario": "Ana P.", "estrellas": 5, "fecha": "2026-10-02", "likes": 3, "respuesta_dev": "",
         "texto": "Muy divertida, todavía no retiro pero se ve bien."},
    ]


def descargar_imagenes(datos: dict, carpeta: Path, max_capturas: int = 8) -> dict:
    from PIL import Image, ImageDraw

    from . import graficos

    _, titulo, color = _datos(datos["appId"])
    img = carpeta / "img"
    img.mkdir(parents=True, exist_ok=True)
    icono = Image.new("RGB", (512, 512), color)
    d = ImageDraw.Draw(icono)
    d.rounded_rectangle([96, 96, 416, 416], 60, fill=(255, 255, 255))
    d.text((150, 170), "$", font=graficos.fuente(220), fill=color)
    icono.save(img / "icono.png")
    caps = []
    textos = ["GANA $500\nAL DÍA", "RETIRA A\nPAYPAL", "¡BONO DE\nBIENVENIDA!"]
    for i, t in enumerate(textos, 1):
        c = Image.new("RGB", (1080, 2340), tuple(max(0, v - 40 * i) for v in color))
        ImageDraw.Draw(c).text((120, 900), t, font=graficos.fuente(140), fill=(255, 255, 255))
        c.save(img / f"captura_{i}.png")
        caps.append(str(img / f"captura_{i}.png"))
    return {"icono": str(img / "icono.png"), "portada": None, "capturas": caps}


COSTO_DEMO = {"ideas": 0.002, "investigar": 0.06, "guion": 0.05, "blog": 0.004}


def _gasto_demo(tarea: str, que: str | None = None) -> None:
    if claude.al_gastar:
        modelo, _ = claude.modelo_de(tarea)
        claude.al_gastar(getattr(claude.contexto, "proyecto", None), getattr(claude.contexto, "etapa", None),
                         modelo, COSTO_DEMO.get(tarea, 0.01) * random.uniform(0.7, 1.3), 0, 0, que or tarea)


def json_estructurado(system, contenido, schema, tarea="guion", effort=None, que=None) -> dict:
    _pausa()
    _gasto_demo(tarea, que)
    props = schema["properties"]
    texto = contenido if isinstance(contenido, str) else json.dumps(contenido[-1], ensure_ascii=False)
    nombre = next((t for _, t, _ in APPS if t in texto), "esta app")
    if "falla_codigo" in props and "recordar" in props:  # chat con el director
        return {"respuesta": "Va, jefe. Revisé todo: ¿Quién MATÓ a… va en el paso de video y la sala está libre (demo).",
                "ordenes": [{"orden": "paola", "motivo": "el jefe preguntó cómo van", "canal": "", "texto": "¿cómo van?"}],
                "recordar": ["A Miguel le gusta que le conteste corto (demo)"], "falla_codigo": ""}
    if "atorado" in props and "guias" in props:  # informe del director
        return {"resumen": "Todo avanza; Quién MATÓ a… lleva buen ritmo (demo).", "atorado": [], "acciones": ["Seguir así"],
                "ordenes": [{"orden": "leccion", "motivo": "los ganchos van largos", "canal": "",
                             "texto": "guionista: el gancho en menos de 15 segundos, con la cifra más fuerte (demo)"}],
                "guias": [{"categoria": "expedientes", "texto": "Gancho en 15 s con la cifra más impactante. Capítulos de máx. 90 s. "
                           "Cierra cada capítulo con una pregunta. (demo)"}]}
    if "rehacer" in props and "aciertos" in props:  # el director revisa un video
        return {"nota": random.randint(6, 9), "aciertos": ["Gancho fuerte en los primeros segundos (demo)"],
                "problemas": ["El capítulo 3 se alarga: corta 20 s (demo)"], "rehacer": False}
    if "fondo" in props and "lado_icono" in props:
        return {"descripcion": "Fondo degradado morado, texto blanco enorme con borde, icono a la derecha y flecha amarilla (demo).",
                "fondo": "degradado", "color_fondo": "#1B1035", "color_fondo_2": "#7B2CBF", "color_texto": "#FFFFFF",
                "color_borde_texto": "#3C096C", "color_acento": "#FFD60A", "posicion_texto": "izquierda", "mayusculas": True,
                "tamano_texto": "enorme", "lado_icono": "derecha", "lado_cara": "ninguno", "elementos": ["flecha", "marco"],
                "palabras_max": 4, "inclinacion_icono": 8, "consejos_texto": "Preguntas cortas y directas."}
    if "tono" in props and "mejoras_seo" in props:
        return {"resumen": "Escribe directo, de tú, con humor y mucha prueba (demo).", "tono": "cercano", "estructura": ["Gancho", "Qué es", "Prueba", "Veredicto"],
                "longitud_palabras": 1100, "como_empieza": "Con una pregunta", "como_cierra": "Con recomendación", "recursos": ["listas", "tablas"],
                "frases_tipicas": ["No te dejes engañar"], "mejoras_seo": ["Poner la palabra clave en el título", "Agregar preguntas frecuentes"]}
    if "palabras_subtitulo" in props:
        return {"descripcion": "Edición rápida, subtítulos amarillos en mayúsculas de 2 palabras al centro, zoom fuerte (demo).",
                "subtitulos": "grande", "mayusculas_subtitulo": True, "palabras_subtitulo": 2, "posicion_subtitulo": "centro",
                "color_subtitulo": "#FFE600", "color_borde_subtitulo": "#000000", "transicion": "corte", "zoom": "fuerte",
                "barra_progreso": False, "karaoke": True, "color_resaltado": "#22C55E",
                "efectos": ["texto_pop", "golpe_zoom", "sello", "sacudida"], "intensidad_motion": "mucho", "consejos": ["Usa memes y b-roll entre explicaciones", "Cámara en mano en las pruebas"]}
    if "anuncios" in props and "momentos" in props:  # Iván ve la grabación de la prueba
        return {"resumen": "Se ve la app pagando centavos por ver videos y muchos anuncios (demo).",
                "como_funciona": "Ver videos y anuncios para juntar monedas.", "promesa": "Hasta $500 al día",
                "pago_minimo": "50 USD", "intento_de_retiro": "Pide ver 30 anuncios más antes de retirar.",
                "anuncios": [{"grabacion": 1, "segundo": 3, "app_anunciada": "Cash Cat Rewards", "parece_de_dinero": True,
                              "es_prestamo": False},
                             {"grabacion": 1, "segundo": 7, "app_anunciada": "Juego de granja", "parece_de_dinero": False,
                              "es_prestamo": False}],
                "momentos": [{"grabacion": 1, "segundo": 1, "que_se_ve": "Saldo de $0.50"},
                             {"grabacion": 1, "segundo": 5, "que_se_ve": "Anuncio que tapa la pantalla"}],
                "senales": ["Pide más anuncios para dejarte retirar"]}
    if "manual" in props and "cambios" in props:  # Paola escribe el manual del canal
        from . import manual
        return {"manual": manual.leer().replace("## Gancho (lo más importante)",
                                                "## Gancho (lo más importante)\n- (demo) Empieza mostrando el dinero en pantalla."),
                "cambios": ["Gancho con el dinero en pantalla (demo)", "Re-gancho cada minuto"]}
    if "puntos" in props and "curiosidades" in props:  # investigar un tema libre
        return {"resumen": "La comunidad está hablando mucho de los cambios de la última temporada (demo).",
                "puntos": [{"titulo": "Nueva temporada", "detalle": "Llegaron personajes y mapas nuevos.", "url": ""},
                           {"titulo": "Los favoritos", "detalle": "Tres personajes dominan las partidas.", "url": ""}],
                "curiosidades": [{"dato": "Tiene más de diez millones de jugadores.", "url": ""}],
                "comentarios": [], "por_verificar": ["Que los datos sean de la temporada actual"]}
    if "escenas" in props and "imagen" in json.dumps(props["escenas"]):  # guion de un tema libre
        tema = texto.split("TEMA:")[1].split("\n")[0].strip() if "TEMA:" in texto else "el tema"
        return {"titulos": [f"{tema}: lo que nadie te dice", f"Así cambió {tema}", f"¿{tema} vale la pena?"],
                "descripcion": "Todo sobre el tema. Más en el blog: {{BLOG_URL}}", "etiquetas": [tema, "gaming"],
                "texto_miniatura": "¡Esto cambió!", "textos_miniatura": ["¡Esto cambió!", "Nadie lo sabe", "Top 5"],
                "sello_miniatura": "TOP 5",
                "escenas": [
                    {"narracion": f"Esto cambió todo en {tema} y casi nadie se dio cuenta.", "visual": "imagen", "indice": 1, "texto": ""},
                    {"narracion": "Número tres: los mapas nuevos son enormes.", "visual": "titulo", "indice": 0, "texto": "Número 3"},
                    {"narracion": "Mira esta imagen, es increíble cómo se ve.", "visual": "imagen", "indice": 2, "texto": "Mapas nuevos"},
                    {"narracion": "Tiene más de diez millones de jugadores.", "visual": "dato", "indice": 0, "texto": "10 millones de jugadores"},
                    {"narracion": "¿Y tú, cuál es tu favorito? Déjamelo en los comentarios.", "visual": "cierre", "indice": 0, "texto": "¿Cuál es tu favorito?"},
                ]}
    if "gancho" in props and "tomas" in props:  # 🌮 plan de visita (demo)
        return {"formato": "(Demo) Probé lo más pedido", "gancho": "¿Las mejores jaibas de Tampico? Vamos a ver",
                "guion": [{"momento": "Gancho", "se_ve": "La jaiba abierta en cámara lenta", "se_dice": "¿Las mejores jaibas de Tampico?", "texto_pantalla": "¿LAS MEJORES?"},
                          {"momento": "Cierre", "se_ve": "Fachada y dron de la calle", "se_dice": "Aquí te dejo dónde está", "texto_pantalla": "📍 Tampico"}],
                "tomas": [{"toma": "Platillo llegando a la mesa", "equipo": "gimbal", "como": "Sigue al mesero", "segundos": 5},
                          {"toma": "Calle desde arriba", "equipo": "dron", "como": "Subida lenta", "segundos": 4}],
                "preguntas_al_dueno": ["¿Cuál es el platillo más pedido?", "¿Desde cuándo abrieron?"],
                "textos": {"facebook": "(demo) texto FB", "instagram": "(demo) texto IG #Tampico", "tiktok": "(demo) #Tampiqueando"},
                "llevar": ["gimbal", "micrófono", "dron"]}
    if "lugares" in props and list(props) == ["lugares"]:  # 🚁 dron (demo)
        return {"lugares": [{"lugar": "(Demo) Laguna del Carpintero", "zona": "Tampico", "por_que": "ejemplo", "toma": "Órbita al atardecer",
                             "mejor_hora": "Atardecer", "precaucion": "Gente en el malecón", "fuente": ""}]}
    if "formatos" in props and "lo_que_ya_hay" in props:  # 🧪 formatos (demo)
        return {"lo_que_ya_hay": "(Demo) Reseñas en mesa.", "recomendado": 0, "formatos": [
            {"nombre": "(Demo) Un día con $200", "descripcion": "ejemplo", "por_que_funciona": "ejemplo", "como_se_graba": "ejemplo",
             "ejemplo_gancho": "Tengo 200 pesos…", "serie": "Semanal"}]}
    if "para_el_jefe" in props:  # 💬 Chuy responde (demo)
        return {"respuesta": "(demo) ¡Gracias por contestar! Miguel le confirma el día.", "estado": "interesado",
                "para_el_jefe": "(demo) Le interesa", "fecha_propuesta": ""}
    if list(props) == ["ideas"] and "red" in json.dumps(props):  # ♻️ remarketing (demo)
        return {"ideas": [{"idea": "(Demo) Top 3 del mes", "red": "Instagram", "como": "Carrusel"}]}
    if "veo" in props and "accion" in props:  # 📱 robot paso a paso (demo)
        todo = contenido if isinstance(contenido, str) else " ".join(c.get("text", "") for c in contenido if isinstance(c, dict))
        n = todo.split("ÚLTIMAS ACCIONES")[-1].split("BOTONES Y TEXTOS")[0].count("\n- ")
        pasos = [("tienda", ["com.demo.app"]), ("nota", ["FICHA: Demo, 4.1 estrellas, 1M descargas"]),
                 ("tocar_texto", ["Instalar"]), ("esperar", ["2"]), ("tocar", ["0"]),
                 ("anuncio", ["Cash Cat", "gana dinero"]), ("terminar", ["Prueba demo terminada."])]
        a, args = pasos[min(n, len(pasos) - 1)]
        luego = [{"accion": "esperar", "args": ["1"]}, {"accion": "deslizar", "args": ["abajo"]}] if a == "tocar" else []
        return {"veo": "(demo) pantalla", "por_que": f"(demo) paso {n + 1}: {a}", "accion": a, "args": args, "luego": luego}
    if "para_nuestro_canal" in props:  # 🎬 analizar un video
        return {"resumen": "(Demo) Un creador prueba una app que promete pagar y muestra que paga centavos.",
                "estructura": [{"tiempo": "0:00", "que_pasa": "Gancho: promesa contra realidad"},
                               {"tiempo": "0:20", "que_pasa": "Prueba en vivo"}],
                "gancho": "(Demo) Abre con la cifra que promete la app.", "por_que_funciona": ["(Demo) Cumple rápido lo que promete"],
                "visual": "(Demo) Textos grandes y cortes cada 3 s.", "empaque": "(Demo) Cifra concreta en la miniatura.",
                "para_nuestro_canal": ["(Demo) Abrir con la cifra en pantalla"], "respuesta": "(Demo) Usa promesa contra realidad."}
    if list(props) == ["descripcion"]:  # 🪪 descripción del canal
        return {"descripcion": "(Demo) Aquí pruebo apps que prometen pagar y te digo si pagan o son estafa. "
                               "Suscríbete para no perder tu tiempo. #Apps #GanarDinero"}
    if "paquetes" in props and "conceptos" in props:  # 🎁 empaque
        return {"conceptos": [f"Concepto {k} (demo)" for k in range(1, 11)],
                "paquetes": [{"titulo": f"{nombre}: lo probé 7 días y esto pasó", "texto_miniatura": "ME PAGÓ $3",
                              "sello": "CUIDADO", "escena_miniatura": "cara de sorpresa con el saldo", "angulo": "prueba_cifra",
                              "por_que": "Cifra concreta que el video muestra en los primeros 20 s (demo)", "puntaje": 8},
                             {"titulo": f"No descargues {nombre} sin ver esto", "texto_miniatura": "TE ROBA TIEMPO",
                              "sello": "NO PAGA", "escena_miniatura": "personaje enojado", "angulo": "emocion",
                              "por_que": "Advertencia con emoción (demo)", "puntaje": 7},
                             {"titulo": f"{nombre} promete $500… y paga centavos", "texto_miniatura": "$500 vs $0.03",
                              "sello": "¿PAGA?", "escena_miniatura": "contraste de cifras", "angulo": "contraste",
                              "por_que": "Promesa contra realidad (demo)", "puntaje": 7}]}
    if "plan" in props:  # Edu: motion graphics por escena
        return {"plan": [
            {"escena": 1, "efectos": [{"tipo": "contador", "palabra": "quinientos", "texto": "$500", "sonido": True},
                                      {"tipo": "golpe_zoom", "palabra": "cierto", "texto": "", "sonido": True}]},
            {"escena": 2, "efectos": [{"tipo": "cintillo", "palabra": "monedas", "texto": "Monedas por todos lados", "sonido": True}]},
            {"escena": 3, "efectos": [{"tipo": "marco_alerta", "palabra": "usuarios", "texto": "", "sonido": True},
                                      {"tipo": "texto_pop", "palabra": "mira", "texto": "¡MIRA ESTO!", "sonido": True}]},
            {"escena": 4, "efectos": [{"tipo": "sacudida", "palabra": "cincuenta", "texto": "", "sonido": True},
                                      {"tipo": "flash", "palabra": "mínimo", "texto": "", "sonido": True}]},
            {"escena": 5, "efectos": [{"tipo": "sello", "palabra": "veredicto", "texto": "NO PAGA", "sonido": True}]},
        ]}
    if "opcion" in props:
        return {"opcion": random.randint(1, 3), "razon": "Se parece más a tus referencias (demo)."}
    if "acciones" in props:
        if re.search(r"publica", texto, re.I):  # demo: publicar desde el chat
            return {"respuesta": "Va, los mando a publicar.", "acciones": [{"tipo": "publicar", "numero": 0, "texto": "",
                    "agente": "", "canal": ""}]}
        if re.search(r"deja de|no vuelvas|nunca|siempre", texto, re.I):  # demo: una corrección para Gabi
            return {"respuesta": "¡Entendido, jefe!", "acciones": [{"tipo": "corregir", "numero": 0, "agente": "guionista",
                    "canal": "", "texto": "Nunca empieces el guion con un saludo; arranca con el gancho (demo)."}]}
        return {"respuesta": "¡Va, jefe! (modo demo: aquí te contestaría Haiku)", "acciones": []}
    if "veredicto" in props:
        return {"veredicto": random.choice(["senales_de_alerta", "estafa_comprobada", "paga_pero_no_vale_la_pena"]),
                "resumen": "Muchas quejas de que no paga al llegar al mínimo.", "que_promete": "500 pesos al día",
                "como_dice_que_paga": "PayPal", "pago_minimo": "50 USD",
                "senales": [{"senal": "Pago mínimo inalcanzable", "evidencia": "50 USD; usuarios reportan centavos por día",
                             "fuente": "resenas", "gravedad": "alta"},
                            {"senal": "Desarrollador sin sitio web", "evidencia": "Ficha sin web ni dirección",
                             "fuente": "playstore", "gravedad": "media"}],
                "resenas_destacadas": [0, 1], "capturas": [{"indice": 1, "muestra": "pantalla de inicio"}],
                "pendiente_de_probar": ["Intentar retirar", "Contar anuncios en 10 minutos"],
                "alternativas_reales": ["Encuestas con pago mínimo bajo"]}
    if "escenas" in props:
        cambio = "INDICACIONES DEL JEFE" in texto
        return {"titulos": [f"¿{nombre} paga? Lo probé", f"{nombre}: la verdad", f"No descargues {nombre} sin ver esto"],
                "descripcion": "Análisis completo en el blog: {{BLOG_URL}}", "etiquetas": ["apps", "ganar dinero"],
                "texto_miniatura": "¿Te paga?" if not cambio else "¡No paga!",
                "textos_miniatura": ["¿Te paga?", "Lo probé 7 días", "¡Cuidado con esta app!"],
                "sello_miniatura": "CUIDADO" if not cambio else "NO PAGA",
                "escenas": [
                    {"narracion": f"{nombre} promete quinientos pesos al día. ¿Será cierto?", "visual": "titulo", "indice": 0, "texto": "¿500 al día?"},
                    ({"narracion": "La instalé y mira: saldo de cincuenta centavos.", "visual": "grabacion", "indice": 1, "texto": "", "desde": 1}
                     if "CLIPS DEL CREADOR: [" in texto else
                     {"narracion": "Así se ve por dentro: monedas y premios por todos lados.", "visual": "captura", "indice": 1, "texto": ""}),
                    {"narracion": "Pero mira lo que dicen los usuarios.", "visual": "resena", "indice": 0, "texto": ""},
                    {"narracion": "El pago mínimo es de cincuenta dólares.", "visual": "dato", "indice": 0, "texto": "Pago mínimo: 50 USD"},
                    {"narracion": "Mi veredicto: no pierdas tu tiempo.", "visual": "veredicto", "indice": 0, "texto": "No pierdas tu tiempo"},
                ]}
    return {"titulo": f"¿{nombre} paga o es estafa? Análisis 2026", "slug": "analisis", "meta_descripcion": "Probamos la app.",
            "extracto": "Probamos la app.", "html": "<p>{{video}}</p><h2>Qué es</h2><p>{{captura_1}}</p>",
            "etiquetas": ["apps"], "alt_capturas": ["inicio"], "palabra_clave": f"{nombre} paga o es estafa",
            "palabras_secundarias": [f"{nombre} opiniones", f"{nombre} pago mínimo"], "enlaces_internos": []}


def investigar_web(system, pregunta, tarea="investigar", max_busquedas=5):
    _pausa(5, 8)
    _gasto_demo("investigar", "búsqueda web")
    return "Usuarios en foros reportan que no paga.", [{"titulo": "Reddit: ¿alguien cobró?", "url": "https://reddit.com/r/ejemplo"}]


def publicar(app_id: str, titulo_n: int = 1, privacidad: str | None = None) -> dict:
    from . import buscador as b

    _pausa(4, 6)
    pedida = privacidad or "private"
    # DEMO_YT_PRIVADO=1 simula a YouTube dejando el video en privado (app de Google sin auditar)
    real = "private" if os.environ.get("DEMO_YT_PRIVADO") == "1" else pedida
    if os.environ.get("DEMO_BLOG_FALLA") == "1":
        pub = {"blog": None, "blog_error": "WordPress 401: no tienes permisos (demo)",
               "youtube": f"https://youtu.be/demo-{app_id.split('.')[-1]}", "demo": True}
    else:
        pub = {"blog": {"id": 1, "link": f"https://tublog.com/{app_id.split('.')[-1]}", "estado": "draft"},
               "youtube": f"https://youtu.be/demo-{app_id.split('.')[-1]}", "video_en_blog": True, "demo": True}
    pub.update(privacidad_pedida=pedida, privacidad=real)
    from . import agenda
    if pedida == "public" and agenda.reglas()["activa"]:  # 📅 también en demo: el horario que le toca
        t = agenda.siguiente(app_id, agenda.tipo_de(app_id))
        pub.update(programado=agenda.texto(t), programado_utc=t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                   tipo_video=agenda.tipo_de(app_id), titulo=app_id.split(".")[-1], privacidad="private")
    (config.SALIDA / app_id / "publicado.json").write_text(json.dumps(pub, indent=2), encoding="utf-8")
    b.marcar_hecha(app_id)
    return pub


def publicar_blog(app_id: str) -> dict:
    _pausa(2, 3)
    pub = json.loads((config.SALIDA / app_id / "publicado.json").read_text(encoding="utf-8"))
    pub.update(blog={"id": 1, "link": f"https://tublog.com/{app_id.split('.')[-1]}", "estado": "draft"}, video_en_blog=True)
    pub.pop("blog_error", None)
    (config.SALIDA / app_id / "publicado.json").write_text(json.dumps(pub, indent=2), encoding="utf-8")
    return pub


def recolectar_tema(app_id: str, carpeta: Path, origen: dict) -> dict:
    """Demo: imágenes inventadas del tema (sin internet)."""
    from PIL import Image, ImageDraw

    from . import graficos, playstore as ps

    tema = origen.get("tema") or origen.get("nombre") or "Tema"
    img = carpeta / "img"
    img.mkdir(parents=True, exist_ok=True)
    caps = []
    for i, color in enumerate([(120, 40, 160), (30, 90, 170), (170, 60, 40), (30, 130, 90)], 1):
        im = Image.new("RGB", (1600, 900), color)
        ImageDraw.Draw(im).text((120, 360), f"{tema.upper()}\nIMAGEN {i}", font=graficos.fuente(110), fill=(255, 255, 255))
        im.save(img / f"captura_{i}.jpg")
        caps.append(str(img / f"captura_{i}.jpg"))
    Image.open(caps[0]).crop((350, 0, 1250, 900)).resize((512, 512)).save(img / "icono.png")
    ficha = {"appId": app_id, "title": tema, "tema": True, "angulo": origen.get("angulo", ""), "formato": origen.get("formato", ""),
             "summary": origen.get("angulo", ""), "developer": "", "installs": "", "score": None, "screenshots": caps}
    imagenes = {"icono": str(img / "icono.png"), "portada": None, "capturas": caps}
    ps.guardar(carpeta, "ficha.json", ficha)
    ps.guardar(carpeta, "resenas.json", [])
    ps.guardar(carpeta, "imagenes.json", imagenes)
    return {"ficha": ficha, "resenas": [], "imagenes": imagenes}


def encontrar_app(nombre: str, hechas=None) -> dict:
    app_id, titulo, _ = next((a for a in APPS if nombre.lower()[:4] in a[1].lower()), random.choice(APPS))
    return {"app_id": app_id, "titulo": titulo}


def activar() -> None:
    import canal

    from . import temas
    temas.recolectar = recolectar_tema

    from . import expedientes  # 🕵️ los expedientes de la demo van en otra carpeta
    expedientes.CARPETA = config.BASE / "expedientes_demo"
    expedientes.AJUSTES = expedientes.CARPETA / "ajustes.json"

    from . import analitica
    analitica.DEMO = True
    analitica.ARCHIVO = config.ESTILO_DIR / "analitica_demo.json"
    os.environ["VOZ_MOTOR"] = "silencio"
    os.environ["AUTOCANAL_DEMO"] = "1"
    config.HISTORIAL = config.BASE / "historial_demo.json"
    buscador.ideas = ideas
    buscador.encontrar_app = encontrar_app
    playstore.ficha, playstore.resenas, playstore.descargar_imagenes = ficha, resenas, descargar_imagenes
    claude.json_estructurado, claude.investigar_web = json_estructurado, investigar_web
    canal.publicar = publicar
    canal.publicar_blog = publicar_blog
