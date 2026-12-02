// 🎬 Edu IA: un video de YouTube completo, dirigido por Claude con un "guion de edición" (edu.json).
// Cada escena dura lo que dura su narración (la voz nunca se desfasa); Claude decide qué se ve encima:
// fondo con movimiento + capas animadas (texto cinético, celular, chat, datos, comparativas, sellos, mascota…).
import React from "react";
import {
  AbsoluteFill, Audio, Easing, Img, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { loadFont as cargarMontserrat } from "@remotion/google-fonts/Montserrat";
import { loadFont as cargarLuckiest } from "@remotion/google-fonts/LuckiestGuy";
import { loadFont as cargarAnton } from "@remotion/google-fonts/Anton";
import { loadFont as cargarMarker } from "@remotion/google-fonts/PermanentMarker";
import { loadFont as cargarArchivo } from "@remotion/google-fonts/ArchivoBlack";
import { loadFont as cargarMaquina } from "@remotion/google-fonts/SpecialElite";
import { loadFont as cargarSerif } from "@remotion/google-fonts/LibreBaskerville";

const { fontFamily: MONT } = cargarMontserrat("normal", { weights: ["600", "800", "900"], subsets: ["latin", "latin-ext"] });
const { fontFamily: LUCK } = cargarLuckiest("normal", { weights: ["400"], subsets: ["latin", "latin-ext"] });
const { fontFamily: ANTON } = cargarAnton("normal", { weights: ["400"], subsets: ["latin", "latin-ext"] });
const { fontFamily: MARKER } = cargarMarker("normal", { weights: ["400"], subsets: ["latin"] });
// 🕵️ estilo documental de ¿Quién MATÓ a…?: cifras gordas, máquina de escribir y letra de periódico
const { fontFamily: ARCHIVO } = cargarArchivo("normal", { weights: ["400"], subsets: ["latin", "latin-ext"] });
const { fontFamily: MAQUINA } = cargarMaquina("normal", { weights: ["400"], subsets: ["latin", "latin-ext"] });
const { fontFamily: SERIF } = cargarSerif("normal", { weights: ["400", "700"], subsets: ["latin", "latin-ext"] });

// ---------- lo que recibe (edu.json) ----------
export type Palabra = { w: string; t: number; d: number }; // t relativo al inicio de SU escena
export type Fondo = {
  tipo: "imagen" | "video" | "color" | "degradado" | "aurora" | "papel" // papel: hoja de cuaderno café con textura // aurora: fondo oscuro con manchas de color que se mueven
    | "estudio" | "sala" | "marca" | "rayos"; // 🕵️ estudio: gris claro con rayos de luz · sala: guinda oscuro · marca: color con el nombre repetido · rayos: luz radial
  texto?: string; // marca: el nombre que se repite de fondo
  archivo?: string; // imagen o video (ruta dentro de la mesa)
  desde?: number; // video: segundo donde empieza
  movimiento?: "acercar" | "alejar" | "izquierda" | "derecha" | "fijo";
  color?: string; color2?: string;
  oscurecer?: number; // 0-0.8: oscurece para que se lean las capas
  desenfocar?: boolean; // imagen de fondo desenfocada (y la misma imagen nítida encima en tarjeta, si quieres)
  ajuste?: "cubrir" | "contener"; // contener = se ve completa (capturas verticales) sobre fondo desenfocado
};
export type Mensaje = { de: "ellos" | "yo"; texto: string };
export type Capa = {
  tipo: "texto" | "titulo_seccion" | "dato" | "celular" | "chat" | "resena" | "lista" | "comparativa" | "alerta" |
    "sello" | "flecha" | "circulo" | "imagen" | "mascota" | "emoji" | "zoom_golpe" | "sacudida" | "destello" | "cintillo" |
    "nota" | "raya" | "pantalla" |
    // 🕵️ documental: fondo por tramo, foto recortada, cifra gorda, artículo subrayado, etiqueta, titular, cinta amarilla,
    // cortinilla de capítulo, tache rojo, gráfica que sube/baja y movimiento lento de cámara
    "fondo" | "recorte" | "cifra" | "articulo" | "etiqueta" | "titular" | "cinta" | "capitulo" | "tachar" | "grafica" | "camara";
  fondo?: Fondo; // capa «fondo»: el fondo de ese tramo (entra de corte o con barrido)
  etiqueta?: string; // cifra: etiqueta roja junto al número («AL AÑO»)
  contar?: boolean; // cifra: false = el número sale fijo (años)
  desde: number; // segundos desde el inicio de la escena
  hasta?: number; // segundos desde el inicio de la escena (por defecto: fin de la escena)
  texto?: string; textos?: string[]; titulo?: string;
  numero?: number; prefijo?: string; sufijo?: string; decimales?: number;
  archivo?: string; nombre?: string; mensajes?: Mensaje[];
  izquierda?: { titulo: string; puntos: string[] }; derecha?: { titulo: string; puntos: string[] };
  estrellas?: number; usuario?: string;
  x?: number; y?: number; tamano?: number; color?: string; estilo?: string; lado?: "izquierda" | "derecha"; angulo?: number;
  resaltar?: string; // chat: palabra que se encierra con un círculo rojo
  resenas?: { usuario?: string; estrellas?: number; texto: string }[]; // pantalla «resenas»: copiadas tal cual
  icono?: string; fijo?: boolean; // pantalla: icono de la app; fijo = el cel ya estaba (no vuelve a entrar)
};
export type Escena = {
  audio?: string; duracion: number; palabras?: Palabra[]; fondo?: Fondo; capas?: Capa[];
  transicion?: "corte" | "zoom" | "barrido" | "destello" | "deslizar";
  sfx?: { archivo: string; desde: number; volumen?: number }[];
};
export type EduProps = {
  ancho?: number; alto?: number; fps?: number;
  acento?: string; acento2?: string; peligro?: string;
  escenas: Escena[];
  musica?: { archivo: string; volumen?: number } | null;
  subtitulos?: { activar?: boolean; estilo?: "pop" | "karaoke" | "caja"; y?: number; porGrupo?: number; resaltado?: string; mayusculas?: boolean };
  barra?: boolean;
};

export const ejemploEdu: EduProps = {
  acento: "#FFD23F", escenas: [{ duracion: 4, fondo: { tipo: "degradado", color: "#1b1035", color2: "#7b2cbf" },
    capas: [{ tipo: "texto", desde: 0.2, texto: "ESTA APP TE PROMETE $500", y: 0.45 }] }],
};
export const duracionEdu = (p: EduProps) => (p.escenas || []).reduce((a, e) => a + Math.max(0.5, e.duracion || 0), 0);

// ---------- ayudas ----------
const SOMBRA = "0 8px 0 rgba(0,0,0,.35), 0 14px 40px rgba(0,0,0,.5)";
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const src = (archivo?: string) => (archivo ? (/^https?:/.test(archivo) ? archivo : staticFile(archivo)) : "");

const useCapa = (dur: number) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const entra = spring({ frame: f, fps, config: { damping: 13, stiffness: 170, mass: 0.7 } });
  const sale = interpolate(f, [dur - 7, dur], [1, 0], clamp);
  return { f, fps, entra, sale };
};

const En: React.FC<{ x?: number; y?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ x = 0.5, y = 0.5, children, style }) => (
  <div style={{ position: "absolute", left: `${x * 100}%`, top: `${y * 100}%`, transform: "translate(-50%, -50%)", ...style }}>{children}</div>
);

// una capa puesta a un lado (x lejos del centro) se hace angosta para no encimarse con lo del otro lado
const lado = (c: Capa) => c.x !== undefined && Math.abs(c.x - 0.5) > 0.12;

const contorno = (px: number, color = "#000"): React.CSSProperties => ({ WebkitTextStroke: `${px}px ${color}`, paintOrder: "stroke fill" });

