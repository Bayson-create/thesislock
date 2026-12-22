import "@fontsource-variable/instrument-sans/wght.css";
import "@fontsource-variable/source-serif-4/opsz.css";
import "@fontsource-variable/source-serif-4/opsz-italic.css";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./style.css";

// The text faces come first, so that lines do not break anew when they arrive. A missing face never blocks the page.
const faces = ["400 18px 'Source Serif 4 Variable'", "600 16px 'Instrument Sans Variable'"].map((face) => document.fonts.load(face));
void Promise.race([Promise.allSettled(faces), new Promise((done) => setTimeout(done, 3000))]).then(() =>
  createRoot(document.getElementById("root")!).render(<App />),
);
