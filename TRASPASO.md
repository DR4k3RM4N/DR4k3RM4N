# 📦 Traspaso para el chat nuevo (2 dic 2026)

**Claude: lee esto primero.** Resume dónde quedó todo y qué sigue. Los detalles técnicos están en `CONTEXTO.md`
(es enorme: busca solo la sección que necesites con `grep -n "^## " CONTEXTO.md`; lo más nuevo está al final de la
sección «3j» y en «3n»). Las reglas para hablar con Miguel y para subir cambios están en `CLAUDE.md`.

---

## 1. Cómo se sube algo al servidor (ya es automático)

- Todo lo que se sube a la rama **`claude/keen-johnson-v42a39`** llega solo al servidor: `despliegue/autoactualizar.sh`
  revisa GitHub cada minuto. Si se está editando un video, espera a que termine (máximo 30 minutos).
- **Red de seguridad:** si la versión nueva no arranca (la oficina no contesta en 90 s), el servidor regresa solo a la
  anterior y anota esa versión en `.version_mala` para no volver a instalarla.
- Antes de subir: compila, prueba en demo (`python oficina.py --demo --puerto 8787`) con Playwright y borra los
  archivos de demo (lista en `CLAUDE.md`). Commits en español con lo que Miguel va a notar.
- A Miguel solo se le dice: «en ~2 min recarga con Ctrl + F5».
- No hay acceso directo al servidor desde el chat. Lo que hay que hacer allá, lo hace Miguel con comandos que le das
  (cada uno en su propio bloque ```bash```), o lo hace el **director** (ver 3).

## 2. Mapa rápido

| Página | Qué es | Código principal |
|---|---|---|
| `/` | Edificio de YouTube (Paola y su equipo: Cuida Tu Lana y Apps que sí pagan) | `autocanal/oficina.py`, `oficina/app.js` |
| `/director` | 🎯 Director de producción: chat, prioridades, guías, revisiones, taller | `agentes/director.py`, `director_chat.py`, `director_taller.py`, `oficina/director.html` |
| `/quienmato` | 🕵️ Oficina de ¿Quién MATÓ a…? (8 pasos en línea recta, un caso a la vez) | `agentes/quienmato.py` (reusa funciones de `expedientes_fabrica.py`) |
| `/edicion` | 🎬 Sala de edición central (todas las compus y el servidor) | `salaedicion/sala.py`, `compu.py`, `oficina/edicion.*` |
| `/tiktok-shop`, `/tampico` | Las otras oficinas | `tiktokshop/`, `agentes/tampico.py` |

La edición de los videos la hace el kit Remotion (`salaedicion/motion/src/Edu.tsx`) con directores automáticos:
`estilo_lana.py` (Cuida Tu Lana), `estilo_pro.py` (los demás) y **`estilo_noir.py` (¿Quién MATÓ a…?)**. Los elige
`editor_youtube.editar_auto` según `estilo_edicion`.

## 3. Lo que se hizo en el chat anterior (lo más nuevo)

- **Oficina nueva de ¿Quién MATÓ a…?** (reemplazó a la fábrica vieja que se atoraba). Pasos: investigación → guion
  → voz → fotos → video → miniatura → **revisión del director** → YouTube en privado con fecha de la agenda.
- **Director de producción**:
  - Prioridades entre canales (Cuida Tu Lana → Quién mató → Apps → personales → TikTok → Tampiqueando) y modo enfoque.
  - Con «luz verde» trabaja solo. Cada 10 min destraba lo obvio (gratis). Cada 3 h hace un informe con Opus y da
    órdenes.
  - Antes de subir cada video lo revisa: lo técnico y el contenido (nota, aciertos y qué mejorar).
  - Escribe una **guía por canal** que la guionista recibe antes de cada guion. Aprende de las revisiones y de lo que
    le dice Miguel (`memoria`).
  - **Chat** en su página y por **Telegram/WhatsApp**: los mensajes de Miguel le llegan a él; con «Paola,» van a
    Paola. Investiga en el servidor como agente (Claude Code con herramientas de solo lectura), da órdenes y le pasa
    instrucciones a Paola.
  - **Taller**: si encuentra un error del programa, lo programa en una copia (`.taller/`), el sistema lo revisa y lo
    prueba en demo, y lo sube solo. Necesita `GITHUB_TOKEN_DIRECTOR` (ver 4).
  - Cuida el plan: tope diario (12 informes y 20 revisiones) y modo ahorro si el plan está en pausa.
  - Puede mandarle a Miguel por Telegram los últimos videos terminados.
