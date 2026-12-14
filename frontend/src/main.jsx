import React from "react";
import { createRoot } from "react-dom/client";
import AuthGate from "./AuthGate.jsx";
import RecruiterDemo from "./RecruiterDemo.jsx";
import { TimezoneProvider } from "./ui/Timezone.jsx";
import "./styles.css";
import "./network-theme.css";
import "./sign-in.css";
import "./brand.css";
import "./testing-lab.css";

createRoot(document.getElementById("root")).render(<React.StrictMode><TimezoneProvider>{window.EVENTGUARD_RECRUITER ? <RecruiterDemo /> : <AuthGate />}</TimezoneProvider></React.StrictMode>);