// ---------- fondos ----------
const FondoEscena: React.FC<{ fondo?: Fondo; dur: number; acento: string }> = ({ fondo, dur, acento }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const fo = fondo || { tipo: "degradado" };
  const p = interpolate(f, [0, dur], [0, 1], clamp);
  const mov = fo.movimiento || "acercar";
  const escala = mov === "acercar" ? 1.04 + 0.12 * p : mov === "alejar" ? 1.16 - 0.12 * p : mov === "fijo" ? 1 : 1.12;
  const dx = mov === "izquierda" ? 40 - 80 * p : mov === "derecha" ? -40 + 80 * p : 0;
  const capaOscura = fo.oscurecer ? <AbsoluteFill style={{ background: `rgba(0,0,0,${Math.min(0.85, fo.oscurecer)})` }} /> : null;
  if (fo.tipo === "color") return <AbsoluteFill style={{ background: fo.color || "#111" }} />;
  if (fo.tipo === "estudio") {  // 🕵️ gris claro con franjas de luz en diagonal que se mueven despacio
    return (
      <AbsoluteFill style={{ background: "linear-gradient(160deg, #f2f2f4 0%, #d6d6db 55%, #b9b9c1 100%)", overflow: "hidden" }}>
        <AbsoluteFill style={{ backgroundPosition: `${Math.round(-160 + 26 * (f / fps))}px 0`,  // se mueve el dibujo, no la capa (más ligero de pintar)
          backgroundImage: "repeating-linear-gradient(70deg, rgba(255,255,255,0) 0px, rgba(255,255,255,.55) 70px, rgba(255,255,255,0) 150px," +
            " rgba(0,0,0,0) 260px, rgba(0,0,0,.06) 300px, rgba(0,0,0,0) 340px, rgba(255,255,255,0) 420px)" }} />
        <AbsoluteFill style={{ boxShadow: "inset 0 0 260px rgba(0,0,0,.30)" }} />
        {capaOscura}
      </AbsoluteFill>
    );
  }
  if (fo.tipo === "sala") {  // 🕵️ guinda casi negro con cuadrícula tenue (las cifras y la gráfica)
    return (
      <AbsoluteFill style={{ background: `radial-gradient(ellipse at 50% 38%, ${fo.color || "#5b1616"} 0%, ${fo.color2 || "#230a0a"} 58%, #0a0404 100%)` }}>
        <AbsoluteFill style={{ backgroundImage: "linear-gradient(rgba(255,255,255,.035) 2px, transparent 2px), linear-gradient(90deg, rgba(255,255,255,.035) 2px, transparent 2px)",
          backgroundSize: "96px 96px", transform: `translateY(${(f * 0.4) % 96}px)` }} />
        <AbsoluteFill style={{ boxShadow: "inset 0 0 300px rgba(0,0,0,.75)" }} />
        {capaOscura}
      </AbsoluteFill>
    );
  }
  if (fo.tipo === "marca") {  // 🕵️ color fuerte con el nombre de la marca repetido en grande, muy tenue
    const base = fo.color || "#b3121f";
    const nombre = `${(fo.texto || "").toUpperCase()}  `.repeat(8);
    return (
      <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 45%, ${fo.color2 || "#e2394a"} 0%, ${base} 62%, #5c0710 100%)`, overflow: "hidden" }}>
        <div style={{ position: "absolute", left: "-30%", top: "-25%", width: "160%", transform: "rotate(-10deg)" }}>
          {[0, 1, 2, 3, 4, 5, 6].map((r) => (
            <div key={r} style={{ whiteSpace: "nowrap", fontFamily: ARCHIVO, fontSize: 210, lineHeight: 1.05, color: "transparent",
              WebkitTextStroke: "3px rgba(255,255,255,.13)", transform: `translateX(${(r % 2 ? -1 : 1) * ((f * 1.2) % 600) - 300}px)` }}>{nombre}</div>
          ))}
        </div>
        <AbsoluteFill style={{ boxShadow: "inset 0 0 260px rgba(40,0,5,.55)" }} />
        {capaOscura}
      </AbsoluteFill>
    );
  }
  if (fo.tipo === "rayos") {  // 🕵️ luz radial que gira despacio (detrás de una cifra o un recorte)
    return (
      <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 50%, #ffffff 0%, ${fo.color || "#d9d9de"} 55%, ${fo.color2 || "#a9a9b2"} 100%)`, overflow: "hidden" }}>
        <AbsoluteFill style={{ transform: `rotate(${f * 0.25}deg) scale(2)`,
          background: "repeating-conic-gradient(from 0deg at 50% 50%, rgba(255,255,255,0) 0deg 7deg, rgba(255,255,255,.55) 9deg 12deg, rgba(255,255,255,0) 14deg 18deg)" }} />
        <AbsoluteFill style={{ boxShadow: "inset 0 0 240px rgba(0,0,0,.25)" }} />
        {capaOscura}
      </AbsoluteFill>
    );
  }
  if (fo.tipo === "papel") {  // 📝 papel café con grano y una luz suave (estilo «recortes y plumón»)
    return (
      <AbsoluteFill style={{ background: fo.color || "#d9c7a3" }}>
        <AbsoluteFill style={{ background: "radial-gradient(circle at 22% 28%, rgba(255,255,255,.28), transparent 45%)," +
          " repeating-radial-gradient(circle at 50% 50%, rgba(0,0,0,.03) 0 1px, transparent 1px 4px)" }} />
        <AbsoluteFill style={{ boxShadow: "inset 0 0 220px rgba(80,50,10,.35)" }} />
        {capaOscura}
      </AbsoluteFill>
    );
  }
  if (fo.tipo === "aurora") {
    const a = f / fps;
    return (
      <AbsoluteFill style={{ background: "#0d0d10", overflow: "hidden" }}>
        <AbsoluteFill style={{ filter: "blur(70px)", transform: `translate(${-60 * Math.sin(a / 4)}px, ${30 * Math.cos(a / 5)}px) scale(1.2)`,
          background: `radial-gradient(38% 48% at ${30 + 6 * Math.sin(a / 3)}% 30%, ${fo.color || "#3a1d6e"} 0%, transparent 70%),` +
            ` radial-gradient(38% 48% at ${74 + 5 * Math.cos(a / 3.5)}% 72%, ${fo.color2 || "#0f5c4a"} 0%, transparent 70%)` }} />
        {capaOscura}
      </AbsoluteFill>
    );
  }
  if (fo.tipo === "degradado" || !fo.archivo) {
    const ang = 120 + 30 * Math.sin(f / (fps * 3));
    return (
      <AbsoluteFill style={{ background: `linear-gradient(${ang}deg, ${fo.color || "#0f172a"}, ${fo.color2 || acento}55)` }}>
        <AbsoluteFill style={{ backgroundImage: "radial-gradient(rgba(255,255,255,.07) 2px, transparent 2px)", backgroundSize: "46px 46px",
          transform: `translateY(${(f * 0.6) % 46}px)` }} />
        {capaOscura}
      </AbsoluteFill>
    );
  }
  const transform = `scale(${escala}) translateX(${dx}px)`;
  if (fo.tipo === "video") {
    const inicio = Math.round((fo.desde || 0) * fps);
    if (fo.ajuste === "contener") {  // grabación vertical del cel: completa al centro, sobre su versión desenfocada
      return (
        <AbsoluteFill style={{ background: "#000" }}>
          <OffthreadVideo src={src(fo.archivo)} muted startFrom={inicio}
            style={{ position: "absolute", width: "100%", height: "100%", objectFit: "cover", filter: "blur(36px) brightness(.5)",
              transform: "scale(1.15)" }} />
          <OffthreadVideo src={src(fo.archivo)} muted startFrom={inicio}
            style={{ position: "absolute", width: "100%", height: "100%", objectFit: "contain", transform,
              filter: "drop-shadow(0 20px 40px rgba(0,0,0,.6))" }} />
          {capaOscura}
        </AbsoluteFill>
      );
    }
    return (
      <AbsoluteFill>
        <OffthreadVideo src={src(fo.archivo)} muted startFrom={inicio}
          style={{ width: "100%", height: "100%", objectFit: "cover", transform }} />
        {capaOscura}
      </AbsoluteFill>
    );
  }
  const contener = fo.ajuste === "contener";
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      {(contener || fo.desenfocar) ? (
        <Img src={src(fo.archivo)} style={{ position: "absolute", width: "100%", height: "100%", objectFit: "cover",
          filter: "blur(40px) brightness(.55)", transform: "scale(1.2)" }} />
      ) : null}
      {!fo.desenfocar || contener ? (
        <Img src={src(fo.archivo)} style={{ position: "absolute", width: "100%", height: "100%", objectFit: contener ? "contain" : "cover",
          transform }} />
      ) : null}
      {capaOscura}
    </AbsoluteFill>
  );
};

// ---------- capas ----------
type P = { c: Capa; dur: number; acento: string; acento2: string; peligro: string };

const Texto: React.FC<P> = ({ c, dur, acento }) => {
  const { f, fps, sale } = useCapa(dur);
  const palabras = (c.texto || "").split(/\s+/).filter(Boolean);
  const estilo = c.estilo || "pop";
  const t = (c.tamano || 1) * (palabras.length > 6 ? 92 : 120);
  if (estilo === "impacto") {  // texto enorme a un lado que entra de golpe (estilo «chat en pantalla»)
    const s = spring({ frame: f, fps, config: { damping: 9, stiffness: 230, mass: 0.6 } });
    const der = (c.x ?? 0.5) > 0.5;
    return (
      <En x={c.x ?? 0.2} y={c.y ?? 0.32}>
        <div style={{ width: 560 * (c.tamano || 1), textAlign: der ? "right" : "left", fontFamily: ANTON, fontSize: 150 * (c.tamano || 1),
          lineHeight: 0.92, textTransform: "uppercase", color: "#fff", textShadow: "0 10px 30px rgba(0,0,0,.6)", opacity: Math.min(1, s * 1.5) * sale,
          transform: `scale(${1.8 - 0.8 * s}) rotate(${(1 - s) * -6}deg)`, transformOrigin: der ? "right center" : "left center" }}>
          {palabras.map((p, i) => (
            <span key={i} style={{ color: /[$%!¡?¿0-9]/.test(p) || i === palabras.length - 1 ? c.color || acento : "#fff" }}>{p} </span>
          ))}
        </div>
      </En>
    );
  }
  if (estilo === "recorte") {  // ✂️ letras recortadas de revista que caen a saltitos (stop motion)
    const colores = [["#fff", "#111"], ["#111", "#FFD60A"], ["#E63946", "#fff"]];
    return (
      <En x={c.x ?? 0.5} y={c.y ?? 0.2}>
        <div style={{ width: lado(c) ? 600 : 1600, display: "flex", flexWrap: "wrap", gap: 18, justifyContent: lado(c) ? ((c.x ?? 0.5) > 0.5 ? "flex-end" : "flex-start") : "center", opacity: sale }}>
          {palabras.map((p, i) => {
            const paso = Math.floor(Math.max(0, f - i * 5) / 3);  // de 3 en 3 cuadros: se siente hecho a mano
            const v = Math.min(1, paso / 3);
            const [fondo, letra] = /[$%0-9]/.test(p) ? colores[2] : colores[i % 3];
            const giro = [-3, 2.5, -1.5, 3.5][i % 4] + (paso % 2 ? 0.6 : -0.6);
            return (
              <span key={i} style={{ display: "inline-block", background: fondo, color: letra, fontFamily: ANTON, fontSize: 110 * (c.tamano || 1),
                lineHeight: 1.05, padding: "4px 22px", textTransform: "uppercase", boxShadow: "8px 8px 0 rgba(0,0,0,.25)",
                opacity: v > 0 ? 1 : 0, transform: `translateY(${(1 - v) * 40}px) rotate(${giro}deg)` }}>{p}</span>
            );
          })}
        </div>
      </En>
    );
  }
  if (estilo === "maquina") {
    const n = Math.floor(interpolate(f, [0, Math.min(dur - 6, (c.texto || "").length * 1.4)], [0, (c.texto || "").length], clamp));
    return (
      <En x={c.x} y={c.y ?? 0.45}>
        <div style={{ width: 1600, textAlign: "center", fontFamily: MONT, fontWeight: 900, fontSize: t * 0.8, color: "#fff",
          ...contorno(8), textShadow: SOMBRA, opacity: sale }}>
          {(c.texto || "").slice(0, n)}<span style={{ opacity: f % 16 < 8 ? 1 : 0, color: acento }}>|</span>
        </div>
      </En>
    );
  }
  return (
    <En x={c.x} y={c.y ?? 0.45}>
      <div style={{ width: lado(c) ? 900 : 1650, textAlign: "center", lineHeight: 1.05, opacity: sale }}>
        {palabras.map((p, i) => {
          const s = spring({ frame: f - i * (estilo === "golpe" ? 5 : 3), fps, config: { damping: estilo === "golpe" ? 8 : 11, stiffness: 200 } });
          const marcada = /[$%!¡?¿0-9]/.test(p) || i === palabras.length - 1;
          const escala = estilo === "golpe" ? 2.2 - 1.2 * s : 0.4 + 0.6 * s;
          return (
            <span key={i} style={{ display: "inline-block", margin: "0 16px", fontFamily: LUCK, fontSize: t,
              color: marcada ? c.color || acento : "#fff", ...contorno(9), textShadow: SOMBRA, opacity: Math.min(1, s * 1.4),
              transform: `translateY(${(1 - s) * 70}px) scale(${escala}) rotate(${(1 - s) * -8}deg)` }}>{p}</span>
          );
        })}
      </div>
    </En>
  );
};

