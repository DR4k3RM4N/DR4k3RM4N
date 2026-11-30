# RevoLabs MLT · Monitor de Lives de TikTok

Versión **0.5.9** · © 2026 Revo Labs · Uso interno.

## Novedades de la v0.5.9

- **🎧 Asistente: corrección en pantallas de laptop.** La lista de preguntas quedaba apretada en un hueco de 1 o 2 renglones y no se podía bajar para ver las demás. Ahora las preguntas van arriba, se ven completas, y el panel entero se desplaza con la rueda del mouse. La transcripción, la configuración y la ayuda quedan más abajo.

## Novedades de la v0.5.8

- **🎧 Asistente: todo con Groq, una sola clave.** Groq escucha y transcribe el audio del live, y también arma la lista de preguntas. La clave es la de **Groq** (empieza con `gsk_`, se saca en console.groq.com). Las claves de Gemini y xAI de las versiones de prueba ya no se usan y se borran al guardar.
- Modelos de Groq vigentes en noviembre de 2026: `whisper-large-v3-turbo` para escuchar y `openai/gpt-oss-120b` para las preguntas. Los modelos Llama que usaba la v0.5.6 ya no están disponibles para cuentas normales desde el 16 de agosto de 2026. Si Groq retira un modelo, la app pasa sola al siguiente.
- Costo aproximado con los precios de Groq: escuchar cuesta USD 0.04 por hora de audio y cada actualización de la lista menos de USD 0.001. En total son menos de USD 0.10 por hora.

## Novedades de la v0.5.7

- **🎧 Asistente: ahora todo es Grok (xAI).** Grok escucha y transcribe el audio del live y también arma la lista de preguntas. Solo necesitas **una clave**, la de xAI (empieza con `xai-`, se saca en console.x.ai). Las claves de Groq y Gemini ya no se usan y se borran al guardar.
- La app elige sola el modelo de Grok más rápido y barato de tu cuenta (hoy, `grok-4.20-0309-non-reasoning`) y, si xAI retira uno, prueba con el siguiente.
- Escribe los números y precios con cifras ("$350" en vez de "trescientos cincuenta") y le pide a xAI que no guarde lo que se le manda.
- Costo aproximado con los precios de xAI de noviembre de 2026: escuchar cuesta USD 0.10 por hora de audio, y cada actualización de la lista unos USD 0.002. Con la renovación cada 30 s, en total son menos de USD 0.40 por hora.

## Novedades de la v0.5.6

- **🎧 Asistente: ahora las preguntas las arma Grok (xAI).** Groq sigue escuchando y transcribiendo el audio. En **⚙️ Configuración** van dos claves: la de **Groq** (empieza con `gsk_`, se saca en console.groq.com) y la de **Grok · xAI** (empieza con `xai-`, se saca en console.x.ai). La clave de Gemini ya no se usa y se borra al guardar.
- La app elige sola el modelo de Grok más rápido y económico de tu cuenta, y si xAI retira uno, prueba con el siguiente.

## Novedades de la v0.5.5

- **🎧 Asistente de producción (Windows):** un panel a la derecha que escucha el audio del live, lo transcribe y te muestra una **lista de 5 preguntas para mandar en el chat**. La lista se va renovando según lo que se está hablando. **La app no escribe nada en TikTok:** tú eliges la pregunta y la mandas a mano.
  - Se abre con el botón **🎧 Asistente** de la barra de arriba.
  - La primera vez, en **⚙️ Configuración**, pega la clave de **Groq** (transcribe el audio) y la de **Gemini** (arma las preguntas), y describe la marca: qué vende, el tono y los temas a evitar. Pulsa **Guardar**. Las claves se guardan cifradas en tu computadora.
  - Pulsa **Iniciar escucha**. Clic en una pregunta: se copia, la pegas en el chat del live y pasa a **Ya usadas** para que no se repita. Con **✕** quitas una que no te sirve; tampoco vuelve a salir.
  - La lista se renueva sola cuando hay plática nueva (cada 30 s como máximo, se puede cambiar) y cuando el live se queda callado. Conserva las preguntas que siguen encajando y cambia las demás; las nuevas se marcan con una raya de color. Con **↻ Actualizar** pides otra lista en cualquier momento.
  - Mientras tienes el mouse sobre la lista no cambia, para que no se mueva justo cuando vas a elegir.
  - Escucha lo que suena en la computadora, así que activa el audio (🔊) del live que quieres seguir. La barrita de volumen muestra si está llegando sonido.
  - Si no se oye nada durante tres renovaciones seguidas, se pausa solo hasta que vuelva el audio, para no gastar de más.
  - Solo escucha la salida de audio predeterminada de Windows: si mandaste el sonido a otra bocina o a la TV desde la app, el asistente no lo oye.
  - En Mac todavía no funciona la escucha; **↻ Actualizar** sí funciona con el contexto de marca.
