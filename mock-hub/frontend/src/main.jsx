import React from "react";
import { createRoot } from "react-dom/client";

import App from "./App.jsx";
import HalStandalone from "./HalStandalone.jsx";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    {import.meta.env.VITE_HAL_STANDALONE === "true" ? <HalStandalone /> : <App />}
  </React.StrictMode>
);
