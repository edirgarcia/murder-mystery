import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./candy-tasting/App";
import "./index.css";
import "./candy-tasting/theme.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
