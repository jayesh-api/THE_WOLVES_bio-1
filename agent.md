# RehabTrack: rules for every agent session
1. SPEC.md is the source of truth. Read it fully before each task. If code and spec disagree, tell me; do not silently choose.
2. Work in the phases in SPEC.md section 9. After each phase: run all tests, commit, then report Done / Tests / Deviations / Next. Continue automatically only if tests are green and there are no deviations. Always stop after phase 3, phase 7 and phase 8a.
3. Never weaken, skip, delete or rewrite a test to make it pass. If a test looks wrong, stop and explain.
4. No scenario hardcoding. Meera, Arjun and Sana are seed data; the logic must work for any patient and any arrival order.
5. Logic takes `now` as a parameter. Never call datetime.now() inside logic.
6. Raw inputs are insert-only (upload_log, activity_events, patient_reports, audit_log, decision_reports, reference_snapshots). session_records is derived and rebuilt by the pure reconciler.
7. The LLM only structures text and writes wording. It never sets status, priority, counts, permissions or treatment, and it can never remove a concern.
8. The agent never writes to planned_sessions. Plan-change requests become flags.
9. Stay inside the SPEC priorities: P0, then P1, then P2. No extra features, mobile app, admin panel or notification services.
10. Secrets only via environment variables (SESSION_SECRET, GEMINI_API_KEY, OLOSTEP_API_KEY). Never print or commit keys, and never put one in a URL, log line, test fixture or screenshot. Keep .env gitignored and .env.example current.
11. No destructive commands outside build or cache folders.
12. Prefer simple, readable code over clever abstractions. Keep files small.
13. Olostep (SPEC 4.9) is P1 and starts only after phase 7 is green. It is a fetch-only tool for clinician-facing public references. Only on_refresh_sources and the refresh CLI call it. Never call it from on_upload, on_report, on_answer, on_sweep, startup, seed, page rendering or tests.
14. Olostep boundaries: URLs come only from config/reference_sources.yml. Never send patient data, patient text or ids. Never use llm_extract, parsers or the Answers endpoint. Never pass web text to an LLM or into any status, priority, count, flag or message, and never show it to patients. Tests use a fake client and never spend real credits. If the real API differs from SPEC 4.9, check docs.olostep.com and report it as a deviation; do not guess.