- **Arreglos recientes**:
  - La sala ya acepta los efectos de sonido, así que Quién mató ya va a las compus.
  - Ya no se duplican trabajos al reiniciar.
  - Las miniaturas se suben a YouTube.
  - Miniatura v2 con la marca en grande. Las que aún no se publican se rehacen solas.
  - Ya no se repiten marcas.
  - Botones para borrar diagnósticos y órdenes viejas.

## 4. Pendientes de Miguel (pregúntale si ya los hizo)

1. **Telegram**: se estaba configurando (`oficina.py --configurar-telegram`, el bot se crea con @BotFather). Prefirió
   Telegram porque WhatsApp de Meta le dio flojera.
2. ✅ **Token de GitHub del taller: ya funciona.** Entre el 28 nov y el 2 dic el director subió 6 arreglos suyos
   (autor «Director de producción»): miniaturas con la marca, subida de 3 en 3 por el límite de YouTube, «Aero
   California», respetar la pausa y la lista de deseos sin casinos/apuestas/préstamos. **Antes de subir algo, haz
   `git fetch` y `git merge` de la rama:** el director también sube a ella. Revisa de vez en cuando lo que sube:
   `git log --author="Director"`.
3. **Kodak está subido dos veces** (#007 de la fábrica vieja y #008 de la oficina nueva, los dos programados). Falta
   que decida si se le quita la programación al #008.
4. Verificar el teléfono del canal en **youtube.com/verify** si YouTube rechaza las miniaturas (error 403).

**No probado en real (solo en demo):** el director investigando con su plan, el taller subiendo a GitHub, el
`sendVideo` de Telegram, que las compus reciban los videos de Quién mató y la subida de miniaturas. Si algo falla,
el director deja el diagnóstico en /director → «Su taller», con botón «Copiar».

## 5. Lo que sigue: referencias para el estilo de ¿Quién MATÓ a…?

Miguel va a juntar referencias de cómo quiere sus videos en la carpeta **`referencias/`** (ver `referencias/LEEME.md`).
Plan acordado:

1. Él pone **capturas** (6-10 de distintos momentos: gancho, textos/cifras, cambio de capítulo, transición, final) y
   un `notas.md` con lo que le gusta y el link. En este chat no se pueden ver videos ni abrir YouTube; las capturas
   sí. También puede pegarlas directo en el chat.
2. Claude ajusta `salaedicion/estilo_noir.py` (y el kit `Edu.tsx` si hace falta una capa nueva). Hace un **render de
   prueba corto** y se lo enseña antes de tocar los videos de verdad.
3. Con el estilo aprobado, **reeditar los videos que aún no se publican** (privados o programados), conservando su
   fecha. Ojo: esto **todavía no existe** en `quienmato.py`; hay que construirlo:
   - Volver a hacer el paso de video de cada caso con `programado` en el futuro.
   - Subir el video nuevo con la misma fecha y borrar el viejo de YouTube.
   - Hay algo parecido en el edificio: `Oficina._rehacer_publicado`.
4. Actualizar la guía del director para el canal (`director.json → guias["expedientes"]`) con lo aprendido de las
   referencias.

## 6. Para arrancar el chat nuevo

Miguel puede empezar con algo así:

> Lee TRASPASO.md. Ya puse referencias en `referencias/quienmato/` (o te las pego aquí). Ajusta el estilo de
> ¿Quién MATÓ a…?, enséñame una prueba y luego reedita los que no se han publicado.