- **Corrección:** las teclas de atajo (M, T, R, G…) ya no se activan mientras escribes en un cuadro de texto.
- `build\win-build.cmd`: compila el .exe con doble clic en Windows.

## Novedades de la v0.5.4

- **Auto-like:** el botón **❤** de cada live da "me gusta" solo. La velocidad se elige arriba en **❤ Likes/min**, de 1 a 300 por minuto (tope de 5 por segundo, lo que alcanza alguien tocando rápido). Mientras está activo, el botón se pone rojo y cuenta los likes dados; con otro clic se detiene.
  - Necesita **sesión iniciada** en TikTok (botón Iniciar sesión); sin sesión, TikTok no cuenta los likes.
  - Se detiene solo si el live termina o tiene un problema, y se pausa mientras escribes en la app.
  - ⚠️ TikTok prohíbe la automatización en sus términos de uso; usarlo puede hacer que limiten la cuenta. Úsalo con números moderados.
- **Mac:** ahora la versión para Mac se compila y firma en una Mac real, así que abre en Macs con chip Apple (M1–M4) sin comandos de Terminal.

## Novedades de la v0.5.3.1

- **Corrección: un live se veía en negro aunque estaba transmitiendo.** TikTok a veces tiene más de un video en la página (por ejemplo, el fondo difuminado). La app revisaba el que no se reproducía, creía que el live se había caído y lo recargaba cada minuto, por eso se veía negro. Ahora revisa el video que de verdad se está reproduciendo.
- Por seguridad, si una falla de imagen no se arregla, la app recarga ese live solo 2 veces y luego lo deja quieto.
- Al pasar el mouse sobre el estado de un live (por ejemplo, "En vivo") ahora se ven detalles técnicos que sirven para reportar fallas.

## Novedades de la v0.5.3

- **Detecta imagen congelada:** cada segundo la app compara la imagen de cada live con la anterior. Si el live sigue corriendo (por ejemplo, se oye el audio) pero la imagen no cambia nada durante unos 30 a 45 segundos, lo marca como **Imagen congelada** y avisa. Un live con poco movimiento no cuenta, porque la cámara siempre tiene algún cambio mínimo; solo avisa si la imagen queda exactamente igual.
- Lo que antes se llamaba "Señal detenida" ahora también se muestra como **Imagen congelada**.

## Novedades de la v0.5.2.2

- **Detecta cuando termina un live:** antes, si TikTok dejaba la pantalla en negro al terminar, la app seguía marcando "En vivo". Ahora revisa cuatro cosas: si el video se detuvo o se pausó, si TikTok quitó el video, si la página dice que el live terminó, y si la imagen se quedó en negro. Al confirmarlo marca **Live terminado**, **Live detenido**, **Señal detenida** o **Pantalla en negro**, y avisa en alrededor de 1 minuto.
- Si abres una cuenta que no está transmitiendo, se marca **Sin transmisión**, en rojo y sin alerta.

## Novedades de la v0.5.2.1

- **Sonido en la TV:** TikTok dejaba su propio video en silencio y por eso a veces no se oía nada. Ahora el live que activas suena siempre al 100%.
- **Salida de audio:** en la ventana del botón **TV** puedes elegir a dónde va el sonido (por ejemplo, tu TV Hisense) si Windows o Mac lo siguen mandando a las bocinas de la computadora. Con **▶ Probar sonido** compruebas por dónde sale.
- **Botón de audio en el modo TV:** abajo a la izquierda se ve qué live está sonando. Si dice "🔇 Sin audio", un clic activa el sonido del live seleccionado.

## Novedades de la v0.5.2

