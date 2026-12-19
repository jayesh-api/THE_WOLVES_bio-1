from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.interpreter import interpret_report_rules
from app.main import create_app


def _switch(client: TestClient, user_id: str) -> None:
    res = client.post("/api/auth/switch", json={"user_id": user_id})
    assert res.status_code == 200


def test_multilingual_settings_and_hindi_marathi_rules(clean_app_env, sim_now) -> None:
    app = create_app()
    with TestClient(app) as client:
        _switch(client, "user-arjun")
        r = client.post("/api/patients/arjun/settings", json={"language": "hi"})
        assert r.status_code == 200
        assert r.json()["language"] == "hi"

        wk = client.get("/api/patients/arjun/week")
        assert wk.status_code == 200
        assert wk.json()["preferences"]["language"] == "hi"

        r2 = client.post("/api/patients/arjun/settings", json={"language": "mr"})
        assert r2.status_code == 200
        assert r2.json()["language"] == "mr"

    ext_hi = interpret_report_rules(
        text="मैंने आधा ही किया क्योंकि घुटने में दर्द था",
        target_reps=10,
        scheduled_date="2026-12-23",
        now=sim_now,
    )
    assert ext_hi.discomfort is True
    assert ext_hi.completion == "partial"

    ext_mr = interpret_report_rules(
        text="आज व्यायाम पूर्ण केले, काही दुखणे नाही",
        target_reps=10,
        scheduled_date="2026-12-23",
        now=sim_now,
    )
    assert ext_mr.completion == "full"


def test_shop_catalog_and_patient_bag_permissions(clean_app_env) -> None:
    app = create_app()
    with TestClient(app) as client:
        cat = client.get("/api/shop/catalog")
        assert cat.status_code == 200
        ids = {item["id"] for item in cat.json()["items"]}
        assert "fitbit-charge-6" in ids
        assert "fitbit-inspire-3" in ids

        _switch(client, "user-arjun")
        assert client.get("/api/patients/meera/shop/bag").status_code == 403

        add_res = client.post("/api/patients/arjun/shop/bag", json={"item_id": "fitbit-charge-6", "delta": 1})
        assert add_res.status_code == 200
        assert add_res.json()["total_qty"] == 1
        assert add_res.json()["total_inr"] == 14999

        chk = client.post("/api/patients/arjun/shop/checkout")
        assert chk.status_code == 200
        assert chk.json()["total_qty"] == 0

        page = client.get("/shop")
        assert page.status_code == 200
        assert "Fitbit Charge 6" in page.text


def test_medications_taken_and_missed_tracking(clean_app_env) -> None:
    app = create_app()
    with TestClient(app) as client:
        _switch(client, "user-arjun")
        initial = client.get("/api/patients/arjun/medications")
        assert initial.status_code == 200
        data = initial.json()
        assert data["summary"]["taken"] >= 1
        assert data["summary"]["missed"] >= 1

        pending = [m for m in data["medications"] if m["today_status"] == "pending"]
        assert len(pending) >= 1
        med_id = pending[0]["id"]

        mark_taken = client.post(
            f"/api/patients/arjun/medications/{med_id}/log",
            json={"status": "taken", "note": "With water"},
        )
        assert mark_taken.status_code == 200
        updated = mark_taken.json()
        row = next(m for m in updated["medications"] if m["id"] == med_id)
        assert row["today_status"] == "taken"

        custom = client.post(
            "/api/patients/arjun/medications",
            json={
                "name": "Vitamin B12",
                "dosage": "1 capsule",
                "slot": "morning",
                "schedule_time": "09:00",
                "instructions": "After breakfast",
            },
        )
        assert custom.status_code == 200
        assert any(m["name"] == "Vitamin B12" for m in custom.json()["medications"])

        page = client.get("/medications")
        assert page.status_code == 200
        assert "Medication Reminder" in page.text


