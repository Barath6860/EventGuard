import React from "react";
import { createRoot } from "react-dom/client";
import AuthGate from "./AuthGate.jsx";
import App from "./App.jsx";
import { TimezoneProvider } from "./ui/Timezone.jsx";
import { enableVisitorAnalytics } from "./data/visitor-analytics.js";
import "./styles.css";
import "./network-theme.css";
import "./sign-in.css";
import "./brand.css";
import "./testing-lab.css";

enableVisitorAnalytics(window, document);

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <TimezoneProvider>
      {window.EVENTGUARD_RECRUITER
        ? <App readOnly account={{ display_name: "Read-only access" }} />
        : <AuthGate />}
    </TimezoneProvider>
  </React.StrictMode>
);