- **Ventana flotante (como el mini reproductor de YouTube):** el botón ⧉ de cada live lo saca a una ventanita que queda encima de todas las demás ventanas, para seguir monitoreando mientras haces otras cosas. Se mueve arrastrando la barra de arriba, se cambia de tamaño desde las orillas y recuerda dónde la dejaste. Sus botones son: 🔊 audio, ⛶ solo video o página completa, ⤢ volver a la app y ✕ cerrar.
- **Al minimizar:** la app saca sola en ventana flotante el live que estás escuchando (o el seleccionado) y la cierra al volver. Se puede apagar en la opción **Al minimizar** de la barra.
- **Botón TV:** el botón turquesa de arriba a la derecha abre la conexión inalámbrica a la TV. En Windows usa Miracast (Anyview Cast en las Hisense); en Mac, AirPlay. Trae los pasos para conectar.
- **Modo TV (tecla T):** pantalla completa con nombres y alertas grandes, reloj y resumen ("8 en vivo · 1 con problemas"). Los controles aparecen al mover el mouse. Esc para salir.

## Novedades de la v0.5.1

- **Chat y espectadores visibles:** nueva opción **Vista** en la barra. "Video + chat" (viene activada por defecto) hace que TikTok muestre los comentarios y los espectadores junto al video; "Solo video" lo muestra más grande. Cada live puede cambiar su propia vista con el botón 💬. Si el texto se ve muy chico, usa menos columnas o amplía el live (⤢ o doble clic).
- **Guías de encuadre:** opción **Guías** en la barra (Tercios + centro, Solo centro o Cuadrícula fina) o tecla G. Las líneas se dibujan justo sobre la imagen del video para ver si el live está derecho y centrado. El botón 📐 de cada live prende o apaga las guías solo en ese live.
- **Menos falsas alarmas:** un live tiene que seguir caído unos 45 segundos antes de avisar, y uno congelado necesita alrededor de 1 minuto sin avanzar. Los cortes cortos ya no avisan.
- **Sin avalancha al minimizar:** con la app minimizada ya no se revisa si el video está congelado, porque Windows y Mac lo frenan. Varias alertas juntas se agrupan en un solo aviso, el sonido no se repite más de una vez cada 15 segundos, y un corte breve de internet tampoco avisa.

## Novedades de la v0.5

- **Mover lives arrastrando:** toma un live desde ⠿ (en su barra) y suéltalo donde quieras. El orden se guarda y los atajos 1–9 siguen el nuevo orden.
- **Favoritas:** pulsa ☆ en la barra de un live para guardarlo. En el panel **⭐ Favoritas** das clic en una cuenta para abrirla o cerrarla. Con **Abrir todas** abres tus favoritas, y con **Solo favoritas** cierras las demás. Quitar un live de la cuadrícula no lo borra de favoritas.
- **Silenciar / Activar todo:** el mismo botón silencia todos los lives o activa el audio de todos (tecla M). El 🔊 de cada live sigue dejando escuchar solo ese; con Ctrl+clic lo sumas a los que ya suenan.
- **Alertas de desconexión:** si un live que estaba transmitiendo se cae, termina, se congela o se pierde el internet, verás un aviso abajo a la derecha, la casilla en rojo y un aviso de Windows o Mac, y sonará una alerta. Cuando el live vuelve, también te avisa. En **Alertas** eliges "Sonido y aviso", "Solo aviso" o "Apagadas".
- **Ventanas más responsive:** las columnas se calculan según el tamaño de la ventana, el zoom "Auto" ajusta el contenido de TikTok al tamaño de cada casilla, y en ventanas o casillas chicas se ocultan los textos y botones menos usados. Si hay muchos lives, la cuadrícula hace scroll en vez de aplastarlos.
- **Extras:** doble clic en la barra de un live lo amplía, y F11 activa la pantalla completa.

Tu lista de lives, tus notas y tu sesión de las versiones anteriores se conservan.

## Instalar

- **Windows:** extrae `RevoLabs-MLT-0.5.9-Windows.zip` y abre `RevoLabs-MLT-0.5.9.exe`. Si sale "Windows protegió su PC", pulsa "Más información" y luego "Ejecutar de todas formas".
- **Mac Apple Silicon (M1–M4):** `RevoLabs-MLT-0.5.9-Mac-AppleSilicon.zip`.
- **Mac Intel:** `RevoLabs-MLT-0.5.9-Mac-Intel.zip`.
  La primera vez ve a Ajustes del Sistema → Privacidad y seguridad → "Abrir de todas formas".

## Para desarrolladores

```bash
npm install
npm start          # abrir en modo desarrollo
npm run dist:win   # genera dist/RevoLabs-MLT-<versión>.exe
npm run dist:mac   # genera los zip de Mac (Apple Silicon e Intel)
```

`scripts/afterPack.js` pone el icono y los datos de versión del .exe sin necesitar Windows.