def test_notifications_missed_session_and_safety_guard(clean_app_env) -> None:
    app = create_app()
    with TestClient(app) as client:
        # Sana Tue has no record -> sweep creates clarification ("forgot to log")
        _switch(client, "user-sana")
        sweep = client.post("/api/sim/sweep", json={"patient_id": "sana"})
        assert sweep.status_code == 200

        notif_res = client.get("/api/patients/sana/notifications")
        assert notif_res.status_code == 200
        sana_notifs = notif_res.json()["notifications"]
        assert any(n["category"] == "session" and n["kind"] == "forgot_to_log" for n in sana_notifs)

        first_session_id = next(n["id"] for n in sana_notifs if n["category"] == "session")
        dis = client.post("/api/patients/sana/notifications/dismiss", json={"notification_id": first_session_id})
        assert dis.status_code == 200
        assert all(n["id"] != first_session_id for n in dis.json()["notifications"])

        # Meera Tue discomfort -> ZERO session reminder notifications for meera-2026-12-22
        client.post("/api/sim/meera-step2")
        _switch(client, "user-meera")
        meera_notifs = client.get("/api/patients/meera/notifications").json()["notifications"]
        assert all(n.get("planned_session_id") != "meera-2026-12-22" for n in meera_notifs)

        p_html = client.get("/patient")
        assert p_html.status_code == 200
        assert "rejoy-i18n.js" in p_html.text
        assert "rejoyVoiceAssistant" in p_html.text


def test_voice_assistant_endpoint_and_gemini_stub(clean_app_env, db_session) -> None:
    from app.api.extras_routes import answer_app_assistant

    class FakeVoiceLLM:
        def generate(self, prompt: str) -> str:
            assert "Fitbit Charge 6" in prompt
            assert "Vitamin D3" in prompt
            return '{"reply": "You took Vitamin D3 and missed Calcium today. You can browse Fitbit Charge 6 in Shop.", "suggested_action": "medications"}'

    res_llm = answer_app_assistant(
        db_session,
        patient_id="arjun",
        question="Which meds did I take and is Fitbit available?",
        language="en",
        llm_client=FakeVoiceLLM(),
    )
    assert res_llm["source"] == "llm"
    assert res_llm["suggested_action"] == "medications"
    assert "Vitamin D3" in res_llm["reply"]

    app = create_app()
    with TestClient(app) as client:
        _switch(client, "user-arjun")
        assert (
            client.post("/api/patients/meera/assistant", json={"question": "Hello", "language": "en"}).status_code
            == 403
        )

        r_en = client.post(
            "/api/patients/arjun/assistant",
            json={"question": "Which medicines did I miss?", "language": "en"},
        )
        assert r_en.status_code == 200
        assert r_en.json()["suggested_action"] == "medications"
        assert "Calcium" in r_en.json()["reply"]

        r_hi = client.post(
            "/api/patients/arjun/assistant",
            json={"question": "शॉप में क्या है?", "language": "hi"},
        )
        assert r_hi.status_code == 200
        assert r_hi.json()["language"] == "hi"
        assert r_hi.json()["suggested_action"] == "shop"

        r_rf = client.post(
            "/api/patients/arjun/assistant",
            json={"question": "I have chest pain right now", "language": "mr"},
        )
        assert r_rf.status_code == 200
        assert "थांबवा" in r_rf.json()["reply"] or "डॉ. राव" in r_rf.json()["reply"]


