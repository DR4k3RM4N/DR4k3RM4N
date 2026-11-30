# RevoLabs MLT: contexto del proyecto

Este documento resume el código de **RevoLabs MLT** (Monitor de Lives de TikTok, versión 0.5.9) para que cualquier persona o IA pueda seguir trabajando en él.

## Qué es

Es una app de escritorio para Windows y Mac, hecha con **Electron 33**, que muestra varios lives de TikTok a la vez en una cuadrícula. Cada live es un `<webview>` con la página `https://www.tiktok.com/@usuario/live`. Todos los lives comparten la sesión `persist:tiktok`.

## Archivos

| Archivo | Qué hace |
|---|---|
| `main.js` | Proceso principal. Crea la ventana, abre las ventanas flotantes (siempre encima), maneja el botón de TV (Win+K / ajustes de pantalla en Mac), el parpadeo de alertas en la barra de tareas y la pantalla completa. Usa `userData` = "Monitor de Lives TikTok" para conservar los datos de versiones viejas. |
| `preload.js` | Expone `window.app` a la página: focusMain, attention, pipOpen/pipClose, cast, setFullscreen, info y los cuatro `assistant*` del asistente. |
| `src/index.html` | Interfaz principal: barra de herramientas, panel de favoritas, cuadrícula, ventanas emergentes (Acerca de, TV, confirmación) y el HUD del modo TV. |
| `src/renderer.js` | Toda la lógica de la ventana principal (ver abajo). |
| `src/styles.css` | Estilos, tema oscuro, responsive (media y container queries), modo TV. |
| `src/mini.html` y `src/mini.js` | Ventana flotante de un solo live, con la opción de ver solo el video. |
| `src/live-assistant.js` | Asistente de producción (panel derecho): captura el audio del sistema, manda pedazos de 30 s a transcribir y mantiene una lista de preguntas que la persona copia y manda a mano. No toca TikTok. |
| `build/win-build.cmd` | Compila el .exe portable en Windows con doble clic. |
| `src/audio-out.js` | Quita el silencio que TikTok le pone a su video, elige la salida de audio (setSinkId por nombre) y genera el tono de prueba. |
| `scripts/afterPack.js` | Hook de electron-builder. En Windows pone el icono y la versión al .exe con `resedit` (sin wine). En Mac firma ad-hoc con `codesign` (solo al compilar en macOS). |
| `build/icon.png`, `build/icon.ico` | Iconos. |
| `LEEME.md` | Novedades y uso para el usuario final. |
| `README.md` | Descarga, instalación y cómo publicar versiones. |
| `.github/workflows/release.yml` | Compila Windows y Mac en GitHub y publica un Release al subir una etiqueta `v*` (pensado para un repositorio propio). |

## renderer.js por secciones

- **Datos** (`load`/`save`): todo se guarda en `localStorage`, clave `tiktok-monitor-v1`. El objeto `state` guarda lives, favoritas, notas, columnas, zoom, vista, guías, alertas, ventana flotante al minimizar, salida de audio y velocidad de likes.
- **Casillas** (`addLive`/`removeLive`): crean el webview, inyectan `LOCK_SCRIPT` (evita que la rueda del mouse cambie de live) y vigilan la navegación para regresar al live correcto.
- **Orden y diseño**: el orden se cambia con CSS `order` en vez de mover elementos, porque mover un webview lo recarga. `bestCols()` elige las columnas según el tamaño de la ventana. El zoom automático depende de la vista: "Video + chat" usa 1440 px y "Solo video" 900 px.
- **Arrastrar y soltar**: con pointer events desde la barra de cada casilla. Durante el arrastre, los webviews quedan con `pointer-events: none`.
- **Monitoreo** (`checkLive`, `monitor`, cada 15 s):
  - `PROBE` revisa la página de TikTok: texto de "live terminado", la URL, si hay video, si avanza, si la imagen está en negro (muestra de 16×16) y si está congelada (muestreo de 64×36 cada segundo).
  - El video que se revisa es **el que se está reproduciendo** (`__mltPick`), no el más grande, porque TikTok puede tener un video de fondo.
  - Una falla debe repetirse `CHECKS_TO_DECIDE` veces y durar `ALERT_AFTER` antes de avisar.
  - Con la app minimizada no se miden la imagen congelada ni la pantalla en negro.
  - Las recargas automáticas por fallas de imagen tienen un máximo (`MAX_AUTO_RELOADS`).
