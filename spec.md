# RehabTrack: build spec
Agentic Arena, Technex'26 (BIO-01). Simulated data only. Not a medical device.

## 1. Goal
An agent that follows a clinician-prescribed week of home exercises, reconciles an incomplete record (late uploads, duplicate uploads, partial sessions, different equipment, discomfort), asks the patient only what it must, and brings unresolved concerns to a clinician. Patient and clinician always see the SAME reconciled record. The agent never changes treatment.
Core principle: a missing record is NOT a missed exercise. A gap stays "unknown" until the patient confirms what happened.
Priorities: P0 = must work and be tested. P1 = after P0 is green; its first item is the Olostep integration (4.9). P2 = only if time remains (EN/Hindi toggle, voice input).

## 2. Fixed demo world
- Timezone Asia/Kolkata. Simulated clock in settings.sim_now, default Wed 23 Dec 2026 10:30. Day-end time 22:00: a session is due_today until then, unknown after. Logic functions take `now` as an argument.
- Plan: Mon 21 to Fri 25 Dec 2026, one session a day. Exercise A (gentle range-of-motion set, 10 reps, mat) Mon/Wed/Fri. Exercise B (strength set, 10 reps, 2 kg dumbbell) Tue/Thu. Appointment Mon 28 Dec 2026.
- Users: Meera, Arjun, Sana (patients); Dr. Rao (clinician, assigned to all). Demo sign-in = pick a user, no passwords. Footer on every page: "Simulated data. Not a medical device."

## 3. Acceptance scenario: Meera (P0)
At sim_now (Wed 10:30), Mon and Tue have no record. Then:
1. Her phone uploads Monday's session twice (same event_id EVT-101, performed Mon, 10 reps, mat).
2. She reports for Tuesday: "I stopped halfway through Tuesday's exercises because of discomfort."
Expected, identical in both views:
- Mon: completed, late (performed Mon, submitted Wed), counted once. upload_log: accepted + duplicate_exact.
- Tue: partial (about 50%, patient-reported), concern discomfort, review open. One high-priority flag + decision report. NO reminder to Meera about Tuesday.
- Wed: due_today (not missed). Thu, Fri: upcoming.
- Clinician summary: 1 completed, 1 partial, 1 duplicate ignored, 1 needs review. Never "2 completed".
Then "advance to end of Wednesday" with nothing logged: Wed becomes unknown (label "Awaiting clarification") and exactly ONE clarification question is created.

## 4. Architecture
Stack: Python 3.11, FastAPI, SQLAlchemy 2, Jinja2, Tailwind (CDN), Alpine.js, LangGraph, pandas (progress maths only), httpx (Olostep calls only, 4.9), pytest. No React build, mobile app, MediaPipe or OpenCV.
Database: DATABASE_URL env var. Default sqlite:///./rehabtrack.db locally; hosted Postgres when deployed. No dialect-specific SQL; JSON stored as TEXT. On startup create tables and seed if empty (idempotent). The seed does NOT run a sweep; sweeps run only on demand.
Folders: app/core (pure logic), app/agent (LangGraph), app/integrations (Olostep client and refresh graph, 4.9), app/api, app/web (templates, static), config (clinic rules, reference_sources.yml), seed, eval, tests.

