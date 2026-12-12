// This helper runs in Node-based local verification scripts, outside the browser bundle.
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

export function signedWebhook(payload, directory = ".env.auth-local") {
  const path = process.env.EVENTGUARD_WEBHOOK_KEY_FILE || resolve(directory, "webhook-signing-key");
  const hex = readFileSync(path, "ascii").trim();
  if (!/^[0-9a-f]{64}$/.test(hex)) throw new Error("Webhook signing key is invalid.");
  const body = Buffer.from(JSON.stringify(payload), "utf8");
  const timestamp = String(Math.floor(Date.now() / 1000));
  const digest = createHmac("sha256", Buffer.from(hex, "hex")).update(timestamp + ".", "ascii").update(body).digest("hex");
  return {
    body,
    headers: {
      "Content-Type": "application/json",
      "X-EventGuard-Timestamp": timestamp,
      "X-EventGuard-Signature": "v1=" + digest,
    },
  };
}
