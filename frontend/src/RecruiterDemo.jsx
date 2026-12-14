import React, { useState } from "react";
import App from "./App.jsx";
import { Brand } from "./ui/Icons.jsx";
import "./recruiter-demo.css";

export default function RecruiterDemo() {
  const [exploring, setExploring] = useState(() => location.hash.length > 1);
  if (exploring) return <App readOnly account={{ display_name: "Read-only access" }} />;
  return <main className="recruiter-landing">
    <section className="panel recruiter-card">
      <Brand />
      <h1>Webhook delivery you can inspect</h1>
      <p>Explore synthetic payment deliveries, retry timelines, receiver metrics, anomaly evidence, and the destination circuit.</p>
      <button className="button primary" onClick={() => setExploring(true)}>Explore Demo</button>
    </section>
  </main>;
}