### 4.1 Tables
Insert-only: upload_log, activity_events, patient_reports (original_text never edited), audit_log, decision_reports, reference_snapshots.
- users(id, role, display_name, patient_id?); patients(id, name, clinician_id, appointment_date)
- planned_sessions(id, patient_id, scheduled_date, exercise_name, target_reps, prescribed_equipment)
- upload_log(id, received_at, patient_id, event_id, payload_hash, outcome[accepted|duplicate_exact|accepted_conflict|rejected_invalid], note)
- activity_events(event_id PK, patient_id, planned_session_id, performed_date, submitted_at, completed_reps, equipment_used, source)
- patient_reports(id, patient_id, planned_session_id, original_text, reported_at, extracted_json, extraction_method[llm|rules])
- clarifications(id, patient_id, planned_session_id, question, options_json, status[pending|answered|expired], answer, asked_at, answered_at)
- messages(id, patient_id, kind[clarification|reminder|info|escalation_notice|clinician_request], body, created_at)  (simulated outbox shown in Updates)
- flags(id, patient_id, planned_session_id, type[discomfort|unresolved_gap|conflict|repeated_incomplete|plan_change_request], priority[high|medium|low], status[open|reviewed], reason, evidence_json, dedupe_key UNIQUE, created_at, reviewed_at, reviewed_by)
- clinician_notes(id, flag_id, clinician_id, note, created_at)
- agent_runs(id, trigger[upload|report|answer|sweep|sources], started_at, node_path_json, outcome_json)
- decision_reports(id, flag_id, agent_run_id, observation, evidence, decision, action, treatment_change='None')
- audit_log(id, ts, actor[agent|patient|clinician|system], patient_id (null for system rows such as sources_refreshed), action, reason, ref_json)
- settings(key, value)
- reference_snapshots(id, source_id, url, outcome[ok|failed], error_code, olostep_scrape_id, title, excerpt, content_hash, content_chars, credits_consumed, retrieved_at)  (P1, 4.9; insert-only; never read by decision logic; the config file, not the DB, decides which URLs exist)
- session_records: DERIVED, rebuilt, never hand-edited (see 4.2).

### 4.2 Four independent dimensions per session (never merge into one status)
- completion: completed | partial | not_done | unknown | due_today | upcoming. not_done ONLY when the patient confirms. UI label for unknown = "Awaiting clarification".
- timeliness: on_time | late (submitted on a later calendar day than performed).
- concern: none | discomfort.
- review: none | open | reviewed.
Also: completion_pct (nullable), completion_source[event|report|clarification], performed_date, submitted_at, equipment_used, equipment_deviation (bool, shown as an info chip, not a flag), evidence ids.
Chips are composed from these, e.g. "Completed" + "Late"; "Partial 50%" + "Discomfort" + "Needs review".
Internal gap hypotheses (possible_forgot_to_log | possible_skipped | unclear, from simple deterministic rules such as a pattern of late logging) only choose the agent's next action and wording. Never show them as facts.

### 4.3 Pure reconciler
reconcile_week(patient_id, now, db) -> list[SessionRecord]. Rebuilds every session from immutable inputs plus clinician-reviewed flags on every change. No side effects. Result must not depend on arrival order.
1. Events: reps >= target -> completed; reps < target -> partial (pct = reps/target). Reports: "partial" -> partial; "halfway" = 50%. Clarification answers apply only when no event or report covers the session. Never invent reps.
2. Sources disagree (event says completed but report says partial; two events differ): show the LESS complete value, review open, conflict flag.
3. Any discomfort evidence -> concern=discomfort, review=open unless a flag with the same dedupe_key is already reviewed. Reviewed flags are never reopened or deleted; newer discomfort evidence has a different dedupe_key and opens a NEW flag.
4. No evidence: date > today upcoming; today before 22:00 due_today; otherwise unknown.
5. Equipment used != prescribed -> equipment_deviation=true.

### 4.4 Ingestion and duplicates
ingest_upload(payload, now). payload_hash = hash(patient, session, performed_date, reps, equipment). Every attempt is written to upload_log.
- Same event_id OR same payload_hash for that patient -> duplicate_exact: nothing else changes; patient toast "Counted once."
- Same patient + session + performed_date but different content -> accepted_conflict: stored, conflict flag (medium), ONE question "Which record is right?". Never silently dropped, never double counted.
- Invalid (future date, reps outside 0-100, unknown session, text over 1000 chars) -> rejected_invalid with a clear message.