def test_voice_audio_gemini_endpoints_and_mascot_render(clean_app_env, db_session, monkeypatch) -> None:
    from app.api.extras_routes import answer_app_assistant, process_voice_audio

    class FakeAudioGemini:
        def generate_with_audio(self, prompt: str, audio_bytes: bytes, mime_type: str = "audio/webm") -> str:
            assert len(audio_bytes) > 0
            assert "audio/webm" in mime_type
            if "Transcribe" in prompt:
                return '{"transcript": "आज मैंने एक्सरसाइज पूरी की"}'
            return '{"transcript": "What meds did I miss?", "reply": "You missed Calcium + Magnesium today.", "suggested_action": "medications"}'

    tr = process_voice_audio(
        db_session,
        patient_id="arjun",
        audio_bytes=b"FAKEWEBMBYTES",
        mime_type="audio/webm;codecs=opus",
        language="hi",
        mode="transcribe",
        llm_client=FakeAudioGemini(),
    )
    assert tr["transcript"] == "आज मैंने एक्सरसाइज पूरी की"

    ask = process_voice_audio(
        db_session,
        patient_id="arjun",
        audio_bytes=b"FAKEWEBMBYTES",
        mime_type="audio/webm",
        language="en",
        mode="ask",
        llm_client=FakeAudioGemini(),
    )
    assert ask["suggested_action"] == "medications"
    assert "Calcium" in ask["reply"]

    # Free conversational answer + history preservation (even if Gemini replies as plain text)
    class FreePlainGemini:
        def generate(self, prompt: str) -> str:
            assert "What helps knee stiffness in the morning?" in prompt
            assert "BE FREE & NON-REPETITIVE" in prompt
            return "Warm gentle ankle pumps before standing can ease early morning stiffness."

    free_res = answer_app_assistant(
        db_session,
        patient_id="arjun",
        question="Can you suggest anything extra?",
        language="en",
        history=[{"role": "user", "text": "What helps knee stiffness in the morning?"}],
        mode="search",
        llm_client=FreePlainGemini(),
    )
    assert free_res["source"] == "llm"
    assert "ankle pumps" in free_res["reply"]

    app = create_app()
    with TestClient(app) as client:
        _switch(client, "user-arjun")
        p_html = client.get("/patient").text
        m_html = client.get("/medications").text
        s_html = client.get("/shop").text
        for html in (p_html, m_html, s_html):
            assert "rejoy-ai-fab" not in html
            assert "rejoy-ai-bar" in html
            assert 'href="#i-mic"' in html
            assert 'href="#i-waveform"' in html
            assert 'href="#i-search"' in html
            assert "siri-orb-wrap" in html
            assert "data-rejoy-eyes" in html
            assert "notif-drawer-title" in html
            assert "settings-sheet-title" in html
            assert "Main navigation" in html



def test_vercel_entrypoint_and_serverless_sqlite_path(monkeypatch) -> None:
    from app.config import Settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    assert Settings().database_url == "sqlite:////tmp/rehabtrack.db"

    from app.main import app as vercel_entry_app

    assert vercel_entry_app.title == "Rejoy"


def test_patient_plan_structure_and_interactive_day_schedule(clean_app_env) -> None:
    import re
    from html.parser import HTMLParser

    app = create_app()
    with TestClient(app) as client:
        _switch(client, "user-arjun")
        html = client.get("/patient").text

    # No <template> nested inside <svg> (breaks Alpine importNode in browsers)
    svgs = re.findall(r"<svg[\s\S]*?</svg>", html)
    assert all("<template" not in s for s in svgs)

    # Full-width 3-column Plan/Log/Updates tab switcher + interactive schedule triggers
    assert "grid grid-cols-3" in html
    assert html.count("openConfirmedSchedule()") >= 2
    assert html.count("openSessionDetail(sess)") >= 3
    assert "Day schedule" in html
    assert "Scheduled exercise" in html

    # Verify balanced HTML tags on /patient (no stray </div> closing <main> / x-data early)
    void = {"meta", "link", "br", "hr", "img", "input", "source", "circle", "path", "rect", "line", "polygon", "polyline", "ellipse", "use"}

    class TagBalanceParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.stack: list[str] = []
            self.errors: list[str] = []

        def handle_starttag(self, tag: str, attrs) -> None:
            if tag not in void:
                self.stack.append(tag)

        def handle_endtag(self, tag: str) -> None:
            if tag in void:
                return
            if not self.stack or self.stack[-1] != tag:
                self.errors.append(f"mismatch:{tag}@{self.getpos()}")
                while self.stack and self.stack[-1] != tag:
                    self.stack.pop()
                if self.stack:
                    self.stack.pop()
            else:
                self.stack.pop()

    parser = TagBalanceParser()
    parser.feed(html)
    assert parser.errors == []
    assert parser.stack == []


