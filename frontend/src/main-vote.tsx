import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./vote/App";
import "./index.css";
import "./vote/theme.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