const TituloSeccion: React.FC<P> = ({ c, dur, acento }) => {
  const { f, fps, entra, sale } = useCapa(dur);
  const barra = interpolate(f, [0, 12], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
  const t2 = spring({ frame: f - 6, fps, config: { damping: 12 } });
  return (
    <AbsoluteFill style={{ opacity: sale }}>
      <div style={{ position: "absolute", left: 0, top: "38%", height: "24%", width: `${barra * 100}%`, background: acento,
        transform: "skewY(-3deg)", boxShadow: SOMBRA }} />
      <En y={0.5}>
        <div style={{ display: "flex", alignItems: "center", gap: 40, transform: `scale(${0.6 + 0.4 * entra})` }}>
          {c.texto ? <div style={{ fontFamily: LUCK, fontSize: 230, color: "#fff", ...contorno(12), textShadow: SOMBRA }}>{c.texto}</div> : null}
          <div style={{ fontFamily: LUCK, fontSize: 120, color: "#111", opacity: t2, transform: `translateX(${(1 - t2) * 200}px)`,
            maxWidth: 1300, lineHeight: 1 }}>{c.titulo}</div>
        </div>
      </En>
    </AbsoluteFill>
  );
};

const Dato: React.FC<P> = ({ c, dur, acento }) => {
  const { f, entra, sale } = useCapa(dur);
  const n = interpolate(f, [0, Math.max(8, Math.min(dur - 10, 36))], [0, c.numero ?? 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  const numero = n.toLocaleString("es-MX", { minimumFractionDigits: c.decimales || 0, maximumFractionDigits: c.decimales || 0 });
  return (
    <En x={c.x} y={c.y ?? 0.45}>
      <div style={{ textAlign: "center", opacity: sale, transform: `scale(${(0.4 + 0.6 * entra) * (c.tamano || 1)})` }}>
        <div style={{ fontFamily: LUCK, fontSize: 260, color: c.color || acento, ...contorno(14), textShadow: SOMBRA, lineHeight: 1 }}>
          {c.prefijo || ""}{numero}{c.sufijo || ""}
        </div>
        {c.texto ? <div style={{ marginTop: 24, display: "inline-block", fontFamily: MONT, fontWeight: 900, fontSize: 64, color: "#111",
          background: "#fff", padding: "10px 34px", borderRadius: 18, boxShadow: SOMBRA }}>{c.texto}</div> : null}
      </div>
    </En>
  );
};

const Celular: React.FC<P> = ({ c, dur }) => {
  const { f, fps, entra, sale } = useCapa(dur);
  const { height } = useVideoConfig();
  const alto = height * 0.86 * (c.tamano || 1);
  const ancho = alto * 0.49;
  const esVideo = /\.(mp4|mov|webm|mkv)$/i.test(c.archivo || "");
  const flota = Math.sin(f / (fps * 0.9)) * 8;
  return (
    <En x={c.x ?? 0.5} y={0.5} style={{ opacity: sale }}>
      <div style={{ width: ancho, height: alto, borderRadius: alto * 0.07, background: "#0b0b0f", padding: alto * 0.018,
        boxShadow: `0 0 0 6px #2a2a33, ${SOMBRA}`, transform: `translateY(${(1 - entra) * height + flota}px) rotate(${(c.angulo ?? 0) * (1 - entra) + (c.angulo ?? 0) * 0.2}deg)` }}>
        <div style={{ width: "100%", height: "100%", borderRadius: alto * 0.055, overflow: "hidden", background: "#000", position: "relative" }}>
          {c.archivo ? (esVideo
            ? <OffthreadVideo src={src(c.archivo)} muted startFrom={Math.round((c.numero || 0) * fps)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
            : <Img src={src(c.archivo)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />) : null}
          <div style={{ position: "absolute", top: alto * 0.012, left: "50%", width: ancho * 0.3, height: alto * 0.028, borderRadius: 99,
            background: "#0b0b0f", transform: "translateX(-50%)" }} />
        </div>
      </div>
    </En>
  );
};

// palabra encerrada con un círculo rojo que se dibuja (chat «oscuro»)
const Encierra: React.FC<{ texto: string; palabra?: string; desde: number; f: number }> = ({ texto, palabra, desde, f }) => {
  const k = palabra ? texto.toLowerCase().indexOf(palabra.toLowerCase()) : -1;
  if (k < 0 || !palabra) return <>{texto}</>;
  const traza = interpolate(f, [desde, desde + 12], [1, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <>
      {texto.slice(0, k)}
      <span style={{ position: "relative", display: "inline-block" }}>
        {texto.slice(k, k + palabra.length)}
        <svg viewBox="0 0 100 40" preserveAspectRatio="none" style={{ position: "absolute", left: "-14%", top: "-40%", width: "128%", height: "180%", overflow: "visible" }}>
          <ellipse cx="50" cy="20" rx="48" ry="17" fill="none" stroke="#E63946" strokeWidth="6" strokeLinecap="round" pathLength={1}
            strokeDasharray="1" strokeDashoffset={traza} />
        </svg>
      </span>
      {texto.slice(k + palabra.length)}
    </>
  );
};

// 📱 el cel del estilo «Cuida Tu Lana»: siempre al centro; lo que muestra cambia según lo que se dice
const MarcoCel: React.FC<{ c: Capa; entra: number; sale: number; children: React.ReactNode }> = ({ c, entra, sale, children }) => {
  const { height } = useVideoConfig();
  const alto = height * 0.9 * (c.tamano || 1);
  return (
    <En x={c.x ?? 0.5} y={0.5} style={{ opacity: c.fijo ? 1 : sale }}>
      <div style={{ width: alto * 0.5, height: alto, borderRadius: 60, background: "#0b141a", border: "18px solid #1f1f24",
        boxShadow: "0 40px 90px rgba(0,0,0,.6)", overflow: "hidden", display: "flex", flexDirection: "column",
        transform: c.fijo ? "none" : `translateY(${(1 - entra) * 300}px)` }}>
        <div style={{ background: "#202c33", color: "#e9edef", fontFamily: MONT, fontWeight: 800, fontSize: 30, padding: "26px 28px",
          display: "flex", alignItems: "center", gap: 16, flex: "none" }}>
          {c.icono ? <Img src={src(c.icono)} style={{ width: 54, height: 54, borderRadius: 14, objectFit: "cover" }} />
            : <div style={{ width: 54, height: 54, borderRadius: 14, background: "#3b4a54", display: "grid", placeItems: "center", fontSize: 30 }}>📱</div>}
          <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.nombre || "App"}</span>
        </div>
        <div style={{ flex: 1, padding: 26, display: "flex", flexDirection: "column", gap: 22, position: "relative" }}>{children}</div>
      </div>
    </En>
  );
};

const Estrellas: React.FC<{ n: number; tam: number }> = ({ n, tam }) => (
  <span style={{ fontSize: tam, letterSpacing: 2 }}>
    {[1, 2, 3, 4, 5].map((k) => <span key={k} style={{ color: k <= n ? (n <= 2 ? "#ff5b5b" : "#FFD60A") : "#3b4a54" }}>★</span>)}
  </span>
);

const Pantalla: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, fps, entra, sale } = useCapa(dur);
  const modo = c.estilo || "dato";
  if (modo === "resenas") {  // ⭐ reseñas reales que se escriben solas, una tras otra
    const lista = (c.resenas || []).slice(0, 3);
    const cada = Math.max(30, (dur - 10) / Math.max(1, lista.length));
    return (
      <MarcoCel c={c} entra={entra} sale={sale}>
        <div style={{ fontFamily: MONT, fontWeight: 800, fontSize: 30, color: "#8696a0", letterSpacing: 1 }}>RESEÑAS</div>
        {lista.map((r, k) => {
          const ini = 6 + k * cada;
          if (f < ini) return null;
          const s = spring({ frame: f - ini, fps, config: { damping: 14, stiffness: 200 } });
          const n = Math.floor(interpolate(f, [ini + 6, ini + 6 + Math.max(12, Math.min(cada - 8, r.texto.length * 0.7))], [0, r.texto.length], clamp));
          const marca = c.resaltar && r.texto.toLowerCase().includes(c.resaltar.toLowerCase()) && n >= r.texto.length;
          return (
            <div key={k} style={{ background: "#16232b", borderRadius: 22, padding: "20px 22px", transform: `scale(${s})`, transformOrigin: "left top",
              opacity: k < lista.length - 1 && f > ini + cada ? 0.55 : 1 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 10 }}>
                <div style={{ width: 48, height: 48, borderRadius: 99, background: ["#7b5cff", "#00a884", "#ff7a59"][k % 3], color: "#fff",
                  fontFamily: MONT, fontWeight: 900, fontSize: 26, display: "grid", placeItems: "center" }}>{(r.usuario || "U").slice(0, 1).toUpperCase()}</div>
                <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 26, color: "#e9edef", overflow: "hidden", whiteSpace: "nowrap", textOverflow: "ellipsis" }}>{r.usuario || "Usuario"}</div>
              </div>
              {r.estrellas ? <Estrellas n={Math.round(r.estrellas)} tam={34} /> : null}
              <div style={{ fontFamily: MONT, fontWeight: 600, fontSize: 30, color: "#e9edef", lineHeight: 1.3, marginTop: 8 }}>
                {marca ? <Encierra texto={r.texto} palabra={c.resaltar} desde={ini + 6 + Math.min(cada - 8, r.texto.length * 0.7)} f={f} />
                  : r.texto.slice(0, n)}
              </div>
            </div>
          );
        })}
      </MarcoCel>
    );
  }
  if (modo === "app") {  // 🛒 la ficha de la app (solo los datos que de verdad vienen)
    const s = spring({ frame: f - 4, fps, config: { damping: 12 } });
    return (
      <MarcoCel c={c} entra={entra} sale={sale}>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 26, marginTop: 40, transform: `scale(${s})` }}>
          {c.icono ? <Img src={src(c.icono)} style={{ width: 220, height: 220, borderRadius: 48, objectFit: "cover", boxShadow: "0 20px 40px rgba(0,0,0,.5)" }} /> : null}
          <div style={{ fontFamily: MONT, fontWeight: 900, fontSize: 44, color: "#fff", textAlign: "center", lineHeight: 1.15 }}>{c.nombre}</div>
          {c.estrellas ? <div style={{ display: "flex", alignItems: "center", gap: 12 }}><Estrellas n={Math.round(c.estrellas)} tam={46} />
            <span style={{ fontFamily: MONT, fontWeight: 800, fontSize: 40, color: "#e9edef" }}>{c.estrellas.toFixed(1)}</span></div> : null}
          {c.texto ? <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 34, color: "#8696a0", textAlign: "center" }}>{c.texto}</div> : null}
          <div style={{ marginTop: 20, background: "#00a884", color: "#fff", fontFamily: MONT, fontWeight: 900, fontSize: 36, padding: "18px 70px", borderRadius: 20 }}>Instalar</div>
        </div>
      </MarcoCel>
    );
  }
  if (modo === "alerta") {  // ⚠️ notificación de peligro que llega vibrando
    const s = spring({ frame: f - 6, fps, config: { damping: 9, stiffness: 240 } });
    const vibra = f > 6 && f < 22 ? Math.sin(f * 3) * 10 : 0;
    return (
      <MarcoCel c={c} entra={entra} sale={sale}>
        <div style={{ marginTop: 30, background: "#2a0f12", border: `4px solid ${peligro}`, borderRadius: 28, padding: "30px 28px",
          transform: `translateX(${vibra}px) scale(${s})`, boxShadow: `0 0 40px ${peligro}55` }}>
          <div style={{ fontFamily: ANTON, fontSize: 64, color: peligro, lineHeight: 1 }}>⚠️ {c.titulo || "CUIDADO"}</div>
          <div style={{ fontFamily: MONT, fontWeight: 800, fontSize: 38, color: "#fff", lineHeight: 1.25, marginTop: 16 }}>{c.texto}</div>
        </div>
      </MarcoCel>
    );
  }
  // 📊 el dato en grande, como pantalla de banco/calculadora
  const s = spring({ frame: f - 6, fps, config: { damping: 11, stiffness: 220 } });
  return (
    <MarcoCel c={c} entra={entra} sale={sale}>
      <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "center", gap: 20, textAlign: "center" }}>
        {c.titulo ? <div style={{ fontFamily: MONT, fontWeight: 800, fontSize: 32, color: "#8696a0", letterSpacing: 1 }}>{c.titulo.toUpperCase()}</div> : null}
        <div style={{ fontFamily: ANTON, fontSize: 108, lineHeight: 1, color: "#FFD60A", transform: `scale(${s})`, textTransform: "uppercase" }}>{c.texto}</div>
      </div>
    </MarcoCel>
  );
};