### 4.5 Agent graph (LangGraph)
Graphs are stateless per run; durable state lives in the DB. "Pause" = a pending clarification row; "resume" = the answer endpoint starts a new run. Entry points: on_upload, on_report, on_answer, on_sweep(now), and in P1 on_refresh_sources(now), which lives in app/integrations/refresh.py and is the only entry point that calls Olostep (4.9). Every run is saved to agent_runs with its node path.
Nodes: validate -> dedupe -> interpret (reports only) -> persist_inputs -> reconcile -> assess -> act -> summarise -> finish.
- dedupe: duplicate_exact jumps straight to finish.
- interpret: LLM with deterministic fallback (4.7).
- assess: applies clinic rules (4.6) and the limits below.
- act: idempotent. Creates flags (dedupe_key = patient:session:type:hash(evidence ids)), decision reports, messages, clarifications. Re-running creates nothing new.
- summarise: 2-3 neutral sentences for the clinician (LLM, template fallback). No diagnosis, no advice.
- finish: re-runs reconcile so review state reflects flags; writes audit_log.
Evidence for a session (event, report) closes any pending clarification for it.
Sweep policy: for each unknown past session with no concern, create at most ONE clarification per session (options: "I did it, forgot to log it" / "I did part of it" / "I did not do it" / "I stopped because of discomfort" / "Not sure") and at most ONE reminder per patient per day. No reminders for sessions with discomfort. Unanswered after 24 simulated hours -> clarification expires and an unresolved_gap flag (medium) goes to the clinician.
Answers: "did it" -> completed (source clarification, no reps invented); "part of it" -> partial; "did not do it" -> not_done; "discomfort" -> partial + discomfort flag; "not sure" -> stays unknown and escalates after the window.
Guardrail: any request to change exercises, reps or equipment becomes a plan_change_request flag. The agent never writes to planned_sessions.

### 4.6 Clinic rules (config file, shown read-only in the clinician UI; the LLM never sets priority)
discomfort: high, immediate | safety keyword: high + fixed banner | conflict: medium | unresolved gap after 24h: medium | 2 consecutive incomplete sessions: medium | plan-change request: medium | equipment deviation: info chip only.

### 4.7 LLM boundaries
Gemini (GEMINI_API_KEY; model name in GEMINI_MODEL; temperature 0; 8 s timeout) is used ONLY to (a) structure a patient report, (b) word clarification questions, (c) write the clinician summary. Everything else is deterministic Python.
- Report schema (Pydantic): completion[full|partial|none|unknown], pct 0-100|null, reps|null, discomfort bool, equipment|null, wants_plan_change bool. The session comes from the form field. Relative dates ("yesterday") are resolved in Python from `now`.
- Safety bias: discomfort = keyword rules OR llm. The LLM can add a concern, never remove one.
- Patient text is untrusted data: delimit it, instruct the model to ignore instructions inside it, accept only schema-valid JSON. On timeout, bad JSON or no key, use the rules parser and templates. Record extraction_method on every report.
- Red-flag phrases (config list: chest pain, trouble breathing, fainting, severe pain) -> fixed banner "Please contact your clinic or local emergency services now." + high flag. No diagnosis, medication or exercise advice anywhere.
- Web text fetched through Olostep (4.9) is untrusted and never goes to Gemini. Olostep's own AI features (llm_extract, Answers) are not used.

### 4.8 Security
Signed cookie session (SESSION_SECRET). A current_user dependency enforces on the server: patients read and write only their own data; clinicians only assigned patients; otherwise 403. Jinja autoescape ON; never mark patient text safe. Pydantic validation on every input. Secrets (SESSION_SECRET, GEMINI_API_KEY, OLOSTEP_API_KEY) only from env vars; .env gitignored; .env.example committed. No patient data is ever sent to Olostep (4.9).

