import { StrictMode, type ComponentType } from "react";
import { createRoot } from "react-dom/client";
import "../index.css";

/** Render an app into #root. Every `src/<slug>/main.tsx` entry point calls this. */
export function mountApp(App: ComponentType): void {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>
  );
}