const Chat: React.FC<P> = ({ c, dur }) => {
  const { f, fps, entra, sale } = useCapa(dur);
  const msgs = c.mensajes || [];
  const cada = Math.max(10, Math.min(45, (dur - 12) / Math.max(1, msgs.length)));
  const visibles = msgs.filter((_, i) => f >= 6 + i * cada);
  const { height } = useVideoConfig();
  if (c.estilo === "oscuro") {  // 📱 el cel al centro, modo oscuro, mensajes uno por uno (estilo «chat en pantalla»)
    const alto = height * 0.9 * (c.tamano || 1);
    const ultimo = msgs.length - 1;
    return (
      <En x={c.x ?? 0.5} y={0.5} style={{ opacity: sale }}>
        <div style={{ width: alto * 0.5, height: alto, borderRadius: 60, background: "#0b141a", border: "18px solid #1f1f24",
          boxShadow: "0 40px 90px rgba(0,0,0,.7)", overflow: "hidden", display: "flex", flexDirection: "column",
          transform: `translateY(${(1 - entra) * 300}px)` }}>
          <div style={{ background: "#202c33", color: "#e9edef", fontFamily: MONT, fontWeight: 800, fontSize: 30, padding: "28px 30px",
            display: "flex", alignItems: "center", gap: 16 }}>
            <div style={{ width: 52, height: 52, borderRadius: 99, background: "#3b4a54", display: "grid", placeItems: "center", fontSize: 28 }}>👤</div>
            {c.nombre || c.titulo || "Número desconocido"}
          </div>
          <div style={{ flex: 1, padding: 26, display: "flex", flexDirection: "column", justifyContent: "flex-start", gap: 20 }}>
            {visibles.slice(-5).map((m) => {
              const k = msgs.indexOf(m);
              const s = spring({ frame: f - 6 - k * cada, fps, config: { damping: 11, stiffness: 240, mass: 0.6 } });
              const yo = m.de === "yo";
              // el círculo va en el último mensaje de ellos que trae la palabra
              const marca = c.resaltar && !yo && m.texto.toLowerCase().includes(c.resaltar.toLowerCase())
                && !msgs.slice(k + 1).some((x) => x.de !== "yo" && x.texto.toLowerCase().includes((c.resaltar || "").toLowerCase()));
              return (
                <div key={k} style={{ alignSelf: yo ? "flex-end" : "flex-start", maxWidth: "88%", background: yo ? "#005c4b" : "#202c33",
                  borderRadius: 22, padding: "16px 22px", fontFamily: MONT, fontWeight: 600, fontSize: 36, color: "#e9edef", lineHeight: 1.3,
                  transform: `scale(${s})`, transformOrigin: yo ? "right top" : "left top", opacity: k < ultimo - 4 ? 0.6 : 1 }}>
                  {marca ? <Encierra texto={m.texto} palabra={c.resaltar} desde={6 + k * cada + 10} f={f} /> : m.texto}
                </div>
              );
            })}
          </div>
        </div>
      </En>
    );
  }
  return (
    <En x={c.x ?? 0.5} y={0.5} style={{ opacity: sale }}>
      <div style={{ width: 900, minHeight: 420, borderRadius: 40, overflow: "hidden", background: "#efeae2", boxShadow: SOMBRA,
        transform: `scale(${(0.5 + 0.5 * entra) * (c.tamano || 1)})`, display: "flex", flexDirection: "column" }}>
        <div style={{ background: "#075e54", color: "#fff", padding: "26px 34px", fontFamily: MONT, fontWeight: 800, fontSize: 40,
          display: "flex", alignItems: "center", gap: 20 }}>
          <div style={{ width: 70, height: 70, borderRadius: 99, background: "#cfd8dc", display: "grid", placeItems: "center", fontSize: 40 }}>👤</div>
          {c.nombre || c.titulo || "Desconocido"}
        </div>
        <div style={{ flex: 1, padding: 30, display: "flex", flexDirection: "column", justifyContent: "flex-end", gap: 18,
          minHeight: 300 }}>
          {visibles.slice(-6).map((m, i, arr) => {
            const k = msgs.indexOf(m);
            const s = spring({ frame: f - 6 - k * cada, fps, config: { damping: 14, stiffness: 200 } });
            const yo = m.de === "yo";
            return (
              <div key={k} style={{ alignSelf: yo ? "flex-end" : "flex-start", maxWidth: "82%", background: yo ? "#d9fdd3" : "#fff",
                borderRadius: 22, padding: "18px 26px", fontFamily: MONT, fontWeight: 700, fontSize: 46, color: "#111", lineHeight: 1.25,
                boxShadow: "0 2px 0 rgba(0,0,0,.12)", transform: `scale(${s}) translateY(${(1 - s) * 40}px)`,
                transformOrigin: yo ? "right bottom" : "left bottom", opacity: i < arr.length - 4 ? 0.6 : 1 }}>{m.texto}</div>
            );
          })}
        </div>
      </div>
    </En>
  );
};

const Resena: React.FC<P> = ({ c, dur, acento }) => {
  const { f, entra, sale } = useCapa(dur);
  const texto = c.texto || "";
  const n = Math.floor(interpolate(f, [8, Math.max(9, Math.min(dur - 10, 8 + texto.length * 0.9))], [0, texto.length], clamp));
  const estrellas = Math.max(0, Math.min(5, Math.round(c.estrellas ?? 1)));
  return (
    <En x={c.x} y={c.y ?? 0.5} style={{ opacity: sale }}>
      <div style={{ width: lado(c) ? 600 : 1300, background: "#fff", borderRadius: 34, padding: lado(c) ? "28px 32px" : "40px 50px", boxShadow: SOMBRA,
        transform: `translateX(${(1 - entra) * 900}px) rotate(${(1 - entra) * 6 - 1.5}deg)` }}>
        <div style={{ display: "flex", alignItems: "center", gap: 22, fontFamily: MONT, fontWeight: 800, fontSize: lado(c) ? 30 : 40, color: "#333", flexWrap: "wrap" }}>
          <div style={{ width: 74, height: 74, borderRadius: 99, background: acento, display: "grid", placeItems: "center", fontSize: 40 }}>
            {(c.usuario || "U").slice(0, 1).toUpperCase()}</div>
          {c.usuario || "Usuario"}
          <span style={{ marginLeft: "auto", fontSize: lado(c) ? 40 : 54, letterSpacing: 4 }}>
            {"★★★★★".slice(0, estrellas)}<span style={{ color: "#ccc" }}>{"★★★★★".slice(estrellas)}</span></span>
        </div>
        <div style={{ marginTop: 24, fontFamily: MONT, fontWeight: 600, fontSize: lado(c) ? 34 : 48, color: "#111", lineHeight: 1.3 }}>
          “{texto.slice(0, n)}{n < texto.length ? "▌" : "”"}</div>
      </div>
    </En>
  );
};