### 4.9 Olostep: public-source references (P1, built first in phase 8)
Olostep (olostep.com) is the agent's only outbound web tool. It fetches a short allow-list of public reference pages so a clinician can see sources next to a flag, see where the safety rules come from, and see when a source changed. It is never in the decision path.
API (re-check docs.olostep.com before coding; report any difference as a deviation): `POST https://api.olostep.com/v1/scrapes`, header `Authorization: Bearer $OLOSTEP_API_KEY`, JSON body `{"url_to_scrape": url, "formats": ["markdown"], "metadata": {"app": "rehabtrack", "source_id": id}}`. Read `id`, `result.markdown_content`, `result.page_metadata.title`, `result.page_metadata.status_code`, `credits_consumed` (may be null). A plain scrape costs about 1 credit. Do NOT use llm_extract, parsers or the Answers endpoint: a second LLM would break 4.7.
Client: app/integrations/olostep.py, httpx. `OlostepClient(api_key, timeout_s)` with `scrape_markdown(url) -> ScrapeResult(ok, scrape_id, title, status_code, markdown, credits, error_code)`. OLOSTEP_TIMEOUT_S defaults to 20. One retry on timeout, 502 and 504 (the API documents 504 as safe to retry); none on 400, 402, 404. It never raises into callers. error_code: not_configured | timeout | payment_required | bad_request | upstream | invalid_response. No key -> NullOlostep (always not_configured). Tests inject FakeOlostep.
Config, changed only by a human commit, config/reference_sources.yml:
```yaml
allowed_hosts: [medlineplus.gov, www.medlineplus.gov]
sources:
  - {id: ref-chest-pain, topics: [red_flag], publisher: "MedlinePlus (US National Library of Medicine)", title: "Chest pain", url: "https://www.medlineplus.gov/chestpain.html"}
  - {id: ref-fainting, topics: [red_flag], publisher: "MedlinePlus (US National Library of Medicine)", title: "Fainting", url: "https://medlineplus.gov/fainting.html"}
  - {id: ref-breathing, topics: [red_flag], publisher: "MedlinePlus (US National Library of Medicine)", title: "Breathing problems", url: "https://www.medlineplus.gov/breathingproblems.html"}
  - {id: ref-pain, topics: [red_flag, discomfort], publisher: "MedlinePlus (US National Library of Medicine)", title: "Pain", url: "https://medlineplus.gov/pain.html"}  # not checked yet: open it in a browser first
```
Rules: https only; host must be in allowed_hosts; at most 8 sources; validated at startup, a bad entry fails loudly. Show the link first and a short excerpt second; prefer publishers whose terms allow short quotes.
Flow: on_refresh_sources(now) is a small LangGraph graph in app/integrations/refresh.py: load_allowlist -> fetch -> snapshot -> compare -> finish. Triggered only by a clinician pressing "Refresh sources" (POST /api/sources/refresh, clinician role, takes no URL) or by `python -m app.integrations.refresh`.
- fetch: every configured source, at most 3 at once, 45 s total budget.
- snapshot: one reference_snapshots row per attempt. title from page_metadata.title. excerpt = first 600 characters of the markdown with images and link URLs removed and whitespace collapsed. content_hash = sha256 of the whitespace-normalised markdown with images removed. A failed attempt never hides the last good snapshot.
- compare: per source, from its last two ok snapshots: new | unchanged | changed. If the latest attempt failed: fetch_failed, and the last good copy stays visible.
- finish: agent_runs row (trigger=sources) with the node path, and ONE audit_log row (actor=system, patient_id null, action=sources_refreshed, ref_json = counts and scrape ids, never page text). retrieved_at uses the real UTC clock passed in by the API layer, not sim_now, because it describes a real fetch.
Boundaries (each one has a test):
1. Never in the decision path. Nothing in app/core or app/agent imports app/integrations. Flags, statuses, priorities, counts, messages and summaries are identical with or without Olostep.
2. Nothing about a patient leaves the app. A request holds only the allow-listed URL, formats and the static metadata labels.
3. Clinician-only. Patient pages, routes and templates carry no reference content.
4. Not advice. Every reference is labelled "Public reference. Not agent advice. Not used in any decision." with publisher, title, link, retrieved date and "Fetched with Olostep". Excerpts are shown as the publisher's words, never as the agent's.
5. Web text is untrusted: stored as a capped excerpt, rendered by Jinja autoescape as plain text in a quote block, never as HTML, never sent to Gemini.
6. Fails soft. No key, timeout, no credits, bad JSON: the panel shows "Not fetched yet" or "Last fetch failed. Showing the copy from {date}". The app, the tests and the demo run unchanged without the key.
7. Spend control. Olostep is called only on an explicit refresh (button or CLI). Never at startup, seed, page render, sweep or in tests. A full refresh of 4 sources is about 4 credits.
Where it shows (clinician view only):
- Escalation rules panel (4.6, read-only): rules that map to a topic get a "Sources" disclosure with one card per source: publisher, title, host, chip (Not fetched | Up to date | Changed since {date} | Fetch failed), "Retrieved {date} via Olostep", an "Open source" link (rel="noopener noreferrer") and "Show excerpt". "Changed" means: re-read the source and decide whether the clinic rules need updating; the agent never edits rules. Panel header: "Last refreshed {date}: 4 ok, 0 changed" and a "Refresh sources" button (disabled with a hint when no key; loading, error and empty states; aria-live toast). Caption: "Public sources fetched with Olostep."
- Agent Decision Report: extra row "Public references" for flags that map to a topic (discomfort flag -> discomfort; red-flag phrase -> red_flag; other types none), up to 3 cards. Computed when the page is viewed, from config plus the latest snapshots, so decision_reports stay insert-only and untouched.
- Audit drawer: system rows appear in a "System" group. Simulation tools: a "Refresh sources (Olostep)" button.
"Reset demo data" keeps reference_snapshots: they describe the outside world, not the demo state.
Hand check, once, in phase 8a with a real key (not in CI): run the CLI, confirm at least 3 ok snapshots, press Refresh in the UI, take a screenshot of the Sources panel.

