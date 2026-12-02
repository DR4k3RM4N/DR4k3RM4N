# Instrucciones para Claude (léelas siempre)

Trabajas con **Miguel** (GitHub DR4k3RM4N), de México. Tiene el canal de YouTube **"Apps que sí pagan"** y el blog
**appsquesipagan.com**. Este repo tiene su "oficina" de agentes de IA que hace los videos sola (`autocanal/`).
Ahora quiere una **segunda oficina para TikTok Shop**.

**Si existe `TRASPASO.md`, léelo primero: dice dónde quedó todo y qué sigue.**

**`CONTEXTO.md` es grande (~20 mil palabras): NO lo leas completo.** Busca solo la sección del tema que te piden
(`grep -n "^## " CONTEXTO.md` para ver el índice y luego lee esa parte; p. ej. Expedientes = sección «3n», TikTok Shop,
Tampiqueando, sala de edición…). Así se gasta menos del plan de Miguel. Accesos y reglas del servidor: este archivo.

## Cómo hablarle
- En español de México, casual y directo ("va", "jefe", "chido" está bien). Él no es programador.
- Paso a paso. Cada comando en su propio bloque ```bash``` para que lo copie por separado. Nada de "edita la línea 40".
- Dile qué va a ver después de cada paso y qué hacer si sale un error.
- Respuestas cortas; las explicaciones técnicas, solo si las pide.

## Reglas que ya acordamos (no las rompas)
- **Nunca le pidas que pegue claves, contraseñas o tokens en el chat.** Las claves van en el `.env` del servidor
  (`sudo nano /opt/canal/autocanal/.env`) o con los asistentes `--configurar-…` de `oficina.py`.
- **Lo más barato posible.** Si su plan de Claude está conectado (`MOTOR_IA`, ver `GUIA_SUSCRIPCION.md`), las llamadas
  van por Claude Code con su suscripción (Sonnet en lo creativo, sin costo por token). Con la API: Haiku
  (`claude-haiku-5-5`) para casi todo, Sonnet solo donde se justifique. Búsquedas con **Serper/Tavily** (Google), no con la búsqueda web de Claude. Él cuida mucho el gasto
  (hay tope diario `LIMITE_DIARIO`, 1 USD por defecto) y quiere ver el costo en centavos.
- **Nada inventado**: datos con fuente, comentarios de usuarios copiados tal cual, URLs que de verdad salieron.
- Antes de subir cambios: compila, y prueba en **modo demo** (`python oficina.py --demo --puerto 8787`) con
  Playwright (ya está instalado). Borra `oficina_estado_demo.json` e `historial_demo.json` antes del commit.
- El repo es **público**: no metas claves, correos ni datos personales en archivos.
- El servidor se actualiza desde la rama `claude/keen-johnson-v42a39`. **Se actualiza solo**: revisa GitHub cada
  minuto (`despliegue/autoactualizar.sh`, timer `autocanal-actualizar`) y espera si hay un video o una edición en
  curso. Ya no le pidas que corra `actualizar.sh` después de cada cambio: dile que en ~2 min recargue con Ctrl + F5.
  Lo que subas a esa rama llega solo al servidor: súbelo solo cuando esté probado.
- Commits en español, describiendo lo que él va a notar.