const Lista: React.FC<P> = ({ c, dur, acento }) => {
  const { f, fps, entra, sale } = useCapa(dur);
  const items = c.textos || [];
  const cada = Math.max(8, Math.min(40, (dur - 10) / Math.max(1, items.length)));
  return (
    <En x={c.x} y={c.y ?? 0.5} style={{ opacity: sale }}>
      <div style={{ width: lado(c) ? 820 : 1400, transform: `scale(${0.7 + 0.3 * entra})` }}>
        {c.titulo ? <div style={{ fontFamily: LUCK, fontSize: 96, color: c.color || acento, ...contorno(8), textShadow: SOMBRA, marginBottom: 20 }}>{c.titulo}</div> : null}
        {items.map((it, i) => {
          const s = spring({ frame: f - 6 - i * cada, fps, config: { damping: 13 } });
          return (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 26, margin: "16px 0", opacity: s,
              transform: `translateX(${(1 - s) * -300}px)` }}>
              <div style={{ minWidth: 86, height: 86, borderRadius: 22, background: c.color || acento, display: "grid", placeItems: "center",
                fontFamily: LUCK, fontSize: 54, color: "#111", boxShadow: SOMBRA }}>{c.estilo === "check" ? "✓" : c.estilo === "x" ? "✕" : i + 1}</div>
              <div style={{ fontFamily: MONT, fontWeight: 900, fontSize: 60, color: "#fff", ...contorno(7), textShadow: SOMBRA }}>{it}</div>
            </div>
          );
        })}
      </div>
    </En>
  );
};

const Comparativa: React.FC<P> = ({ c, dur, acento2, peligro }) => {
  const { f, fps, entra, sale } = useCapa(dur);
  const col = (lado: { titulo: string; puntos: string[] } | undefined, color: string, k: number) => {
    const s = spring({ frame: f - k * 10, fps, config: { damping: 13 } });
    const pts = lado?.puntos || [];
    return (
      <div style={{ flex: 1, alignSelf: "center", background: "#fff", borderRadius: 34, overflow: "hidden", boxShadow: SOMBRA, opacity: s,
        transform: `translateY(${(1 - s) * 300}px)` }}>
        <div style={{ background: color, padding: "26px 30px", fontFamily: LUCK, fontSize: 84, color: "#fff", textAlign: "center", ...contorno(4) }}>
          {lado?.titulo}</div>
        <div style={{ padding: "26px 40px 34px" }}>
          {pts.map((p, i) => {
            const v = interpolate(f, [16 + k * 10 + i * 12, 24 + k * 10 + i * 12], [0, 1], clamp);
            return <div key={i} style={{ fontFamily: MONT, fontWeight: 900, fontSize: 58, color: "#111", margin: "20px 0", opacity: v,
              transform: `translateX(${(1 - v) * 40}px)` }}>{k === 0 ? "✓" : "✕"} {p}</div>;
          })}
        </div>
      </div>
    );
  };
  return (
    <AbsoluteFill style={{ padding: "110px 120px", display: "flex", flexDirection: "row", gap: 60, opacity: sale,
      transform: `scale(${0.85 + 0.15 * entra})` }}>
      {col(c.izquierda, acento2, 0)}
      <div style={{ alignSelf: "center", fontFamily: LUCK, fontSize: 120, color: "#fff", ...contorno(10) }}>VS</div>
      {col(c.derecha, peligro, 1)}
    </AbsoluteFill>
  );
};

const Alerta: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, entra, sale } = useCapa(dur);
  const late = 1 + 0.04 * Math.sin(f / 3);
  return (
    <AbsoluteFill style={{ opacity: sale }}>
      <AbsoluteFill style={{ boxShadow: `inset 0 0 ${120 + 60 * Math.abs(Math.sin(f / 5))}px ${peligro}` }} />
      <En y={c.y ?? 0.5}>
        <div style={{ display: "flex", alignItems: "center", gap: 30, background: c.color || peligro, padding: "30px 60px", borderRadius: 26,
          boxShadow: `0 0 0 8px #fff, ${SOMBRA}`, transform: `scale(${(0.3 + 0.7 * entra) * late}) rotate(-2deg)` }}>
          <span style={{ fontSize: 120 }}>⚠️</span>
          <span style={{ fontFamily: LUCK, fontSize: 130, color: "#fff", ...contorno(8), whiteSpace: "nowrap" }}>{c.texto || "¡CUIDADO!"}</span>
        </div>
      </En>
    </AbsoluteFill>
  );
};

const Sello: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, fps, sale } = useCapa(dur);
  const s = spring({ frame: f, fps, config: { damping: 9, stiffness: 260, mass: 0.6 } });
  const color = c.color || peligro;
  if (c.estilo === "goma") {  // 🕵️ sello de goma gastado (CERRADO, QUIEBRA, CASO CERRADO): cae de golpe
    const g = spring({ frame: f, fps, config: { damping: 14, stiffness: 320, mass: 0.8 } });
    return (
      <En x={c.x ?? 0.5} y={c.y ?? 0.5} style={{ opacity: sale }}>
        <div style={{ border: `9px solid ${color}`, outline: `4px solid ${color}`, outlineOffset: 7, padding: "6px 44px 10px", background: "rgba(251,248,240,.93)",
          fontFamily: ANTON, fontSize: 140 * (c.tamano || 1), lineHeight: 1.1, color, letterSpacing: 6, textTransform: "uppercase", whiteSpace: "nowrap",
          transform: `rotate(${c.angulo ?? -9}deg) scale(${2 - g})`, opacity: Math.min(1, g * 2.5), boxShadow: "0 16px 34px rgba(0,0,0,.4)",
          WebkitMaskImage: "repeating-linear-gradient(-32deg, #000 0px, #000 9px, rgba(0,0,0,.55) 10px, rgba(0,0,0,.55) 12px, #000 13px, #000 23px)" }}>
          {c.texto || "CERRADO"}</div>
      </En>
    );
  }
  return (
    <En x={c.x ?? 0.5} y={c.y ?? 0.5} style={{ opacity: sale }}>
      <div style={{ border: `16px solid ${color}`, borderRadius: 30, padding: "20px 60px", fontFamily: LUCK, fontSize: 170 * (c.tamano || 1),
        color, transform: `rotate(${c.angulo ?? -12}deg) scale(${2.6 - 1.6 * s})`, opacity: Math.min(1, s * 2), background: "rgba(255,255,255,.88)",
        boxShadow: SOMBRA, whiteSpace: "nowrap" }}>{c.texto || "ESTAFA"}</div>
    </En>
  );
};

const Imagen: React.FC<P> = ({ c, dur }) => {
  const { f, fps, entra, sale } = useCapa(dur);
  const { width } = useVideoConfig();
  const ancho = width * 0.42 * (c.tamano || 1);
  const izq = (c.lado || (c.x !== undefined && c.x < 0.5 ? "izquierda" : "derecha")) === "izquierda";
  return (
    <En x={c.x ?? (izq ? 0.27 : 0.73)} y={c.y ?? 0.5} style={{ opacity: sale }}>
      <Img src={src(c.archivo)} style={{ width: ancho, borderRadius: 28, border: "10px solid #fff", boxShadow: SOMBRA,
        transform: `translateX(${(1 - entra) * (izq ? -width : width)}px) rotate(${(izq ? -3 : 3) + Math.sin(f / (fps * 1.2)) * 1}deg)` }} />
    </En>
  );
};

const Mascota: React.FC<P> = ({ c, dur }) => {
  const { f, fps, entra, sale } = useCapa(dur);
  const { height } = useVideoConfig();
  const der = (c.lado || "derecha") === "derecha";
  const brinco = Math.abs(Math.sin(f / (fps * 0.28))) * 14;
  return (
    <div style={{ position: "absolute", bottom: -10, [der ? "right" : "left"]: 30, opacity: sale,
      transform: `translateY(${(1 - entra) * 500 - brinco}px) rotate(${Math.sin(f / 6) * 3}deg)` } as React.CSSProperties}>
      <Img src={src(c.archivo)} style={{ height: height * 0.5 * (c.tamano || 1), filter: c.estilo === "estampa"  // 🏷️ calcomanía: borde blanco
        ? "drop-shadow(7px 0 0 #fff) drop-shadow(-7px 0 0 #fff) drop-shadow(0 7px 0 #fff) drop-shadow(0 -7px 0 #fff) drop-shadow(10px 12px 0 rgba(0,0,0,.25))"
        : "drop-shadow(0 12px 18px rgba(0,0,0,.5))",
        transform: der ? "none" : "scaleX(-1)" }} />
      {c.texto ? (
        <div style={{ position: "absolute", top: -40, [der ? "right" : "left"]: "70%", background: "#fff", borderRadius: 30,
          padding: "18px 28px", fontFamily: MONT, fontWeight: 900, fontSize: 44, color: "#111", whiteSpace: "nowrap", boxShadow: SOMBRA,
          transform: `scale(${entra})` } as React.CSSProperties}>{c.texto}</div>
      ) : null}
    </div>
  );
};

const Emoji: React.FC<P> = ({ c, dur }) => {
  const { f, entra, sale } = useCapa(dur);
  return (
    <En x={c.x ?? 0.8} y={c.y ?? 0.3}>
      <div style={{ fontSize: 200 * (c.tamano || 1), opacity: sale, transform: `scale(${entra}) rotate(${Math.sin(f / 4) * 10}deg)`,
        filter: "drop-shadow(0 10px 12px rgba(0,0,0,.5))" }}>{c.texto}</div>
    </En>
  );
};