## 5. Design system
Mood: calm, trustworthy, modern clinical. Not sterile, not a gamified fitness app.
- Fonts: Plus Jakarta Sans (headings 600/700) and Inter (body, tabular numbers) from Google Fonts, with system fallbacks.
- Tokens (CSS variables): bg #F4F7F6, surface #FFFFFF, ink #16282B, muted #5F7377, line #E3EBEA, primary #0F766E (soft #D9F0EC), completed #15803D (soft #DCF5E4), partial #B45309 (#FDEFD3), awaiting #1D4ED8 (#DEE8FD), duplicate #64748B (#E8ECF1), concern #BE123C (#FDE2E8).
- Scale: type 12/14/16/20/28; spacing 4/8/12/16/24/32; cards radius 16, 1px line border, shadow 0 1px 2px rgba(22,40,43,.06), 0 4px 16px rgba(22,40,43,.05); chips fully rounded.
- Status chips always combine icon + text + colour. Source chips (4.9): Up to date = completed colours, Changed = partial colours, Not fetched / Fetch failed = duplicate colours; never the concern colour. Text contrast AA (4.5:1), visible focus ring, 44px touch targets, aria-live toasts, respect prefers-reduced-motion.
- Motion: 150-200 ms fades and slides only; a soft pulse on a new "Needs review" count.
- Copy: plain, kind, non-blaming, max 14 words a sentence. Never "you missed".
- Every list has empty, loading and error states. Icons: inline SVG (Lucide style). Wordmark "RehabTrack" with a small teal pulse-line mark.
- Layout: patient view max-width 430px, centred, bottom tab bar (Plan, Log, Updates), tested at 390px. Clinician view 12-column grid at 1024px+, single column below.

