import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./awards/App";
import "./index.css";
import "./awards/theme.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