const Flecha: React.FC<P> = ({ c, dur, acento }) => {
  const { f, sale } = useCapa(dur);
  const largo = 280 * (c.tamano || 1);
  const dibuja = interpolate(f, [0, 10], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
  const ang = c.angulo ?? 200;
  const vaiven = 14 * Math.sin(f / 5);
  const color = c.color || acento;
  return (
    <En x={c.x} y={c.y}>
      <svg width={largo * 2 + 80} height={largo * 2 + 80} style={{ overflow: "visible", opacity: sale }}
        viewBox={`${-largo - 40} ${-largo - 40} ${largo * 2 + 80} ${largo * 2 + 80}`}>
        <g transform={`rotate(${ang + 180}) translate(${vaiven}, 0)`}>
          <line x1={-largo - 30} y1={0} x2={-largo - 30 + largo * dibuja} y2={0} stroke="#000" strokeWidth={36} strokeLinecap="round" />
          <line x1={-largo - 30} y1={0} x2={-largo - 30 + largo * dibuja} y2={0} stroke={color} strokeWidth={22} strokeLinecap="round" />
          {dibuja > 0.9 ? <polygon points="-30,0 -105,-58 -105,58" fill={color} stroke="#000" strokeWidth={8} strokeLinejoin="round" /> : null}
        </g>
      </svg>
    </En>
  );
};

const Circulo: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, sale } = useCapa(dur);
  const r = 180 * (c.tamano || 1);
  const total = 2 * Math.PI * r;
  const dibuja = interpolate(f, [0, 14], [0, 1], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  return (
    <En x={c.x} y={c.y}>
      <svg width={r * 2 + 60} height={r * 2 + 60} style={{ opacity: sale, overflow: "visible" }}>
        <ellipse cx={r + 30} cy={r + 30} rx={r} ry={r * 0.82} fill="none" stroke={c.color || peligro} strokeWidth={18} strokeLinecap="round"
          strokeDasharray={total} strokeDashoffset={total * (1 - dibuja)} transform={`rotate(-100 ${r + 30} ${r + 30})`}
          style={{ filter: "drop-shadow(0 4px 6px rgba(0,0,0,.6))" }} />
      </svg>
    </En>
  );
};

const Cintillo: React.FC<P> = ({ c, dur, acento }) => {
  const { entra, sale } = useCapa(dur);
  return (
    <div style={{ position: "absolute", left: 80, bottom: 150, opacity: sale, transform: `translateX(${(1 - entra) * -1200}px)` }}>
      <div style={{ display: "inline-block", background: c.color || acento, padding: "14px 30px", fontFamily: MONT, fontWeight: 900, fontSize: 50,
        color: "#111", borderRadius: "16px 16px 0 0" }}>{c.titulo || ""}</div>
      <div style={{ background: "#fff", padding: "16px 30px", fontFamily: MONT, fontWeight: 800, fontSize: 44, color: "#111",
        borderRadius: "0 16px 16px 16px", boxShadow: SOMBRA }}>{c.texto}</div>
    </div>
  );
};

// 📝 notita amarilla pegada, escrita con plumón
const Nota: React.FC<P> = ({ c, dur }) => {
  const { f, sale } = useCapa(dur);
  const v = Math.min(1, Math.floor(f / 3) / 3);
  return (
    <En x={c.x ?? 0.8} y={c.y ?? 0.3}>
      <div style={{ width: 520 * (c.tamano || 1), background: "#fff59d", padding: "40px 38px", fontFamily: MARKER, fontSize: 46 * (c.tamano || 1),
        lineHeight: 1.25, color: "#222", boxShadow: "0 20px 30px rgba(0,0,0,.25)", opacity: (v > 0 ? 1 : 0) * sale,
        transform: `rotate(${c.angulo ?? 4}deg) scale(${0.85 + 0.15 * v})` }}>{c.texto}</div>
    </En>
  );
};

// 🖍️ rayón de plumón rojo que se dibuja (subrayar o tachar)
const Raya: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, sale } = useCapa(dur);
  const traza = interpolate(f, [0, 12], [1, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  const ancho = 700 * (c.tamano || 1);
  return (
    <En x={c.x ?? 0.5} y={c.y ?? 0.6}>
      <svg width={ancho} height={60} viewBox="0 0 300 30" preserveAspectRatio="none" style={{ overflow: "visible", opacity: sale,
        transform: `rotate(${c.angulo ?? -3}deg)` }}>
        <path d="M5 18 C 80 8, 160 26, 295 12" fill="none" stroke={c.color || peligro} strokeWidth={7} strokeLinecap="round"
          pathLength={1} strokeDasharray="1" strokeDashoffset={traza} />
      </svg>
    </En>
  );
};

// ================= 🕵️ piezas del estilo documental (¿Quién MATÓ a…?) =================
const suave = (f: number, a: number, b: number) => interpolate(f, [a, b], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });

// el fondo de un tramo: entra de corte o con un barrido rápido desenfocado (como paneo de cámara)
const FondoCapa: React.FC<P> = ({ c, dur, acento }) => {
  const f = useCurrentFrame();
  const p = c.estilo === "barrido" ? 1 - suave(f, 0, 8) : 0;
  return (
    <AbsoluteFill style={{ transform: `translateX(${p * 100}%)`, filter: p > 0.02 ? `blur(${Math.round(p * 22)}px)` : undefined }}>
      <FondoEscena fondo={c.fondo} dur={dur} acento={acento} />
    </AbsoluteFill>
  );
};

// foto recortada con borde blanco (o en blanco y negro con borde rojo: personas) y sombra; flota tantito
const Recorte: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, fps, sale } = useCapa(dur);
  const { width, height } = useVideoConfig();
  const s = spring({ frame: f, fps, config: { damping: 12, stiffness: 180, mass: 0.7 } });
  const dir = c.lado === "izquierda" ? -1 : c.lado === "derecha" ? 1 : 0;
  const ang = c.angulo ?? ((c.x ?? 0.5) < 0.5 ? -3 : 3);
  const bn = c.estilo === "bn";
  const flota = Math.sin(f / (fps * 1.5)) * 6;
  const mueve = dir ? `translateX(${(1 - s) * dir * width * 0.7}px)` : `scale(${0.55 + 0.45 * s})`;
  return (
    <En x={c.x ?? 0.5} y={c.y ?? 0.55} style={{ opacity: sale * Math.min(1, s * 2.5) }}>
      <div style={{ position: "relative", transform: `${mueve} translateY(${flota}px) rotate(${ang * (1 + (1 - s))}deg)` }}>
        <Img src={src(c.archivo)} style={{ display: "block", height: height * (c.tamano || 0.55), maxWidth: width * 0.52, objectFit: "cover",
          border: `${bn ? 9 : 14}px solid ${bn ? peligro : "#fff"}`, boxShadow: "0 20px 44px rgba(0,0,0,.45), 0 4px 10px rgba(0,0,0,.3)",
          filter: bn ? "grayscale(1) contrast(1.15)" : "saturate(1.08) contrast(1.04)" }} />
        {c.texto ? (
          <div style={{ position: "absolute", bottom: -30, left: "50%", transform: `translateX(-50%) rotate(${-ang * 0.6}deg)`, background: "#fff",
            color: "#111", fontFamily: ARCHIVO, fontSize: 32, padding: "8px 22px", whiteSpace: "nowrap", textTransform: "uppercase",
            boxShadow: "0 6px 14px rgba(0,0,0,.35)", opacity: suave(f, 8, 14) }}>{c.texto}</div>
        ) : null}
      </div>
    </En>
  );
};