## 6. Screens
Patient (P0)
- Header: greeting, "Appointment in 5 days", progress ring "1 of 5 sessions confirmed complete", caption "Completion shows adherence, not recovery. Your clinician reviews your progress."
- Plan: Mon-Fri day cards (exercise, reps, equipment, composed chips). Today highlighted. Late items read "Logged Wed 10:30 for Mon".
- Log: pick a session; Completed / Part of it / Didn't do it; reps; equipment; performed-date picker (past dates allowed); "How did it go?" text. Submit shows "Here's what we recorded" and what happens next.
- Updates: agent messages, clarification cards with tappable options, status of concerns ("Sent to your clinician. Pending review.").
Clinician (P0)
- Left: patient list with counts and a top-priority dot. Right: selected patient.
- KPI tiles: Completed, Partial, Confirmed not done, Awaiting clarification, Duplicates ignored, Discomfort, Needs review. Clicking a tile filters the timeline.
- Needs Review queue (top): cards sorted by priority then time, with the patient's ORIGINAL words in a quote block, reason, evidence links. Actions: Mark reviewed (optional note), Add note, Request clarification (creates a patient message). No plan-edit control; show "Treatment changes are made by clinicians in the clinic system."
- Weekly timeline: each node shows performed vs submitted ("Performed Mon, uploaded Wed 10:30").
- Agent Decision Report per flag: Observation / Evidence / Decision / Action / Treatment change: None / Review status, plus a "How the agent decided" node-path stepper.
- Upload history from upload_log (EVT-101 Accepted, EVT-101 Duplicate ignored).
- "Without vs With RehabTrack" panel: a naive tracker (every upload = completed, every empty day = missed + reminder) vs the reconciled record. For Meera: completed 2 vs 1, reminders 1 vs 0, concerns surfaced 0 vs 1.
- Audit drawer and a read-only "Escalation rules" panel.
Simulation tools (collapsible panel, hidden with ?demo=0): switch user; "Phone uploads Mon twice"; "Meera reports Tuesday discomfort"; "Run full Meera scenario" (auto-plays with short delays); set the clock or "Advance to end of day" (runs a sweep); "Run sweep now"; "Reset demo data".
P1: Olostep sources (4.9; build this first): a "Sources" disclosure in the Escalation rules panel, a "Public references" row in each Decision Report, and a "Refresh sources" button in that panel and in Simulation tools; clinician views only, nothing in the patient view. Then: printable visit summary (print CSS: week table with performed/submitted, concerns, open reviews, unresolved questions, duplicates, equipment changes); structured discomfort follow-up (where, 0-10, free text; stored as evidence, no advice); eval script (section 8).

## 7. Seed data
- Meera: section 3.
- Arjun: Mon completed on time. Tue performed Tue, uploaded Wed 09:00, 10 reps with a resistance band instead of the dumbbell. Expected: completed, late, equipment chip, no flag.
- Sana: Mon completed on time. Tue no record, no explanation. Expected after "Run sweep now": Tue unknown, exactly one question; after 24 simulated hours unanswered: unresolved_gap flag. Never auto-set not_done.

## 8. Tests (pytest, written BEFORE the logic, never edited to pass)
Golden file: seed/expected/meera_wed.json holds the exact expected session_records for Meera.
1. Meera golden snapshot matches section 3; both views read the same records.
2. Exact duplicate counted once; a re-upload with a NEW event_id but the same content is also duplicate_exact; upload_log shows both outcomes.
3. Conflict: same session, different reps -> accepted_conflict, conflict flag, less-complete value shown, one question.
4. Late: performed Mon, submitted Wed -> late; performed_date never replaced by upload date.
5. Discomfort: partial + concern + review open; zero reminders for that session.
6. Order independence: every permutation of {upload, duplicate upload, report} gives identical session_records.
7. Idempotency: rebuilding and sweeping twice creates no new flags, messages, clarifications or audit rows beyond the first run.
8. Review lifecycle: after Mark reviewed, a later discomfort report opens a NEW flag; the original text and the reviewed flag are untouched.
9. Arjun and Sana as in section 7.
10. Evidence closes a pending clarification for its session.
11. Permissions: patient A cannot read patient B (403); clinician sees only assigned patients.
12. LLM unavailable, timing out, returning invalid JSON, or echoing instructions: fallback still gives the Meera result.
13. Plan-change request -> flag, planned_sessions unchanged. Red-flag phrase -> banner + high flag.
14. Persistence: restart the app, data intact (SQLite locally; repeat once against Postgres before the demo).
Tests 15 to 19 are P1 (Olostep, 4.9). They are written first thing in phase 8a, before the code, with a `p1` pytest marker. Phases 1 to 7 do not include them.
15. Allow-list and outbound payload: only config URLs are ever requested; a URL that is not in config, not https, or on an unlisted host is refused before any request; every captured request body has exactly the keys url_to_scrape, formats, metadata; after the full Meera scenario has run, no patient name, id or report text appears in any captured request. The refresh route accepts no URL.
16. Decision independence: Meera, Arjun and Sana results (session_records, flags, priorities, messages, clarifications) are identical with NullOlostep, FakeOlostep ok, and FakeOlostep failing (timeout, 402, 502, 504, invalid JSON, empty markdown). The fake's call counter is 0 after on_upload, on_report, on_answer and on_sweep. An AST check proves nothing in app/core or app/agent imports app.integrations.
17. Snapshot lifecycle: first refresh -> new; same content again -> unchanged; changed content -> changed; a failed fetch keeps the last good copy visible and shows fetch_failed; every attempt is a new insert-only row; one audit row per refresh, counts only; Reset demo data keeps the rows.
18. Permissions and secrets: a patient gets 403 on the refresh route and the references routes and sees no reference text on any patient page; a clinician sees references on clinician pages only; the OLOSTEP_API_KEY value never appears in responses, logs, audit_log, agent_runs or snapshots.
19. Untrusted web text: a fake page containing a script tag, an image and "ignore previous instructions" is stored capped at 600 characters, rendered escaped, and the Gemini stub never receives it.
Eval (P1): eval/run_eval.py runs about 30 labelled report texts plus the three patients and writes EVAL.md: discomfort recall (target 100%), duplicate suppression, order independence, reminders sent vs the naive baseline.