- **Alertas**: avisos en pantalla, sonido (Web Audio, como máximo uno cada 15 s), notificación del sistema y parpadeo en la barra de tareas. Las que llegan juntas se agrupan en un solo aviso.
- **Audio**: el conjunto `audible` dice qué lives suenan. "Activar/Silenciar todo" activa o calla todos. Si un live está en ventana flotante, el audio sale de esa ventana.
- **Favoritas**, **guías de encuadre** (dibujadas dentro de la página sobre el video real) y **ventana flotante**, que se abre sola al minimizar.
- **Modo TV**: pantalla completa, letra grande, reloj, resumen y botón de audio.
- **Auto-like**: busca el botón de me gusta de TikTok (`FIND_LIKE`) y le da clics reales con `webview.sendInputEvent` (mouseMove + mouseDown + mouseUp). Las coordenadas se multiplican por el zoom de la casilla. Velocidad de 1 a 300 por minuto (`MAX_LIKES_PER_MIN`). Se pausa mientras el usuario escribe en la app.

## Asistente de producción (`live-assistant.js` + `main.js`)

- **Captura:** `getDisplayMedia` en la página; `main.js` responde con `setDisplayMediaRequestHandler` dando `audio: 'loopback'` (sonido de todo el sistema). Loopback solo existe en Windows; en Mac el botón avisa que no está disponible. Solo se acepta la petición si viene de una página `file:` de la app.
- **Todo con Groq, una sola clave** (`groqKey`, empieza con `gsk_`). Documentación en console.groq.com/docs (models, speech-to-text, reasoning, structured-outputs, deprecations).
- **Lista de preguntas:** 5 preguntas para el chat, pedidas con `POST /openai/v1/chat/completions` (`assistant:questions`). Con los modelos `openai/gpt-oss-*` se usa `response_format` `json_schema` con `strict: true` (respuesta siempre `{"preguntas": [...]}`), `reasoning_effort: "low"` e `include_reasoning: false`; con otros modelos, `json_object`. `parseQuestions` también acepta JSON entre ```` ``` ```` o una pregunta por renglón. Se renueva (`refresh`) al empezar la escucha, cuando llega transcripción nueva y tras `silenceSec` de silencio, con un mínimo de `gapSec` entre renovaciones (30 s por defecto). Tras 3 renovaciones por silencio sin oír nada se pausa hasta que vuelva el sonido. Con el mouse sobre la lista no se renueva; si llega una lista nueva se aplica al quitar el mouse.
- **Usadas y descartadas:** clic en una pregunta la copia y la pasa a "Ya usadas"; ✕ la descarta. Ambas se mandan al modelo como "no repetir" y además se filtran en la página. Al modelo también se le manda la lista actual para que conserve las que siguen encajando.
- **Volumen:** cada 100 ms (`setInterval`, para que siga con la app minimizada) se mide el RMS. Por debajo de `RMS_SILENCE` cuenta como silencio.
- **Transcripción:** cada 30 s se cierra un `MediaRecorder` y se abre otro, para que cada pedazo sea un archivo webm completo (con uno solo y `start(timeslice)`, solo el primer pedazo trae cabecera). Los pedazos sin sonido no se mandan. Groq `POST /openai/v1/audio/transcriptions` con `whisper-large-v3-turbo` (si Groq lo retira, `whisper-large-v3`), `language=es`.
- **Modelo de texto:** `pickChatModel` lee `GET /openai/v1/models` (modelos activos) una vez por sesión y usa el primero de `GROQ_CHAT` (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`) que la cuenta tenga; si no hay ninguno, cualquier modelo de texto activo. Si Groq responde que el modelo no existe o la cuenta no tiene acceso, lo marca como retirado y prueba con el siguiente. Se puede fijar uno sin recompilar con `groqChatModel` en el archivo de configuración. Los Llama 3.x quedaron solo para Enterprise desde el 16/08/2026.
- **Diseño del panel:** las secciones tienen su alto natural (`.assistant-panel > * { flex: none }`) y el panel completo se desplaza; solo la transcripción tiene alto máximo con su propio scroll. No repartir el alto con `flex` entre secciones: en laptops la lista de preguntas se quedaba en 1 o 2 renglones.
- **Configuración:** `userData/asistente.json`. Las claves se cifran con `safeStorage`; la página solo recibe `••••` + los últimos 4 caracteres. Las llamadas a Groq se hacen en el proceso principal, así las claves nunca llegan a la página.

## Compilar

```bash
npm install
```
```bash
npm start
```
```bash
npm run dist:win
```
```bash
npm run dist:mac
```

- En Windows se genera un .exe portable (`RevoLabs-MLT-<versión>.exe`).
- La versión de Mac **hay que compilarla en una Mac** (o en GitHub Actions con `macos-latest`) para que quede firmada. Si no, no abre en Macs con chip Apple.
- Las versiones de corrección se escriben `"0.5.3-1"` en `package.json` y `"buildVersion": "0.5.3.1"` en `build`. La app las muestra como 0.5.3.1.

## Cosas a tener en cuenta

- Nada del DOM de TikTok es estable: los selectores y textos pueden cambiar sin aviso.
- No mover los webviews de lugar en la página, porque se recargan.
- Cualquier cosa que se inyecte en las páginas de TikTok va en `executeJavaScript` dentro de `dom-ready`, y tiene que poder ejecutarse varias veces sin duplicarse (usar banderas en `window`).