// cifra gorda blanca con contorno rojo y relieve; cuenta desde 0 (o sale fija si es un año) + etiqueta roja
const Cifra: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, fps, sale } = useCapa(dur);
  const s = spring({ frame: f, fps, config: { damping: 10, stiffness: 210, mass: 0.7 } });
  const rojo = c.color || peligro;
  const n = c.contar === false ? (c.numero ?? 0)
    : interpolate(f, [0, Math.max(8, Math.min(dur - 10, 32))], [0, c.numero ?? 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  const numero = c.numero === undefined ? (c.texto || "")
    : c.contar === false ? String(Math.round(n))
    : n.toLocaleString("es-MX", { minimumFractionDigits: c.decimales || 0, maximumFractionDigits: c.decimales || 0 });
  const tam = 230 * (c.tamano || 1);
  const relieve = Array.from({ length: 10 }, (_, i) => `${i + 1}px ${i + 1}px 0 #3a0508`).join(", ");
  const et = spring({ frame: f - 12, fps, config: { damping: 9, stiffness: 260, mass: 0.5 } });
  return (
    <En x={c.x ?? 0.5} y={c.y ?? 0.3} style={{ opacity: sale }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", transform: `scale(${1.6 - 0.6 * s})`, opacity: Math.min(1, s * 2) }}>
      <div style={{ display: "flex", alignItems: "center", gap: 34 }}>
        {c.titulo ? <span style={{ fontFamily: ARCHIVO, fontSize: tam * 0.42, color: "#fff", ...contorno(4, rojo),
          textShadow: "4px 4px 0 #3a0508, 0 14px 30px rgba(0,0,0,.4)", whiteSpace: "nowrap" }}>{c.titulo}</span> : null}
        <span style={{ fontFamily: ARCHIVO, fontSize: tam, lineHeight: 1, color: "#fff", ...contorno(7, rojo), whiteSpace: "nowrap",
          textShadow: `${relieve}, 0 26px 50px rgba(0,0,0,.45)` }}>{c.prefijo || ""}{numero}{c.sufijo || ""}</span>
      </div>
        {c.etiqueta ? (
          <div style={{ marginTop: 18, marginRight: -10, background: rojo, color: "#fff", fontFamily: ANTON, fontSize: 52,
            padding: "4px 22px 6px", textTransform: "uppercase", whiteSpace: "nowrap", boxShadow: "0 8px 18px rgba(0,0,0,.4)",
            transform: `rotate(-4deg) scale(${1.5 - 0.5 * et})`, opacity: f >= 12 ? Math.min(1, et * 2) : 0 }}>{c.etiqueta}</div>
        ) : null}
      </div>
    </En>
  );
};

// recorte de artículo: la cita REAL de la fuente en letra de periódico, subrayada con marcatexto palabra por palabra
const Articulo: React.FC<P> = ({ c, dur }) => {
  const { f, fps, sale } = useCapa(dur);
  const s = spring({ frame: f, fps, config: { damping: 14, stiffness: 150 } });
  const texto = c.texto || "";
  const ini = c.resaltar ? texto.toLowerCase().indexOf(c.resaltar.toLowerCase()) : -1;
  const largo = c.resaltar ? c.resaltar.length : 0;
  const marcadas = ini >= 0 ? texto.slice(ini, ini + largo).match(/\S+\s*/g) || [] : [];
  const zoom = 1 + 0.07 * interpolate(f, [0, dur], [0, 1], clamp);
  const ancho = 980 * (c.tamano || 1);
  const dientes = Array.from({ length: 41 }, (_, i) => `${100 - i * 2.5}% ${i % 2 ? 100 : 97.2 - (i * 7 % 3) * 0.6}%`).join(", ");
  let k = 0;
  return (
    <En x={c.x ?? 0.62} y={c.y ?? 0.5} style={{ opacity: sale }}>
      <div style={{ position: "relative", transform: `translateY(${(1 - s) * 760}px) rotate(${(c.angulo ?? -1.5) + (1 - s) * 7}deg) scale(${zoom})`,
        filter: "drop-shadow(0 24px 30px rgba(0,0,0,.35))" }}>
        <div style={{ width: ancho, background: "#fbfaf5", padding: "40px 54px 74px", clipPath: `polygon(0 0, 100% 0, ${dientes})` }}>
          <div style={{ display: "flex", alignItems: "center", gap: 16, borderBottom: "2px solid #e4e0d6", paddingBottom: 18, marginBottom: 26 }}>
            <div style={{ width: 46, height: 46, flex: "none", background: "#c8102e", color: "#fff", fontFamily: SERIF, fontWeight: 700, fontSize: 30,
              display: "grid", placeItems: "center" }}>{(c.nombre || "F").slice(0, 1).toUpperCase()}</div>
            <div style={{ fontFamily: MONT, fontWeight: 800, fontSize: 30, color: "#222", overflow: "hidden", whiteSpace: "nowrap", textOverflow: "ellipsis" }}>
              {c.titulo || c.nombre}</div>
          </div>
          <div style={{ fontFamily: SERIF, fontSize: 40 * (c.tamano || 1), lineHeight: 1.55, color: "#2b2b2b" }}>
            {ini < 0 ? texto : <>
              {texto.slice(0, ini)}
              {marcadas.map((w, i) => {
                const p = suave(f, 14 + k * 2.2, 20 + k++ * 2.2);
                return <span key={i} style={{ backgroundImage: "linear-gradient(#ffe14d, #ffe14d)", backgroundRepeat: "no-repeat",
                  backgroundSize: `${p * 100}% 78%`, backgroundPosition: "0 70%", color: "#111" }}>{w}</span>;
              })}
              {texto.slice(ini + largo)}
            </>}
          </div>
        </div>
        {c.nombre ? <div style={{ position: "absolute", left: 44, bottom: -16, background: "#111", color: "#fff", fontFamily: ARCHIVO, fontSize: 26,
          padding: "8px 18px", letterSpacing: 1, textTransform: "uppercase", transform: "rotate(-2deg)" }}>{c.nombre}</div> : null}
      </div>
    </En>
  );
};

// etiqueta chiquita pegada: roja con letra blanca, blanca con letra negra, o de cinta de papel escrita con plumón
const Etiqueta: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, fps, sale } = useCapa(dur);
  const s = spring({ frame: f, fps, config: { damping: 9, stiffness: 260, mass: 0.5 } });
  const estilo = c.estilo || "roja";
  return (
    <En x={c.x ?? 0.5} y={c.y ?? 0.5} style={{ opacity: sale }}>
      <div style={{ background: estilo === "roja" ? c.color || peligro : estilo === "cinta" ? "#efe3b8" : "#fff",
        color: estilo === "roja" ? "#fff" : "#111", fontFamily: estilo === "cinta" ? MARKER : ANTON, fontSize: 58 * (c.tamano || 1),
        padding: "6px 26px 8px", textTransform: "uppercase", whiteSpace: "nowrap", letterSpacing: 1, boxShadow: "0 8px 18px rgba(0,0,0,.35)",
        transform: `rotate(${c.angulo ?? -4}deg) scale(${1.4 - 0.4 * s})`, opacity: Math.min(1, s * 2) }}>{c.texto}</div>
    </En>
  );
};

// titular: letras condensadas en cursiva, blancas con contorno rojo (o rojas con contorno blanco), palabra por palabra
const Titular: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, fps, sale } = useCapa(dur);
  const palabras = (c.texto || "").split(/\s+/).filter(Boolean);
  const rojo = c.estilo === "rojo";
  const x = c.x ?? 0.5;
  const alinea = x < 0.4 ? "left" : x > 0.6 ? "right" : "center";
  return (
    <En x={x} y={c.y ?? 0.2} style={{ opacity: sale }}>
      <div style={{ width: alinea === "center" ? 1600 : 900, textAlign: alinea, lineHeight: 1.0, transform: "skewX(-8deg)" }}>
        {palabras.map((p, i) => {
          const s = spring({ frame: f - i * 3, fps, config: { damping: 12, stiffness: 220, mass: 0.6 } });
          return (
            <span key={i} style={{ display: "inline-block", margin: "0 12px", fontFamily: ANTON, fontSize: 112 * (c.tamano || 1),
              textTransform: "uppercase", color: rojo ? c.color || peligro : "#fff", ...contorno(8, rojo ? "#fff" : c.color || peligro),
              textShadow: "0 8px 0 rgba(0,0,0,.35), 0 18px 40px rgba(0,0,0,.45)", opacity: Math.min(1, s * 1.6),
              transform: `translateY(${(1 - s) * 40}px) scale(${0.7 + 0.3 * s})` }}>{p}</span>
          );
        })}
      </div>
    </En>
  );
};

// cinta amarilla de «NO PASAR» que cruza la pantalla
const Cinta: React.FC<P> = ({ c, dur }) => {
  const { f, sale } = useCapa(dur);
  const { width } = useVideoConfig();
  const entra = 1 - suave(f, 0, 10);
  const ang = c.angulo ?? -8;
  const alto = 88 * (c.tamano || 1);
  return (
    <En x={c.x ?? 0.5} y={c.y ?? 0.5} style={{ opacity: sale }}>
      <div style={{ width: width * 1.7, height: alto, background: "#f7d21a", display: "flex", alignItems: "center", overflow: "hidden",
        borderTop: "5px solid #111", borderBottom: "5px solid #111", boxShadow: "0 12px 26px rgba(0,0,0,.45)",
        transform: `rotate(${ang}deg) translateX(${entra * (ang > 0 ? -1 : 1) * width * 1.7}px)` }}>
        <div style={{ whiteSpace: "nowrap", fontFamily: ANTON, fontSize: alto * 0.62, color: "#111", letterSpacing: 4,
          transform: `translateX(${-((f * 3) % 700)}px)` }}>{`${c.texto || "NO PASAR"}   ·   `.repeat(16)}</div>
      </div>
    </En>
  );
};

// cortinilla de capítulo: sala oscura, cinta amarilla, «CAPÍTULO 03» a máquina y el título grande
const Capitulo: React.FC<P> = ({ c, dur, acento, acento2, peligro }) => {
  const { f, fps, sale } = useCapa(dur);
  const s = spring({ frame: f - 4, fps, config: { damping: 13, stiffness: 170 } });
  const entra = 1 - suave(f, 0, 7);
  const cinta = (y: number, angulo: number) => ({ ...c, tipo: "cinta" as const, texto: c.nombre || "NO PASAR", y, angulo, tamano: 0.8 });
  return (
    <AbsoluteFill style={{ opacity: sale, transform: `translateX(${entra * 100}%)`, filter: entra > 0.02 ? `blur(${Math.round(entra * 20)}px)` : undefined }}>
      <FondoEscena fondo={{ tipo: "sala" }} dur={dur} acento={acento} />
      <Cinta c={cinta(0.13, -5)} dur={dur} acento={acento} acento2={acento2} peligro={peligro} />
      <Cinta c={cinta(0.88, 4)} dur={dur} acento={acento} acento2={acento2} peligro={peligro} />
      <En y={0.5}>
        <div style={{ textAlign: "center", transform: `scale(${0.8 + 0.2 * s})`, opacity: Math.min(1, s * 1.5), width: 1700 }}>
          <div style={{ fontFamily: MAQUINA, fontSize: 54, color: "#e9dcbc", letterSpacing: 8 }}>{c.texto}</div>
          <div style={{ fontFamily: ANTON, fontSize: 150, color: "#fff", lineHeight: 1.04, textTransform: "uppercase", marginTop: 10,
            textShadow: "0 10px 30px rgba(0,0,0,.6)" }}>{c.titulo}</div>
          <div style={{ height: 12, width: `${suave(f, 10, 24) * 60}%`, margin: "22px auto 0", background: peligro }} />
        </div>
      </En>
    </AbsoluteFill>
  );
};

// tache rojo que se dibuja encima de algo
const Tachar: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, sale } = useCapa(dur);
  const t = 380 * (c.tamano || 1);
  const trazo = (a: number, d: string) => (
    <path d={d} stroke={c.color || peligro} strokeWidth={12} strokeLinecap="round" fill="none" pathLength={1} strokeDasharray="1"
      strokeDashoffset={1 - suave(f, a, a + 6)} />
  );
  return (
    <En x={c.x} y={c.y} style={{ opacity: sale }}>
      <svg width={t} height={t} viewBox="0 0 100 100" style={{ overflow: "visible", filter: "drop-shadow(0 6px 8px rgba(0,0,0,.45))" }}>
        {trazo(0, "M12 14 C 40 40, 62 62, 88 86")}{trazo(5, "M87 12 C 60 38, 40 60, 13 88")}
      </svg>
    </En>
  );
};

