# RevoLabs MLT: contexto del proyecto

Este documento resume el código de **RevoLabs MLT** (Monitor de Lives de TikTok, versión 0.5.4) para que cualquier persona o IA pueda seguir trabajando en él.

## Qué es

Es una app de escritorio para Windows y Mac, hecha con **Electron 33**, que muestra varios lives de TikTok a la vez en una cuadrícula. Cada live es un `<webview>` con la página `https://www.tiktok.com/@usuario/live`. Todos los lives comparten la sesión `persist:tiktok`.

## Archivos

| Archivo | Qué hace |
|---|---|
| `main.js` | Proceso principal. Crea la ventana, abre las ventanas flotantes (siempre encima), maneja el botón de TV (Win+K / ajustes de pantalla en Mac), el parpadeo de alertas en la barra de tareas y la pantalla completa. Usa `userData` = "Monitor de Lives TikTok" para conservar los datos de versiones viejas. |
| `preload.js` | Expone `window.app` a la página: focusMain, attention, pipOpen/pipClose, cast, setFullscreen, info. |
| `src/index.html` | Interfaz principal: barra de herramientas, panel de favoritas, cuadrícula, ventanas emergentes (Acerca de, TV, confirmación) y el HUD del modo TV. |
| `src/renderer.js` | Toda la lógica de la ventana principal (ver abajo). |
| `src/styles.css` | Estilos, tema oscuro, responsive (media y container queries), modo TV. |
| `src/mini.html` y `src/mini.js` | Ventana flotante de un solo live, con la opción de ver solo el video. |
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