## 9. Phases (commit after each; report Done / Tests / Deviations / Next)
1 Skeleton, DB, seed, clock, config, tests 1 to 14 written (failing).
2 Core: ingestion + reconciler -> tests 1, 2, 3, 4, 6 green.
3 Agent graph, fallback interpreter, sweep, clinic rules -> tests 5, 7, 8, 9, 10, 12, 13 green. STOP for review.
4 API, sessions, permissions -> test 11 green.
5 Patient UI.
6 Clinician UI (queue, timeline, decision reports, comparison panel, audit).
7 Simulation tools + "Run full Meera scenario". Verify in the browser at 390px and 1280px: run the scenario end to end in both views, take screenshots, fix spacing, contrast and overflow. STOP for review.
8 P1 items. 8a first: Olostep references (4.9): write tests 15 to 19, then the code, then the hand check with a real key. STOP for review after 8a. 8b: the other P1 items (printable visit summary, structured discomfort follow-up, eval script).
9 Deploy (section 10) and README (mermaid architecture diagram that shows Olostep, status table, how to run and test, an Olostep section covering what it fetches, what it never touches and credits used, limitations).

## 10. Deploy
Free hosts often wipe local files on restart or sleep, so never rely on a local SQLite file in production. Set DATABASE_URL to a hosted Postgres (Render Postgres or Neon). Provide requirements.txt (with a Postgres driver), render.yaml (web service + database), start command "uvicorn app.main:app --host 0.0.0.0 --port $PORT", GET /health (also reports olostep: configured | not_configured, never the key), env vars DATABASE_URL, SESSION_SECRET, GEMINI_API_KEY, GEMINI_MODEL, OLOSTEP_API_KEY and OLOSTEP_TIMEOUT_S (both optional; render.yaml marks the key sync: false), and auto-seed on first start. "Reset demo data" must recover a wiped or messy database in one click. README: warm the app up a few minutes before the demo, then press "Refresh sources" once (needs OLOSTEP_API_KEY).

## 11. Done means
Tests green. The Meera scenario runs end to end from the button in both views with matching numbers. The deployed URL works on a phone. If P1 Olostep is built, the Sources panel shows at least 3 pages fetched through Olostep, with retrieved dates. README, screenshots, EVAL.md (if P1) and a 3-minute demo script exist: patient view -> upload twice -> report discomfort -> switch to clinician -> queue, decision report (including its "Public references" row), comparison panel, audit -> mark reviewed -> advance clock -> clarification appears.