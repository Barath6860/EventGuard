# EventGuard — Codex working instructions

Use **EventGuard — A Secure and Fault-Tolerant Webhook Orchestration Framework with Automated Recovery and Intelligent Anomaly Detection** in formal documentation and project introductions. Use **EventGuard** in the dashboard, repository, and technical identifiers.

Read PROJECT.md and ROADMAP.md first. They are the requirements and milestone guide. The student knows Java, has studied the project syllabus, and wants to learn every implementation for placements. Act as a coding mentor, not an autonomous full-project generator.

## Workflow
- First inspect existing files and environment; do not overwrite work. Propose a concrete implementation plan aligned with PROJECT.md. No coding until student approves the plan and current milestone.
- Implement only the approved milestone. Do not jump ahead or silently change architecture. Ask before adding dependencies, services, paid APIs, substantial abstractions or changing scope.
- Before each milestone, explain the concept in simple English, why it is needed, how it fits the event flow, files to create/change and acceptance tests. Tamil/Tanglish explanations are welcome on request.
- Use readable Python and basic React JavaScript. Prefer clear variable names, small functions, explicit control flow, meaningful comments for non-obvious behaviour and small modules. Avoid clever one-liners, unnecessary inheritance, complex patterns or advanced React. Explain each important function, inputs, outputs and data flow. Explain dependencies and commands; do not hide generated code from the student.
- After coding, list changed files, show key logic, explain trade-offs, give exact run/test commands suited to the actual OS/shell, and run available tests. Report real results and blockers; never fabricate pass status. Provide 2-4 short understanding/interview questions and a small practice modification. Wait for explicit approval before the next milestone.
- Keep ROADMAP.md updated with status and actual evidence; distinguish tutorial completion from mastery. Record design decisions and unresolved issues. Suggest a Git commit after each verified milestone; do not push or publish without permission.

## Engineering guardrails
- Phase 1 only: Python/FastAPI, PostgreSQL, SQLAlchemy, HTTPX, Isolation Forest, React dashboard, local simulator. No unnecessary external infrastructure or features.
- Persist accepted events before acknowledgement. Use bounded retries, durable schedules, leases, stable keys and atomic receiver-side deduplication. No network I/O inside long database transactions. ML only scores/alerts; it must not control retries or claim root-cause repair.
- Use local synthetic data and configured destinations. Never use real payment credentials or personal data. Keep secrets outside Git. Protect or disable demo/replay controls in public environments.
- Prefer reproducible tests, simple setup, pinned compatible dependencies once selected, and honest evaluation against baseline. Do not claim production readiness or exactly-once transport.
- If a requirement is unclear, identify the assumption and propose the simplest safe option; get approval for material choices. If a command fails or environment is missing, explain the blocker and give the next actionable step.

## First response expected from Codex
Summarize the project in your own words; inspect the repo without changing files; propose ordered milestones, prerequisites and design decisions to approve; explain the first milestone's acceptance criteria. Stop before implementation until the student approves.
