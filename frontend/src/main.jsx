import React from "react";
import { createRoot } from "react-dom/client";
import AuthGate from "./AuthGate.jsx";
import "./styles.css";
import "./network-theme.css";
import "./sign-in.css";
import "./brand.css";

createRoot(document.getElementById("root")).render(<React.StrictMode><AuthGate /></React.StrictMode>);