def test_pwa_standalone_manifest_sw_and_icons(clean_app_env) -> None:
    app = create_app()
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert '<link rel="manifest" href="/manifest.webmanifest">' in home.text
        assert 'name="apple-mobile-web-app-capable" content="yes"' in home.text
        assert 'name="mobile-web-app-capable" content="yes"' in home.text

        manifest_res = client.get("/manifest.webmanifest")
        assert manifest_res.status_code == 200
        assert "application/manifest+json" in manifest_res.headers["content-type"]
        m = manifest_res.json()
        assert m["display"] == "standalone"
        assert m["scope"] == "/"
        assert m["start_url"] == "/"
        sizes = {icon["sizes"]: icon for icon in m["icons"]}
        assert "192x192" in sizes
        assert "512x512" in sizes
        for icon in m["icons"]:
            icon_res = client.get(icon["src"])
            assert icon_res.status_code == 200
            assert icon_res.content[:8] == b"\x89PNG\r\n\x1a\n"

        sw_res = client.get("/sw.js")
        assert sw_res.status_code == 200
        assert "javascript" in sw_res.headers["content-type"]
        assert sw_res.headers.get("service-worker-allowed") == "/"
        assert "addEventListener('fetch'" in sw_res.text


def test_password_gate_hashes_no_leak_and_lockout(clean_app_env, monkeypatch) -> None:
    from app.auth import hash_secret

    secret_user = "rejoy_owner_981"
    secret_pass = "K9#mP4vR!2xQ7z"
    u_hash = hash_secret(secret_user)
    p_hash = hash_secret(secret_pass)
    assert secret_user not in u_hash
    assert secret_pass not in p_hash

    monkeypatch.setenv("APP_LOGIN_USERNAME_HASH", u_hash)
    monkeypatch.setenv("APP_LOGIN_PASSWORD_HASH", p_hash)

    app = create_app()
    with TestClient(app) as client:
        # Locked "/" shows Sign-In form, NEVER discloses credentials, hashes, or account names
        home = client.get("/")
        assert home.status_code == 200
        assert "Enter credentials" in home.text
        assert secret_user not in home.text
        assert secret_pass not in home.text
        assert u_hash not in home.text
        assert p_hash not in home.text
        assert "user-meera" not in home.text
        assert "Dr. Rao" not in home.text

        # Unauthenticated switch/users/data routes are strictly rejected
        assert client.get("/api/auth/users").status_code == 401
        assert client.post("/api/auth/switch", json={"user_id": "user-arjun"}).status_code == 401
        assert client.get("/api/patients/arjun/week").status_code == 401
        assert client.get("/patient", follow_redirects=False).status_code == 302
        assert client.get("/clinician", follow_redirects=False).status_code == 302

        # Wrong username or wrong password gets generic 401 error
        bad1 = client.post("/api/auth/login", json={"username": "wrong", "password": secret_pass})
        assert bad1.status_code == 401
        bad2 = client.post("/api/auth/login", json={"username": secret_user, "password": "wrong"})
        assert bad2.status_code == 401
        assert bad1.json()["detail"] == bad2.json()["detail"]

        # Valid login unlocks account chooser and session switching
        ok = client.post("/api/auth/login", json={"username": secret_user, "password": secret_pass})
        assert ok.status_code == 200
        assert client.get("/api/auth/users").status_code == 200
        home_unlocked = client.get("/")
        assert "Lock &amp; sign out" in home_unlocked.text
        assert "Arjun" in home_unlocked.text

        sw = client.post("/api/auth/switch", json={"user_id": "user-arjun"})
        assert sw.status_code == 200
        assert client.get("/api/patients/arjun/week").status_code == 200

        # Logout locks everything again
        out = client.post("/api/auth/logout")
        assert out.status_code == 200
        assert client.get("/api/auth/users").status_code == 401
        assert client.get("/api/patients/arjun/week").status_code == 401
        assert client.post("/api/auth/switch", json={"user_id": "user-arjun"}).status_code == 401

        # Brute-force protection locks out after 6 failed tries
        for _ in range(6):
            r = client.post("/api/auth/login", json={"username": secret_user, "password": "bad"})
            assert r.status_code == 401
        locked_out = client.post("/api/auth/login", json={"username": secret_user, "password": secret_pass})
        assert locked_out.status_code == 429


def test_vercel_without_credentials_fails_closed(clean_app_env, monkeypatch) -> None:
    monkeypatch.setenv("VERCEL", "1")
    app = create_app()
    with TestClient(app) as client:
        assert client.get("/api/auth/users").status_code == 401
        assert client.post("/api/auth/switch", json={"user_id": "user-arjun"}).status_code == 401
        login_res = client.post("/api/auth/login", json={"username": "anything", "password": "any"})
        assert login_res.status_code == 503