// gráfica simbólica que se dibuja: baja en rojo (caídas, cierres) o sube en blanco (crecimiento); sin ejes ni datos inventados
const Grafica: React.FC<P> = ({ c, dur, peligro }) => {
  const { f, sale } = useCapa(dur);
  const baja = c.estilo !== "sube";
  const ys = [22, 30, 25, 42, 37, 57, 51, 72, 66, 90];
  const pts = ys.map((y, i) => [i * (100 / (ys.length - 1)), baja ? y : 100 - y]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)} ${p[1]}`).join(" ");
  const dibuja = suave(f, 0, Math.max(12, Math.min(42, dur - 8)));
  const color = c.color || (baja ? peligro : "#ffffff");
  const id = `g${Math.round((c.desde || 0) * 100)}`;
  const fin = pts[Math.min(pts.length - 1, Math.floor(dibuja * (pts.length - 1)))];
  return (
    <En x={c.x ?? 0.62} y={c.y ?? 0.62} style={{ opacity: sale }}>
      <svg width={1150 * (c.tamano || 1)} height={560 * (c.tamano || 1)} viewBox="0 0 100 100" preserveAspectRatio="none" style={{ overflow: "visible" }}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={color} stopOpacity={0.4} /><stop offset="1" stopColor={color} stopOpacity={0} />
          </linearGradient>
        </defs>
        <path d={`${d} L100 100 L0 100 Z`} fill={`url(#${id})`} opacity={dibuja * 0.9} />
        <path d={d} fill="none" stroke={color} strokeWidth={10} vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round"
          pathLength={1} strokeDasharray="1" strokeDashoffset={1 - dibuja} style={{ filter: `drop-shadow(0 0 10px ${color})` }} />
        {dibuja > 0.05 ? <circle cx={fin[0]} cy={fin[1]} r={1.3} fill="#fff" /> : null}
      </svg>
    </En>
  );
};

const PIEZAS: Record<string, React.FC<P>> = {
  fondo: FondoCapa, recorte: Recorte, cifra: Cifra, articulo: Articulo, etiqueta: Etiqueta, titular: Titular, cinta: Cinta,
  capitulo: Capitulo, tachar: Tachar, grafica: Grafica,
  texto: Texto, titulo_seccion: TituloSeccion, dato: Dato, celular: Celular, chat: Chat, resena: Resena, lista: Lista,
  comparativa: Comparativa, alerta: Alerta, sello: Sello, imagen: Imagen, mascota: Mascota, emoji: Emoji, flecha: Flecha,
  circulo: Circulo, cintillo: Cintillo, nota: Nota, raya: Raya, pantalla: Pantalla,
};

// ---------- una escena ----------
const EscenaVideo: React.FC<{ e: Escena; dur: number; props: EduProps }> = ({ e, dur, props }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const acento = props.acento || "#FFD23F", acento2 = props.acento2 || "#22c55e", peligro = props.peligro || "#ef4444";
  const capas = e.capas || [];
  // efectos de cámara de la escena: zoom de golpe y sacudidas en sus tiempos
  let escala = 1, sx = 0, sy = 0;
  for (const c of capas) {
    const a = Math.round((c.desde || 0) * fps), b = Math.round(((c.hasta ?? (c.desde || 0) + 0.6)) * fps);
    if (c.tipo === "zoom_golpe" && f >= a && f <= b) {
      const s = spring({ frame: f - a, fps, config: { damping: 12, stiffness: 240 } });
      escala *= 1 + (c.tamano ?? 0.18) * s;
    }
    if (c.tipo === "camara" && f >= a && f <= b) {  // 🕵️ empuje lento de cámara en el tramo (x/y = hacia dónde se mueve, -1 a 1)
      const p = interpolate(f, [a, b], [0, 1], { ...clamp, easing: Easing.inOut(Easing.sin) });
      escala *= 1 + (c.tamano ?? 0.06) * p;
      sx += (c.x ?? 0) * 40 * p; sy += (c.y ?? 0) * 30 * p;
    }
    if (c.tipo === "sacudida" && f >= a && f <= b) {
      const fuerza = 16 * (c.tamano || 1) * (1 - (f - a) / Math.max(1, b - a));
      sx += Math.sin(f * 2.3) * fuerza; sy += Math.cos(f * 2.9) * fuerza;
    }
  }
  // entrada de la escena
  const tr = e.transicion || "corte";
  const ent = spring({ frame: f, fps, config: { damping: 15, stiffness: 180 } });
  if (tr === "zoom") escala *= 1.25 - 0.25 * ent;
  const deslizar = tr === "deslizar" ? (1 - ent) * 1920 : 0;
  const destellos = capas.filter((c) => c.tipo === "destello");
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <AbsoluteFill style={{ transform: `translate(${sx + deslizar}px, ${sy}px) scale(${escala})` }}>
        <FondoEscena fondo={e.fondo} dur={dur} acento={acento} />
        {capas.map((c, i) => {
          const Pieza = PIEZAS[c.tipo];
          if (!Pieza) return null;
          const desde = Math.max(0, Math.round((c.desde || 0) * fps));
          const hasta = Math.min(dur, Math.round((c.hasta ?? e.duracion) * fps));
          const d = Math.max(8, hasta - desde);
          return (
            <Sequence key={i} from={desde} durationInFrames={d} layout="none">
              <AbsoluteFill><Pieza c={c} dur={d} acento={acento} acento2={acento2} peligro={peligro} /></AbsoluteFill>
            </Sequence>
          );
        })}
      </AbsoluteFill>
      {tr === "barrido" ? (
        <AbsoluteFill style={{ background: acento, transform: `translateX(${interpolate(f, [0, 9], [0, 105], clamp)}%) skewX(-12deg)` }} />
      ) : null}
      {tr === "destello" ? <AbsoluteFill style={{ background: "#fff", opacity: interpolate(f, [0, 7], [0.9, 0], clamp) }} /> : null}
      {destellos.map((c, i) => {
        const a = Math.round((c.desde || 0) * fps);
        return <AbsoluteFill key={`d${i}`} style={{ background: c.color || "#fff", opacity: interpolate(f, [a, a + 7], [0.85, 0], clamp) * (f >= a ? 1 : 0) }} />;
      })}
      {e.audio ? <Audio src={src(e.audio)} /> : null}
      {(e.sfx || []).map((s, i) => (
        <Sequence key={`s${i}`} from={Math.max(0, Math.round(s.desde * fps))} layout="none">
          <Audio src={src(s.archivo)} volume={s.volumen ?? 0.6} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};

// ---------- subtítulos de todo el video ----------
const Subtitulos: React.FC<{ palabras: Palabra[]; props: EduProps }> = ({ palabras, props }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = props.subtitulos || {};
  const t = f / fps;
  const n = Math.max(1, s.porGrupo || 3);
  const grupos: Palabra[][] = [];
  for (const p of palabras) {
    const g = grupos[grupos.length - 1];
    const ant = g ? g[g.length - 1] : null;
    if (!g || g.length >= n || (ant && p.t - (ant.t + ant.d) > 0.5) || /[.?!,]$/.test(ant?.w || "")) grupos.push([p]);
    else g.push(p);
  }
  const g = grupos.find((x) => t >= x[0].t - 0.05 && t < x[x.length - 1].t + x[x.length - 1].d + 0.2);
  if (!g) return null;
  const estilo = s.estilo || "pop";
  const resaltado = s.resaltado || props.acento || "#FFD23F";
  return (
    <En y={s.y ?? 0.86}>
      <div style={{ width: 1700, textAlign: "center" }}>
        {g.map((p, i) => {
          const activa = t >= p.t && t < p.t + p.d + 0.06;
          const dicha = t >= p.t;
          const sp = spring({ frame: f - Math.round(p.t * fps), fps, config: { damping: 10, stiffness: 220, mass: 0.5 } });
          return (
            <span key={i} style={{ display: "inline-block", margin: "0 14px", fontFamily: MONT, fontWeight: 900, fontSize: 70,
              color: estilo === "caja" ? (activa ? "#111" : "#fff") : activa || (estilo === "karaoke" && dicha) ? resaltado : "#fff",
              background: estilo === "caja" && activa ? resaltado : "transparent", borderRadius: 12, padding: "0 10px",
              ...contorno(estilo === "caja" && activa ? 0 : 7), textShadow: SOMBRA,
              transform: `scale(${estilo === "pop" && activa ? 1 + 0.16 * sp : 1})` }}>
              {s.mayusculas === false ? p.w : p.w.toUpperCase()}
            </span>
          );
        })}
      </div>
    </En>
  );
};

// ---------- el video ----------
export const Edu: React.FC<EduProps> = (props) => {
  const { fps, durationInFrames } = useVideoConfig();
  const f = useCurrentFrame();
  let inicio = 0;
  const palabras: Palabra[] = [];
  const escenas = (props.escenas || []).map((e) => {
    const dur = Math.max(1, Math.round(Math.max(0.5, e.duracion || 0) * fps));
    const desde = inicio;
    for (const p of e.palabras || []) palabras.push({ ...p, t: p.t + desde / fps });
    inicio += dur;
    return { e, desde, dur };
  });
  return (
    <AbsoluteFill style={{ backgroundColor: "#000" }}>
      {escenas.map(({ e, desde, dur }, i) => (
        <Sequence key={i} from={desde} durationInFrames={dur}>
          <EscenaVideo e={e} dur={dur} props={props} />
        </Sequence>
      ))}
      {props.subtitulos?.activar !== false && palabras.length ? <Subtitulos palabras={palabras} props={props} /> : null}
      {props.musica?.archivo ? <Audio src={src(props.musica.archivo)} volume={props.musica.volumen ?? 0.08} loop /> : null}
      {props.barra !== false ? (
        <div style={{ position: "absolute", left: 0, bottom: 0, height: 12, width: `${(f / durationInFrames) * 100}%`,
          background: props.acento || "#FFD23F" }} />
      ) : null}
    </AbsoluteFill>
  );
};
