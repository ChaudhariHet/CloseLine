from datetime import datetime, timedelta, timezone
import importlib
import os
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

import httpx
from fastapi.testclient import TestClient


class TestScoring(unittest.TestCase):
    def test_hot_warm_cold_rules_and_next_action(self):
        from app.scoring import next_action, score_breakdown, score_lead

        hot_data = {
            "company_size": 500,
            "industry": "FinTech",
            "job_title": "VP Marketing",
            "pricing_page_views": 3,
            "website_visits": 12,
            "last_active_days": 2,
        }
        score, tier, reasons = score_lead(hot_data)
        b = score_breakdown(hot_data)
        self.assertEqual(score, 94)
        self.assertEqual(tier, "Hot")
        self.assertEqual(b["fit_score"], 37)
        self.assertEqual(b["intent_score"], 57)
        self.assertEqual(b["fit_score"] + b["intent_score"], score)
        self.assertEqual(b["fit_reasons"] + b["intent_reasons"], reasons)
        self.assertEqual(next_action(tier), "Call today")

        warm_data = {
            "company_size": 80,
            "industry": "SaaS",
            "job_title": "Marketing Manager",
            "pricing_page_views": 1,
            "website_visits": 5,
            "last_active_days": 14,
        }
        w_score, w_tier, _ = score_lead(warm_data)
        self.assertEqual(w_score, 48)
        self.assertEqual(w_tier, "Warm")
        self.assertEqual(next_action(w_tier), "Send industry example")

        cold_data = {
            "company_size": 20,
            "industry": "Education",
            "job_title": "Analyst",
            "pricing_page_views": 0,
            "website_visits": 2,
            "last_active_days": 45,
        }
        c_score, c_tier, _ = score_lead(cold_data)
        self.assertEqual(c_score, 5)
        self.assertEqual(c_tier, "Cold")
        self.assertEqual(next_action(c_tier), "Add to nurture list")

    def test_score_gap_for_cold_warm_hot(self):
        from app.scoring import score_gap

        cold = {
            "company_size": 20,
            "industry": "Education",
            "job_title": "Analyst",
            "pricing_page_views": 0,
            "website_visits": 2,
            "last_active_days": 45,
        }
        g_cold = score_gap(cold)
        self.assertEqual(g_cold["next_tier"], "Warm")
        self.assertEqual(g_cold["points_needed"], 40)
        self.assertEqual(len(g_cold["suggestions"]), 6)

        warm = {
            "company_size": 250,
            "industry": "SaaS",
            "job_title": "Marketing Manager",
            "pricing_page_views": 2,
            "website_visits": 10,
            "last_active_days": 15,
        }
        g_warm = score_gap(warm)
        self.assertEqual(g_warm["next_tier"], "Hot")
        self.assertEqual(g_warm["points_needed"], 8)
        self.assertTrue(any("Pricing page views" in s["label"] for s in g_warm["suggestions"]))

        hot = {
            "company_size": 1500,
            "industry": "SaaS",
            "job_title": "VP Sales",
            "pricing_page_views": 3,
            "website_visits": 15,
            "last_active_days": 1,
        }
        g_hot = score_gap(hot)
        self.assertIsNone(g_hot["next_tier"])
        self.assertEqual(g_hot["points_needed"], 0)
        self.assertEqual(g_hot["suggestions"], [])


class TestDraftSafetyAndFallback(unittest.TestCase):
    def test_clean_templates_have_no_flags(self):
        from app.followup import check_draft_safety, template, template_second

        lead = {
            "full_name": "Priya Nair",
            "company_name": "Acme FinTech",
            "industry": "FinTech",
            "tier": "Hot",
            "generated_email_subject": "Priya, faster lead follow-up at Acme FinTech",
        }
        t1 = template(lead)
        t2 = template_second(lead)
        self.assertEqual(check_draft_safety(t1["subject_line"], t1["email_body"]), [])
        self.assertEqual(check_draft_safety(t2["subject_line"], t2["email_body"]), [])

    def test_flags_invented_prices_percentages_and_reply_open_claims(self):
        from app.followup import check_draft_safety

        flags = check_draft_safety(
            "Boost conversion by 35%",
            "Plans start at $99/mo. Thanks for your reply — I saw you opened my last email.",
        )
        self.assertEqual(len(flags), 4)

    def test_rate_limit_fallback_and_safe_logging(self):
        from app import followup

        fake_key = "test-secret-gemini-key-12345"
        secret_user_body = "Lead email priya@acme.com private prompt details"
        req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/test:generateContent")
        resp = httpx.Response(
            429,
            request=req,
            json={"error": {"status": "RESOURCE_EXHAUSTED", "message": f"{secret_user_body} {fake_key}"}},
        )
        err = httpx.HTTPStatusError("429 Too Many Requests", request=req, response=resp)

        lead = {
            "full_name": "Priya Nair",
            "company_name": "Acme FinTech",
            "industry": "FinTech",
            "job_title": "VP Marketing",
            "tier": "Hot",
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_key}):
            with patch.object(followup.httpx, "post", side_effect=err):
                with self.assertLogs("uvicorn.error", level="WARNING") as cm:
                    out = followup.generate(lead)

        self.assertEqual(out["source"], "template")
        self.assertIn("rate limit", (out.get("notice") or "").lower())
        joined_logs = "\n".join(cm.output)
        self.assertIn("429", joined_logs)
        self.assertIn("RESOURCE_EXHAUSTED", joined_logs)
        self.assertNotIn(fake_key, joined_logs)
        self.assertNotIn("priya@acme.com", joined_logs)
        self.assertNotIn("private prompt details", joined_logs)


class _IsolatedAppTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp()
        cls._db_path = os.path.join(cls._tmpdir, "test_closeline.db")
        cls._env_patch = patch.dict(
            os.environ,
            {
                "DATABASE_URL": "sqlite:///" + cls._db_path.replace("\\", "/"),
                "GEMINI_API_KEY": "",
                "SIGNUP_CODE": "invite-secret",
                "SESSION_SECRET": "test-session-secret-only",
                "ENV": "development",
            },
        )
        cls._env_patch.start()
        import app.db
        import app.email_provider
        import app.jobs
        import app.main
        import app.security

        importlib.reload(app.security)
        importlib.reload(app.db)
        importlib.reload(app.email_provider)
        importlib.reload(app.jobs)
        importlib.reload(app.main)
        cls.main_mod = app.main
        cls.db_mod = app.db
        cls.email_mod = app.email_provider
        cls.jobs_mod = app.jobs
        cls.security_mod = app.security

    @classmethod
    def tearDownClass(cls):
        cls.main_mod.engine.dispose()
        cls._env_patch.stop()
        try:
            os.remove(cls._db_path)
            os.rmdir(cls._tmpdir)
        except OSError:
            pass

    def setUp(self):
        self.security_mod.rate_limiter.reset()
        with self.db_mod.Session() as s:
            s.query(self.db_mod.EmailSend).delete()
            s.query(self.db_mod.Suppression).delete()
            s.query(self.db_mod.Job).delete()
            s.query(self.db_mod.Lead).delete()
            s.query(self.db_mod.User).delete()
            s.commit()

    def _new_client(self):
        return TestClient(self.main_mod.app)

    def _signup(self, client, email="user@example.com", password="password123", invite_code="invite-secret"):
        r = client.post(
            "/api/auth/signup",
            json={"email": email, "password": password, "invite_code": invite_code},
        )
        return r


class TestAPI(_IsolatedAppTestCase):
    def setUp(self):
        super().setUp()
        self.client = self._new_client()
        r = self._signup(self.client, "owner@example.com")
        self.assertEqual(r.status_code, 200)
        self.api_key = r.json()["api_key"]

    def tearDown(self):
        self.client.close()

    def test_pages_and_seed_data(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/app").status_code, 200)
        leads = self.client.get("/api/leads").json()
        self.assertEqual(len(leads), 25)
        self.assertEqual(len({l["email"] for l in leads}), 25)

    def test_ingest_single_ai_call_and_duplicate_merge(self):
        payload = {
            "full_name": "Priya Nair",
            "email": "Priya@Example.com",
            "company_name": "Acme FinTech",
            "company_size": 500,
            "industry": "FinTech",
            "job_title": "VP Marketing",
            "website_visits": 12,
            "pricing_page_views": 3,
            "last_active_days": 2,
        }
        mock_gen = MagicMock(
            return_value={
                "subject_line": "Priya, faster lead follow-up",
                "email_body": "Hi Priya, CloseLine helps FinTech teams prioritize inquiries.",
                "source": "ai",
                "notice": None,
            }
        )
        with patch.object(self.main_mod, "generate", mock_gen):
            r1 = self.client.post(
                "/api/leads/ingest?draft_now=true",
                headers={"X-API-Key": self.api_key},
                json=payload,
            )
            self.assertEqual(r1.status_code, 200)
            d1 = r1.json()
            self.assertFalse(d1["duplicate"])
            self.assertEqual(d1["email"], "priya@example.com")
            self.assertEqual(d1["score"], 94)
            self.assertEqual(d1["draft_source"], "ai")
            self.assertEqual(mock_gen.call_count, 1)

            r2 = self.client.post(
                "/api/leads/ingest?draft_now=true",
                headers={"X-API-Key": self.api_key},
                json={**payload, "email": "PRIYA@example.com", "company_size": 1500},
            )
            self.assertEqual(r2.status_code, 200)
            d2 = r2.json()
            self.assertTrue(d2["duplicate"])
            self.assertEqual(d2["id"], d1["id"])
            self.assertEqual(d2["score"], 97)
            self.assertEqual(len(self.client.get("/api/leads").json()), 26)
            self.assertEqual(mock_gen.call_count, 1)

    def test_csv_upload_dedupe_and_skip(self):
        csv_body = (
            "full_name,email,company_name,company_size,industry,job_title,website_visits,pricing_page_views,last_active_days\n"
            "Neha Verma,neha@example.com,Orbit SaaS,300,SaaS,Director Ops,5,1,3\n"
            "Neha Verma,NEHA@example.com,Orbit SaaS,400,SaaS,Director Ops,6,2,2\n"
            "Bad Row,not-an-email,Bad Co,10,SaaS,Analyst,0,0,10\n"
        )
        r = self.client.post(
            "/api/leads/upload-csv",
            files={"file": ("leads.csv", csv_body.encode("utf-8"), "text/csv")},
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"added": 1, "updated": 1, "skipped_rows": [4]})

    def test_followup_stage_reminder_and_analytics_flow(self):
        a0 = self.client.get("/api/analytics").json()
        self.assertEqual(a0["total_leads"], 25)
        self.assertIsNone(a0["median_capture_to_approved_minutes"])

        lead_id = self.client.get("/api/leads").json()[0]["id"]
        gen = self.client.post(f"/api/leads/{lead_id}/generate-followup").json()
        self.assertEqual(gen["draft_source"], "template")
        self.assertEqual(gen["draft_flags"], [])

        sent = self.client.post(
            f"/api/leads/{lead_id}/send-followup",
            json={"subject": gen["generated_email_subject"], "body": gen["generated_email_body"]},
        ).json()
        self.assertEqual(sent["status"], "sent")
        self.assertEqual(sent["stage"], "Contacted")
        self.assertIsNotNone(sent["followup_due_at"])
        self.assertFalse(sent["followup_due"])

        due = self.client.post(f"/api/leads/{lead_id}/make-due-now").json()
        self.assertTrue(due["followup_due"])

        gen2 = self.client.post(f"/api/leads/{lead_id}/generate-second-followup").json()
        self.assertEqual(gen2["second_draft_source"], "template")
        self.assertEqual(gen2["second_draft_flags"], [])
        self.assertIn("following up", gen2["second_email_body"].lower())

        sent2 = self.client.post(
            f"/api/leads/{lead_id}/send-second-followup",
            json={"subject": gen2["second_email_subject"], "body": gen2["second_email_body"]},
        ).json()
        self.assertIsNotNone(sent2["second_sent_at"])
        self.assertFalse(sent2["followup_due"])

        lead2_id = self.client.get("/api/leads").json()[1]["id"]
        self.client.post(f"/api/leads/{lead2_id}/send-followup", json={"subject": "S", "body": "B"})
        qual = self.client.patch(f"/api/leads/{lead2_id}/stage", json={"stage": "Qualified"}).json()
        self.assertEqual(qual["stage"], "Qualified")
        self.assertIsNone(qual["followup_due_at"])
        self.assertEqual(self.client.post(f"/api/leads/{lead2_id}/make-due-now").status_code, 400)

        a1 = self.client.get("/api/analytics").json()
        self.assertEqual(a1["sent_count"], 2)
        self.assertIsNotNone(a1["median_capture_to_approved_minutes"])
        self.assertEqual(a1["by_stage"]["Contacted"], 1)
        self.assertEqual(a1["by_stage"]["Qualified"], 1)


class TestMultiUserSecurityAndLimits(_IsolatedAppTestCase):
    def test_signup_invite_code_bcrypt_cookie_and_logout(self):
        c = self._new_client()
        self.assertEqual(c.get("/api/leads").status_code, 401)
        self.assertEqual(c.get("/api/analytics").status_code, 401)

        with patch.dict(os.environ, {"SIGNUP_CODE": ""}):
            self.assertEqual(self._signup(c, "nobody@example.com", invite_code="x").status_code, 503)

        self.assertEqual(self._signup(c, "a@example.com", invite_code="wrong-code").status_code, 403)

        with patch.dict(os.environ, {"ENV": "production"}):
            c_prod = TestClient(self.main_mod.app, base_url="https://testserver")
            res = self._signup(c_prod, "a@example.com", password="my-strong-password", invite_code="invite-secret")
            self.assertEqual(res.status_code, 200)
            cookie_hdr = res.headers.get("set-cookie", "").lower()
            self.assertIn("httponly", cookie_hdr)
            self.assertIn("samesite=lax", cookie_hdr)
            self.assertIn("secure", cookie_hdr)
            self.assertNotIn("password_hash", res.text)
            self.assertNotIn("api_key_hash", res.text)

            with self.db_mod.Session() as s:
                u = s.query(self.db_mod.User).filter_by(email="a@example.com").first()
                self.assertIsNotNone(u)
                self.assertTrue(u.password_hash.startswith("$2"))
                self.assertNotEqual(u.password_hash, "my-strong-password")

            self.assertEqual(c_prod.get("/api/auth/me").status_code, 200)
            self.assertEqual(c_prod.post("/api/auth/logout").status_code, 200)
            self.assertEqual(c_prod.get("/api/auth/me").status_code, 401)
            self.assertEqual(c_prod.get("/api/leads").status_code, 401)
            c_prod.close()

        bad_login = c.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong"})
        self.assertEqual(bad_login.status_code, 401)
        ok_login = c.post("/api/auth/login", json={"email": "a@example.com", "password": "my-strong-password"})
        self.assertEqual(ok_login.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 200)
        c.close()

    def test_user_a_cannot_read_or_modify_user_b_leads(self):
        client_a = self._new_client()
        client_b = self._new_client()
        ra = self._signup(client_a, "alpha@example.com")
        rb = self._signup(client_b, "beta@example.com")
        self.assertEqual(ra.status_code, 200)
        self.assertEqual(rb.status_code, 200)
        key_a = ra.json()["api_key"]
        key_b = rb.json()["api_key"]

        leads_a = client_a.get("/api/leads").json()
        leads_b = client_b.get("/api/leads").json()
        self.assertEqual(len(leads_a), 25)
        self.assertEqual(len(leads_b), 25)
        self.assertTrue({l["id"] for l in leads_a}.isdisjoint({l["id"] for l in leads_b}))

        b_lead_id = leads_b[0]["id"]
        self.assertEqual(client_a.post(f"/api/leads/{b_lead_id}/generate-followup").status_code, 404)
        self.assertEqual(client_a.post(f"/api/leads/{b_lead_id}/send-followup", json={"subject": "S", "body": "B"}).status_code, 404)
        self.assertEqual(client_a.patch(f"/api/leads/{b_lead_id}/stage", json={"stage": "Closed"}).status_code, 404)
        self.assertEqual(client_a.post(f"/api/leads/{b_lead_id}/make-due-now").status_code, 404)
        self.assertEqual(client_a.post(f"/api/leads/{b_lead_id}/generate-second-followup").status_code, 404)
        self.assertEqual(client_a.post(f"/api/leads/{b_lead_id}/send-second-followup", json={"subject": "S", "body": "B"}).status_code, 404)

        # Same lead email ingested for A and B stays isolated per owner
        shared_lead = {
            "full_name": "Shared Contact",
            "email": "shared@company.com",
            "company_name": "Shared Co",
            "company_size": 300,
            "industry": "SaaS",
            "job_title": "VP Sales",
        }
        la = client_a.post("/api/leads/ingest", headers={"X-API-Key": key_a}, json=shared_lead).json()
        lb = client_b.post("/api/leads/ingest", headers={"X-API-Key": key_b}, json=shared_lead).json()
        self.assertFalse(la["duplicate"])
        self.assertFalse(lb["duplicate"])
        self.assertNotEqual(la["id"], lb["id"])

        # Reset for A does not touch B's leads
        self.assertEqual(client_a.post("/api/demo/reset").json()["count"], 25)
        self.assertEqual(len(client_b.get("/api/leads").json()), 26)
        client_a.close()
        client_b.close()

    def test_webhook_requires_valid_api_key_and_supports_rotation(self):
        c = self._new_client()
        r = self._signup(c, "hook@example.com")
        old_key = r.json()["api_key"]
        payload = {
            "full_name": "Lead One",
            "email": "lead1@example.com",
            "company_name": "Acme",
            "company_size": 100,
            "industry": "SaaS",
            "job_title": "Founder",
        }
        # Cookie session alone must NOT authenticate the webhook
        self.assertEqual(c.post("/api/leads/ingest", json=payload).status_code, 401)
        self.assertEqual(c.post("/api/leads/ingest", headers={"X-API-Key": "cl_invalid"}, json=payload).status_code, 401)
        self.assertEqual(c.post("/api/leads/ingest", headers={"X-API-Key": old_key}, json=payload).status_code, 200)

        rot = c.post("/api/auth/api-key/rotate")
        self.assertEqual(rot.status_code, 200)
        new_key = rot.json()["api_key"]
        self.assertNotEqual(old_key, new_key)
        self.assertEqual(c.post("/api/leads/ingest", headers={"X-API-Key": old_key}, json=payload).status_code, 401)
        self.assertEqual(c.post("/api/leads/ingest", headers={"X-API-Key": new_key}, json=payload).status_code, 200)
        c.close()

    def test_rate_limits_csv_limits_field_limits_and_daily_ai_cap(self):
        c = self._new_client()
        r = self._signup(c, "limits@example.com")
        api_key = r.json()["api_key"]
        lead_id = c.get("/api/leads").json()[0]["id"]

        # Field length limit
        too_long = {
            "full_name": "A" * 121,
            "email": "long@example.com",
            "company_name": "Acme",
            "company_size": 100,
            "industry": "SaaS",
            "job_title": "VP",
        }
        self.assertEqual(c.post("/api/leads/try-live", json=too_long).status_code, 422)

        # CSV > 1 MB rejected with 413
        oversize_csv = b"full_name,email,company_name,company_size,industry,job_title\n" + (b"x" * (1024 * 1024 + 10))
        self.assertEqual(
            c.post("/api/leads/upload-csv", files={"file": ("big.csv", oversize_csv, "text/csv")}).status_code,
            413,
        )

        # CSV > 500 rows rejected with 400
        header = "full_name,email,company_name,company_size,industry,job_title\n"
        row = "Priya,p@example.com,Acme,100,SaaS,VP\n"
        too_many_rows = (header + row * 501).encode("utf-8")
        self.assertEqual(
            c.post("/api/leads/upload-csv", files={"file": ("many.csv", too_many_rows, "text/csv")}).status_code,
            400,
        )

        # Daily AI draft cap falls back to template without calling Gemini
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "DAILY_AI_DRAFT_LIMIT": "2"}):
            mock_resp = MagicMock()
            mock_resp.raise_for_status = MagicMock()
            mock_resp.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": '{"subject_line": "Hi", "email_body": "Body"}'}]}}]
            }
            with patch("app.followup.httpx.post", return_value=mock_resp) as m_post:
                d1 = c.post(f"/api/leads/{lead_id}/generate-followup").json()
                d2 = c.post(f"/api/leads/{lead_id}/generate-followup").json()
                d3 = c.post(f"/api/leads/{lead_id}/generate-followup").json()
                self.assertEqual(d1["draft_source"], "ai")
                self.assertEqual(d2["draft_source"], "ai")
                self.assertEqual(d3["draft_source"], "template")
                self.assertIn("Daily AI draft limit", d3.get("draft_notice", ""))
                self.assertEqual(m_post.call_count, 2)

        # Rate limits on login, ingest, and AI draft
        self.security_mod.rate_limiter.reset()
        with patch.dict(os.environ, {"RATE_LIMIT_LOGIN": "2", "RATE_LIMIT_INGEST": "2", "RATE_LIMIT_AI_DRAFT": "2"}):
            for _ in range(2):
                self.assertEqual(c.post("/api/auth/login", json={"email": "limits@example.com", "password": "bad"}).status_code, 401)
            self.assertEqual(c.post("/api/auth/login", json={"email": "limits@example.com", "password": "bad"}).status_code, 429)

            ingest_payload = {
                "full_name": "Web Lead",
                "email": "w@example.com",
                "company_name": "Acme",
                "company_size": 50,
                "industry": "SaaS",
                "job_title": "VP",
            }
            for _ in range(2):
                self.assertEqual(c.post("/api/leads/ingest", headers={"X-API-Key": api_key}, json=ingest_payload).status_code, 200)
            self.assertEqual(c.post("/api/leads/ingest", headers={"X-API-Key": api_key}, json=ingest_payload).status_code, 429)

            for _ in range(2):
                self.assertEqual(c.post(f"/api/leads/{lead_id}/generate-followup").status_code, 200)
            self.assertEqual(c.post(f"/api/leads/{lead_id}/generate-followup").status_code, 429)
        c.close()

    def test_security_headers_present(self):
        c = self._new_client()
        r = c.get("/")
        self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(r.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertIn("frame-ancestors 'none'", r.headers.get("Content-Security-Policy", ""))
        self.assertIn("camera=()", r.headers.get("Permissions-Policy", ""))
        c.close()

    def test_health_endpoint_secret_key_idempotent_init_and_db_urls(self):
        self.assertEqual(self.db_mod.normalize_database_url(None), "sqlite:///closeline.db")
        self.assertEqual(self.db_mod.normalize_database_url("   "), "sqlite:///closeline.db")
        self.assertEqual(self.db_mod.normalize_database_url("sqlite:///local.db"), "sqlite:///local.db")
        self.assertEqual(
            self.db_mod.normalize_database_url("postgres://u:p@host:5432/db"),
            "postgresql+psycopg://u:p@host:5432/db",
        )
        self.assertEqual(
            self.db_mod.normalize_database_url("postgresql://u:p@host:5432/db"),
            "postgresql+psycopg://u:p@host:5432/db",
        )
        self.assertEqual(
            self.db_mod.normalize_database_url("postgresql+psycopg://u:p@host:5432/db"),
            "postgresql+psycopg://u:p@host:5432/db",
        )

        # init_db is safe to call repeatedly on startup
        self.db_mod.init_db(self.db_mod.engine)
        self.db_mod.init_db(self.db_mod.engine)

        # SECRET_KEY works for signing sessions
        with patch.dict(os.environ, {"SECRET_KEY": "render-secret-key", "SESSION_SECRET": ""}):
            tok = self.security_mod.sign_session(99)
            self.assertEqual(self.security_mod.verify_session(tok), 99)

        with self._new_client() as c:
            r = c.get("/health")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), {"status": "ok", "database": "sqlite"})


class TestJobQueue(_IsolatedAppTestCase):
    def setUp(self):
        super().setUp()
        self.client = self._new_client()
        r = self._signup(self.client, "jobs@example.com")
        self.assertEqual(r.status_code, 200)
        self.api_key = r.json()["api_key"]

    def tearDown(self):
        self.client.close()

    def _hot_payload(self, email: str) -> dict:
        return {
            "full_name": "Priya Nair",
            "email": email,
            "company_name": "Acme FinTech",
            "company_size": 500,
            "industry": "FinTech",
            "job_title": "VP Marketing",
            "website_visits": 12,
            "pricing_page_views": 3,
            "last_active_days": 2,
        }

    def test_hot_ingest_enqueues_job_and_status_endpoint_is_scoped(self):
        r = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json=self._hot_payload("hot1@example.com"),
        )
        self.assertEqual(r.status_code, 200)
        lead = r.json()
        self.assertIsNone(lead["generated_email_body"])
        job_id = lead.get("job_id")
        self.assertIsNotNone(job_id)

        # Seeded demo leads must not create jobs; only the ingested Hot lead has one
        listed = self.client.get("/api/jobs").json()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["id"], job_id)

        j = self.client.get(f"/api/jobs/{job_id}")
        self.assertEqual(j.status_code, 200)
        self.assertEqual(j.json()["status"], "pending")
        self.assertEqual(j.json()["type"], "draft_first")

        # Other user gets 404; unauthenticated gets 401
        other = self._new_client()
        self.assertEqual(self._signup(other, "other@example.com").status_code, 200)
        self.assertEqual(other.get(f"/api/jobs/{job_id}").status_code, 404)
        other.close()

        anon = self._new_client()
        self.assertEqual(anon.get(f"/api/jobs/{job_id}").status_code, 401)
        self.assertEqual(anon.get("/api/jobs").status_code, 401)
        anon.close()

        self.assertEqual(self.jobs_mod.process_until_idle(), 1)
        j_done = self.client.get(f"/api/jobs/{job_id}").json()
        self.assertEqual(j_done["status"], "succeeded")

        leads = self.client.get("/api/leads").json()
        target = next(item for item in leads if item["id"] == lead["id"])
        self.assertEqual(target["status"], "drafted")
        self.assertEqual(target["draft_source"], "template")

    def test_retry_with_backoff_then_success(self):
        mock_gen = MagicMock(
            side_effect=[
                RuntimeError("boom"),
                {
                    "subject_line": "S",
                    "email_body": "B",
                    "source": "ai",
                    "notice": None,
                },
            ]
        )
        with patch.object(self.main_mod, "generate", mock_gen):
            r = self.client.post(
                "/api/leads/ingest",
                headers={"X-API-Key": self.api_key},
                json=self._hot_payload("retry@example.com"),
            )
            self.assertEqual(r.status_code, 200)
            lead_id = r.json()["id"]
            job_id = r.json()["job_id"]

            now = datetime.now(timezone.utc)
            self.assertTrue(self.jobs_mod.run_once(now=now))
            j1 = self.client.get(f"/api/jobs/{job_id}").json()
            self.assertEqual(j1["status"], "pending")
            self.assertEqual(j1["attempts"], 1)
            self.assertIn("RuntimeError", j1["last_error"])
            run_at_1 = datetime.fromisoformat(j1["run_at"])
            self.assertGreater(run_at_1, now)

            # Not due yet
            self.assertFalse(self.jobs_mod.run_once(now=now))

            # Due after backoff
            self.assertTrue(self.jobs_mod.run_once(now=now + timedelta(hours=1)))
            j2 = self.client.get(f"/api/jobs/{job_id}").json()
            self.assertEqual(j2["status"], "succeeded")
            self.assertEqual(j2["attempts"], 2)
            self.assertIsNone(j2["last_error"])

            leads = self.client.get("/api/leads").json()
            target = next(item for item in leads if item["id"] == lead_id)
            self.assertEqual(target["draft_source"], "ai")
            self.assertEqual(target["generated_email_body"], "B")

    def test_retries_exhausted_marks_failed(self):
        with patch.dict(os.environ, {"JOB_MAX_ATTEMPTS": "2"}):
            with patch.object(self.main_mod, "generate", side_effect=RuntimeError("down")):
                r = self.client.post(
                    "/api/leads/ingest",
                    headers={"X-API-Key": self.api_key},
                    json=self._hot_payload("fail@example.com"),
                )
                self.assertEqual(r.status_code, 200)
                lead_id = r.json()["id"]
                job_id = r.json()["job_id"]

                now = datetime.now(timezone.utc)
                self.assertTrue(self.jobs_mod.run_once(now=now))
                self.assertTrue(self.jobs_mod.run_once(now=now + timedelta(hours=1)))
                self.assertFalse(self.jobs_mod.run_once(now=now + timedelta(hours=2)))

                j_fail = self.client.get(f"/api/jobs/{job_id}").json()
                self.assertEqual(j_fail["status"], "failed")
                self.assertEqual(j_fail["attempts"], 2)
                self.assertIn("RuntimeError", j_fail["last_error"])

                leads = self.client.get("/api/leads").json()
                target = next(item for item in leads if item["id"] == lead_id)
                self.assertIsNone(target["generated_email_body"])
                self.assertEqual(target["status"], "new")

    def test_pending_and_interrupted_jobs_resume_after_restart(self):
        r1 = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json=self._hot_payload("restart1@example.com"),
        )
        r2 = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json=self._hot_payload("restart2@example.com"),
        )
        job_a = r1.json()["job_id"]
        job_b = r2.json()["job_id"]
        lead_a = r1.json()["id"]
        lead_b = r2.json()["id"]

        # Simulate a crash mid-run after claiming job A
        claimed = self.jobs_mod.claim_next(datetime.now(timezone.utc))
        self.assertEqual(claimed, job_a)

        # Simulate app restart by disposing connections and starting a new worker
        self.main_mod.engine.dispose()
        worker = self.jobs_mod.Worker(poll_interval=0.05)
        worker.start()
        try:
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                ja = self.client.get(f"/api/jobs/{job_a}").json()
                jb = self.client.get(f"/api/jobs/{job_b}").json()
                if ja["status"] == "succeeded" and jb["status"] == "succeeded":
                    break
                time.sleep(0.05)
        finally:
            worker.stop()

        ja = self.client.get(f"/api/jobs/{job_a}").json()
        jb = self.client.get(f"/api/jobs/{job_b}").json()
        self.assertEqual(ja["status"], "succeeded")
        self.assertEqual(ja["attempts"], 2)
        self.assertIsNone(ja["last_error"])
        self.assertEqual(jb["status"], "succeeded")

        leads = self.client.get("/api/leads").json()
        by_id = {item["id"]: item for item in leads}
        self.assertEqual(by_id[lead_a]["status"], "drafted")
        self.assertEqual(by_id[lead_b]["status"], "drafted")

    def test_reminder_job_scheduled_and_cancelled(self):
        leads = self.client.get("/api/leads").json()
        lead_id = leads[0]["id"]
        gen = self.client.post(f"/api/leads/{lead_id}/generate-followup").json()
        sent = self.client.post(
            f"/api/leads/{lead_id}/send-followup",
            json={"subject": gen["generated_email_subject"], "body": gen["generated_email_body"]},
        ).json()

        jobs_for_lead = self.client.get(f"/api/jobs?lead_id={lead_id}").json()
        self.assertEqual(len(jobs_for_lead), 1)
        rem_job = jobs_for_lead[0]
        self.assertEqual(rem_job["type"], "process_reminder")
        self.assertEqual(rem_job["status"], "pending")
        self.assertEqual(
            datetime.fromisoformat(rem_job["run_at"]),
            datetime.fromisoformat(sent["followup_due_at"]),
        )
        self.assertFalse(self.jobs_mod.run_once(now=datetime.now(timezone.utc)))

        self.assertEqual(self.client.post(f"/api/leads/{lead_id}/make-due-now").status_code, 200)
        jobs_after_due = self.client.get(f"/api/jobs?lead_id={lead_id}").json()
        self.assertEqual(len(jobs_after_due), 2)
        by_status = {j["status"]: j for j in jobs_after_due}
        self.assertIn("cancelled", by_status)
        self.assertIn("pending", by_status)

        self.assertEqual(self.jobs_mod.process_until_idle(), 1)
        done_job = self.client.get(f"/api/jobs/{by_status['pending']['id']}").json()
        self.assertEqual(done_job["status"], "succeeded")

        updated_lead = next(item for item in self.client.get("/api/leads").json() if item["id"] == lead_id)
        due_events = [a for a in updated_lead["activities"] if a.get("event") == "Follow-up due"]
        self.assertEqual(len(due_events), 1)

        # Moving a lead to Qualified cancels its pending reminder job
        lead2_id = leads[1]["id"]
        self.client.post(f"/api/leads/{lead2_id}/send-followup", json={"subject": "S", "body": "B"})
        self.assertEqual(self.client.patch(f"/api/leads/{lead2_id}/stage", json={"stage": "Qualified"}).status_code, 200)
        lead2_jobs = self.client.get(f"/api/jobs?lead_id={lead2_id}").json()
        self.assertEqual(len(lead2_jobs), 1)
        self.assertEqual(lead2_jobs[0]["status"], "cancelled")

    def test_last_error_redacts_secrets_and_personal_data(self):
        secret_exc = RuntimeError("postgresql://user:supersecret@host/db priya@acme.com sk-secret-123")
        with patch.object(self.main_mod, "generate", side_effect=secret_exc):
            r = self.client.post(
                "/api/leads/ingest",
                headers={"X-API-Key": self.api_key},
                json=self._hot_payload("redact@example.com"),
            )
            self.assertEqual(r.status_code, 200)
            job_id = r.json()["job_id"]

            self.assertTrue(self.jobs_mod.run_once(now=datetime.now(timezone.utc)))
            job = self.client.get(f"/api/jobs/{job_id}").json()
            self.assertEqual(job["last_error"], "RuntimeError")
            self.assertNotIn("supersecret", job["last_error"])
            self.assertNotIn("priya@acme.com", job["last_error"])
            self.assertNotIn("sk-secret-123", job["last_error"])

    def test_stale_running_job_is_reaped(self):
        r = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json=self._hot_payload("stale@example.com"),
        )
        self.assertEqual(r.status_code, 200)
        lead_id = r.json()["id"]
        job_id = r.json()["job_id"]

        t0 = datetime.now(timezone.utc)
        self.assertEqual(self.jobs_mod.claim_next(now=t0), job_id)

        # Not stale after 60 seconds
        self.assertEqual(
            self.jobs_mod.reap_stale_running(now=t0 + timedelta(seconds=60), stale_after_seconds=300),
            0,
        )
        self.assertEqual(self.client.get(f"/api/jobs/{job_id}").json()["status"], "running")

        # Stale after 301 seconds -> re-queued and then completed
        t_stale = t0 + timedelta(seconds=301)
        self.assertEqual(
            self.jobs_mod.reap_stale_running(now=t_stale, stale_after_seconds=300),
            1,
        )
        requeued = self.client.get(f"/api/jobs/{job_id}").json()
        self.assertEqual(requeued["status"], "pending")

        self.assertEqual(self.jobs_mod.process_until_idle(now=t_stale), 1)
        done = self.client.get(f"/api/jobs/{job_id}").json()
        self.assertEqual(done["status"], "succeeded")

        leads = self.client.get("/api/leads").json()
        target = next(item for item in leads if item["id"] == lead_id)
        self.assertEqual(target["status"], "drafted")

    def test_ensure_reminder_jobs_does_not_duplicate_processed_reminders(self):
        leads = self.client.get("/api/leads").json()
        lead_id = leads[0]["id"]
        gen = self.client.post(f"/api/leads/{lead_id}/generate-followup").json()
        self.client.post(
            f"/api/leads/{lead_id}/send-followup",
            json={"subject": gen["generated_email_subject"], "body": gen["generated_email_body"]},
        )
        self.assertEqual(self.client.post(f"/api/leads/{lead_id}/make-due-now").status_code, 200)
        self.assertEqual(self.jobs_mod.process_until_idle(), 1)

        self.main_mod.ensure_reminder_jobs()
        self.main_mod.ensure_reminder_jobs()

        jobs_for_lead = self.client.get(f"/api/jobs?lead_id={lead_id}").json()
        pending_reminders = [
            j for j in jobs_for_lead if j["type"] == "process_reminder" and j["status"] == "pending"
        ]
        self.assertEqual(pending_reminders, [])

    def test_retry_limits_enforced_in_claim_and_enqueue(self):
        with patch.dict(os.environ, {"JOB_MAX_ATTEMPTS": "999"}):
            r = self.client.post(
                "/api/leads/ingest",
                headers={"X-API-Key": self.api_key},
                json=self._hot_payload("cap@example.com"),
            )
            self.assertEqual(r.status_code, 200)
            job_id = r.json()["job_id"]

        job = self.client.get(f"/api/jobs/{job_id}").json()
        self.assertLessEqual(job["max_attempts"], 20)

        with self.db_mod.Session() as s:
            db_job = s.get(self.db_mod.Job, job_id)
            db_job.attempts = db_job.max_attempts
            s.commit()

        self.assertIsNone(self.jobs_mod.claim_next(now=datetime.now(timezone.utc) + timedelta(days=1)))
        self.assertLessEqual(self.jobs_mod.backoff_seconds(10000), 300)

    def test_worker_logs_errors_and_tracks_unexpected_exit(self):
        calls = 0

        def flaky_run_once(now=None):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("db down")
            return False

        worker = self.jobs_mod.Worker(poll_interval=0.02)
        with patch.object(self.jobs_mod, "run_once", side_effect=flaky_run_once):
            with self.assertLogs("uvicorn.error", level="ERROR") as cm:
                worker.start()
                try:
                    deadline = time.monotonic() + 2.0
                    while calls < 2 and time.monotonic() < deadline:
                        time.sleep(0.02)
                finally:
                    worker.stop()

        logged = "\n".join(cm.output)
        self.assertIn("RuntimeError", logged)
        self.assertNotIn("db down", logged)
        self.assertFalse(worker.unexpected_exit)

        class _FatalError(BaseException):
            pass

        worker2 = self.jobs_mod.Worker(poll_interval=0.02)
        with patch.object(self.jobs_mod, "run_once", side_effect=_FatalError("fatal")):
            with self.assertLogs("uvicorn.error", level="ERROR") as cm2:
                worker2.start()
                try:
                    deadline = time.monotonic() + 2.0
                    while worker2.is_alive and time.monotonic() < deadline:
                        time.sleep(0.02)
                finally:
                    worker2.stop()

        self.assertTrue(worker2.unexpected_exit)
        self.assertEqual(worker2.last_error_type, "_FatalError")
        self.assertIn("_FatalError", "\n".join(cm2.output))


class TestOutcomesAndCalibration(_IsolatedAppTestCase):
    def setUp(self):
        super().setUp()
        self.client = self._new_client()
        r = self._signup(self.client, "outcomes@example.com")
        self.assertEqual(r.status_code, 200)
        self.api_key = r.json()["api_key"]

    def tearDown(self):
        self.client.close()

    def _lead_payload(self, email, **overrides):
        base = {
            "full_name": "Priya Nair",
            "email": email,
            "company_name": "Acme FinTech",
            "company_size": 500,
            "industry": "FinTech",
            "job_title": "VP Marketing",
            "lead_source": "inbound",
            "website_visits": 12,
            "pricing_page_views": 3,
            "last_active_days": 2,
        }
        base.update(overrides)
        return base

    def test_closed_requires_outcome_and_reason_and_reopen_clears(self):
        lead_id = self.client.get("/api/leads").json()[0]["id"]
        # Seeded leads are marked synthetic
        self.assertTrue(self.client.get("/api/leads").json()[0]["is_synthetic"])

        # Missing outcome -> 400
        self.assertEqual(
            self.client.patch(f"/api/leads/{lead_id}/stage", json={"stage": "Closed"}).status_code,
            400,
        )
        # Missing / blank reason -> 400
        self.assertEqual(
            self.client.patch(
                f"/api/leads/{lead_id}/stage",
                json={"stage": "Closed", "outcome": "won", "outcome_reason": "   "},
            ).status_code,
            400,
        )

        # Valid close stops reminders and records outcome + closed_at
        self.client.post(f"/api/leads/{lead_id}/send-followup", json={"subject": "S", "body": "B"})
        closed = self.client.patch(
            f"/api/leads/{lead_id}/stage",
            json={"stage": "Closed", "outcome": "won", "outcome_reason": "Signed annual plan"},
        )
        self.assertEqual(closed.status_code, 200)
        d = closed.json()
        self.assertEqual(d["stage"], "Closed")
        self.assertEqual(d["outcome"], "won")
        self.assertEqual(d["outcome_reason"], "Signed annual plan")
        self.assertIsNotNone(d["closed_at"])
        self.assertIsNone(d["followup_due_at"])

        # Updating outcome while staying Closed keeps closed_at and records activity
        updated = self.client.patch(
            f"/api/leads/{lead_id}/stage",
            json={"stage": "Closed", "outcome": "lost", "outcome_reason": "Budget frozen"},
        ).json()
        self.assertEqual(updated["outcome"], "lost")
        self.assertEqual(updated["outcome_reason"], "Budget frozen")
        self.assertEqual(updated["closed_at"], d["closed_at"])
        self.assertTrue(any(a.get("event") == "Outcome updated" for a in updated["activities"]))

        # Reopening clears outcome fields
        reopened = self.client.patch(f"/api/leads/{lead_id}/stage", json={"stage": "Contacted"}).json()
        self.assertIsNone(reopened["outcome"])
        self.assertIsNone(reopened["outcome_reason"])
        self.assertIsNone(reopened["closed_at"])

    def test_outcomes_analytics_updates_and_calibration_insufficient_data(self):
        # Initially no closed leads
        o0 = self.client.get("/api/analytics/outcomes").json()
        self.assertEqual(o0["closed_count"], 0)
        self.assertIsNone(o0["win_rate"])
        self.assertFalse(o0["calibration"]["has_enough_data"])
        self.assertEqual(o0["calibration"]["suggestions"], [])
        self.assertIn("not enough data", o0["calibration"]["warning"].lower())

        # Ingest two real (non-synthetic) leads and close one won, one lost
        l1 = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json=self._lead_payload("won1@example.com", lead_source="demo"),
        ).json()
        l2 = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json=self._lead_payload(
                "lost1@example.com",
                company_size=20,
                industry="Education",
                job_title="Analyst",
                lead_source="web",
                website_visits=1,
                pricing_page_views=0,
                last_active_days=40,
            ),
        ).json()
        self.assertFalse(l1["is_synthetic"])
        self.assertFalse(l2["is_synthetic"])

        self.assertEqual(
            self.client.patch(
                f"/api/leads/{l1['id']}/stage",
                json={"stage": "Closed", "outcome": "won", "outcome_reason": "Fast ROI"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/leads/{l2['id']}/stage",
                json={"stage": "Closed", "outcome": "lost", "outcome_reason": "No budget"},
            ).status_code,
            200,
        )

        o1 = self.client.get("/api/analytics/outcomes").json()
        self.assertEqual(o1["closed_count"], 2)
        self.assertEqual(o1["won_count"], 1)
        self.assertEqual(o1["lost_count"], 1)
        self.assertEqual(o1["win_rate"], 0.5)
        self.assertEqual(o1["non_synthetic_closed_count"], 2)
        self.assertEqual(o1["synthetic_closed_count"], 0)
        self.assertEqual(o1["by_tier"]["Hot"]["won"], 1)
        self.assertEqual(o1["by_tier"]["Hot"]["win_rate"], 1.0)
        self.assertEqual(o1["by_tier"]["Cold"]["lost"], 1)
        self.assertEqual(o1["by_tier"]["Cold"]["win_rate"], 0.0)
        self.assertEqual(o1["by_source"]["demo"]["won"], 1)
        self.assertEqual(o1["by_source"]["web"]["lost"], 1)

        reasons = {r["key"]: r for r in o1["by_reason"]}
        self.assertEqual(reasons["pricing_page_views"]["won"], 1)
        self.assertEqual(reasons["pricing_page_views"]["closed"], 1)
        self.assertEqual(reasons["decision_maker"]["won"], 1)

        cal = o1["calibration"]
        self.assertEqual(cal["min_sample_size"], 50)
        self.assertEqual(cal["sample_size"], 2)
        self.assertFalse(cal["has_enough_data"])
        self.assertFalse(cal["auto_applied"])
        self.assertEqual(cal["suggestions"], [])
        self.assertIn("not enough data", cal["warning"].lower())
        self.assertIn("unreliable", cal["warning"].lower())

    def test_calibration_excludes_synthetic_and_suggests_at_50_non_synthetic_without_mutating_weights(self):
        from app.scoring import score_lead

        hot_data = {
            "company_size": 500,
            "industry": "FinTech",
            "job_title": "VP Marketing",
            "pricing_page_views": 3,
            "website_visits": 12,
            "last_active_days": 2,
        }
        score_before, tier_before, _ = score_lead(hot_data)

        # Close all 25 seeded synthetic leads
        seed_leads = self.client.get("/api/leads").json()
        for l in seed_leads:
            r = self.client.patch(
                f"/api/leads/{l['id']}/stage",
                json={"stage": "Closed", "outcome": "won", "outcome_reason": "Demo"},
            )
            self.assertEqual(r.status_code, 200)

        # Also add a sample lead (synthetic) and close it
        sample_lead = self.client.post("/api/leads/sample").json()
        self.assertTrue(sample_lead["is_synthetic"])
        self.client.patch(
            f"/api/leads/{sample_lead['id']}/stage",
            json={"stage": "Closed", "outcome": "won", "outcome_reason": "Sample"},
        )

        # Add 49 non-synthetic closed leads -> still under 50
        with self.db_mod.Session() as s:
            owner = s.query(self.db_mod.User).filter_by(email="outcomes@example.com").first()
            for i in range(49):
                won = i < 25
                s.add(
                    self.db_mod.Lead(
                        owner_id=owner.id,
                        full_name=f"Real {i}",
                        email=f"real{i}@example.com",
                        company_name="Acme",
                        company_size=500 if won else 20,
                        industry="FinTech" if won else "Education",
                        job_title="VP Sales" if won else "Analyst",
                        lead_source="inbound",
                        website_visits=10 if won else 1,
                        pricing_page_views=3 if won else 0,
                        last_active_days=2 if won else 40,
                        score=90 if won else 5,
                        tier="Hot" if won else "Cold",
                        status="sent",
                        stage="Closed",
                        outcome="won" if won else "lost",
                        outcome_reason="Real outcome",
                        is_synthetic=False,
                    )
                )
            s.commit()

        o49 = self.client.get("/api/analytics/outcomes").json()
        self.assertEqual(o49["calibration"]["excluded_synthetic_count"], 26)
        self.assertEqual(o49["calibration"]["sample_size"], 49)
        self.assertFalse(o49["calibration"]["has_enough_data"])
        self.assertEqual(o49["calibration"]["suggestions"], [])

        # Add 50th non-synthetic closed lead -> suggestions appear, never auto-applied
        with self.db_mod.Session() as s:
            owner = s.query(self.db_mod.User).filter_by(email="outcomes@example.com").first()
            s.add(
                self.db_mod.Lead(
                    owner_id=owner.id,
                    full_name="Real 49",
                    email="real49@example.com",
                    company_name="Acme",
                    company_size=20,
                    industry="Education",
                    job_title="Analyst",
                    lead_source="inbound",
                    website_visits=1,
                    pricing_page_views=0,
                    last_active_days=40,
                    score=5,
                    tier="Cold",
                    status="sent",
                    stage="Closed",
                    outcome="lost",
                    outcome_reason="Real outcome",
                    is_synthetic=False,
                )
            )
            s.commit()

        o50 = self.client.get("/api/analytics/outcomes").json()
        cal = o50["calibration"]
        self.assertEqual(cal["sample_size"], 50)
        self.assertTrue(cal["has_enough_data"])
        self.assertFalse(cal["auto_applied"])
        self.assertGreater(len(cal["suggestions"]), 0)
        self.assertIn("unreliable", cal["warning"].lower())

        # Scoring weights were NOT mutated
        score_after, tier_after, _ = score_lead(hot_data)
        self.assertEqual(score_after, score_before)
        self.assertEqual(tier_after, tier_before)

    def test_outcomes_scoped_to_owner_and_requires_auth(self):
        anon = self._new_client()
        self.assertEqual(anon.get("/api/analytics/outcomes").status_code, 401)
        anon.close()

        other = self._new_client()
        self.assertEqual(self._signup(other, "other_out@example.com").status_code, 200)

        lead_a = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json=self._lead_payload("owner_a@example.com"),
        ).json()
        self.client.patch(
            f"/api/leads/{lead_a['id']}/stage",
            json={"stage": "Closed", "outcome": "won", "outcome_reason": "Signed"},
        )

        # Other user sees 0 closed outcomes and cannot close owner A's lead
        other_out = other.get("/api/analytics/outcomes").json()
        self.assertEqual(other_out["closed_count"], 0)
        self.assertEqual(
            other.patch(
                f"/api/leads/{lead_a['id']}/stage",
                json={"stage": "Closed", "outcome": "lost", "outcome_reason": "Nope"},
            ).status_code,
            404,
        )
        other.close()

    def test_legacy_db_migration_preserves_data_and_adds_outcome_columns(self):
        from sqlalchemy import create_engine, inspect, text

        tmp_dir = tempfile.mkdtemp()
        legacy_path = os.path.join(tmp_dir, "legacy.db")
        eng = create_engine("sqlite:///" + legacy_path.replace("\\", "/"))
        try:
            with eng.begin() as conn:
                conn.execute(
                    text(
                        """
                        CREATE TABLE leads (
                            id INTEGER PRIMARY KEY,
                            full_name VARCHAR,
                            email VARCHAR,
                            company_name VARCHAR,
                            industry VARCHAR,
                            job_title VARCHAR,
                            lead_source VARCHAR,
                            company_size INTEGER,
                            website_visits INTEGER,
                            pricing_page_views INTEGER,
                            last_active_days INTEGER,
                            score INTEGER,
                            tier VARCHAR,
                            score_reasons JSON,
                            generated_email_subject TEXT,
                            generated_email_body TEXT,
                            status VARCHAR,
                            created_at DATETIME
                        )
                        """
                    )
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO leads (id, full_name, email, company_name, industry, job_title,
                            lead_source, company_size, website_visits, pricing_page_views,
                            last_active_days, score, tier, status, created_at)
                        VALUES (1, 'Legacy Lead', 'legacy@example.com', 'Old Co', 'SaaS', 'VP Sales',
                            'web', 300, 5, 2, 3, 75, 'Hot', 'new', '2026-01-01 00:00:00')
                        """
                    )
                )

            self.db_mod.init_db(eng)
            cols = {c["name"] for c in inspect(eng).get_columns("leads")}
            for expected in ("outcome", "outcome_reason", "closed_at", "is_synthetic"):
                self.assertIn(expected, cols)

            with eng.connect() as conn:
                row = conn.execute(text("SELECT full_name, stage, outcome, is_synthetic FROM leads WHERE id = 1")).fetchone()
            self.assertEqual(row[0], "Legacy Lead")
            self.assertEqual(row[1], "New")
            self.assertIsNone(row[2])
            self.assertEqual(row[3], 0)
        finally:
            eng.dispose()
            try:
                os.remove(legacy_path)
                os.rmdir(tmp_dir)
            except OSError:
                pass


class TestEmailSendingAndSafety(_IsolatedAppTestCase):
    def setUp(self):
        super().setUp()
        self.client = self._new_client()
        r = self._signup(self.client, "sender@example.com")
        self.assertEqual(r.status_code, 200)
        self.api_key = r.json()["api_key"]
        self.owner_id = r.json()["user"]["id"]

    def tearDown(self):
        self.client.close()

    def _create_lead(self, email="recipient@example.com", consent_status="opted_in"):
        r = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json={
                "full_name": "Priya Nair",
                "email": email,
                "company_name": "Acme FinTech",
                "company_size": 500,
                "industry": "FinTech",
                "job_title": "VP Marketing",
                "website_visits": 10,
                "pricing_page_views": 3,
                "last_active_days": 1,
                "consent_status": consent_status,
            },
        )
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_consent_opted_out_blocks_sending_with_clear_reason(self):
        lead = self._create_lead("optout@example.com", consent_status="unknown")
        # Schedule a reminder first, then opt out -> reminders stopped and send blocked
        self.assertEqual(
            self.client.post(f"/api/leads/{lead['id']}/send-followup", json={"subject": "Hi", "body": "Body"}).status_code,
            200,
        )
        opted_out = self.client.patch(
            f"/api/leads/{lead['id']}/consent",
            json={"consent_status": "opted_out"},
        )
        self.assertEqual(opted_out.status_code, 200)
        self.assertEqual(opted_out.json()["consent_status"], "opted_out")
        self.assertIsNone(opted_out.json()["followup_due_at"])

        blocked1 = self.client.post(
            f"/api/leads/{lead['id']}/send-followup",
            json={"subject": "Hi", "body": "Body"},
        )
        self.assertEqual(blocked1.status_code, 400)
        self.assertIn("opted out", blocked1.json()["detail"].lower())

        blocked2 = self.client.post(
            f"/api/leads/{lead['id']}/send-second-followup",
            json={"subject": "Hi 2", "body": "Body 2"},
        )
        self.assertEqual(blocked2.status_code, 400)
        self.assertIn("opted out", blocked2.json()["detail"].lower())

        # Other user cannot update consent on owner's lead
        other = self._new_client()
        self.assertEqual(self._signup(other, "other_consent@example.com").status_code, 200)
        self.assertEqual(
            other.patch(f"/api/leads/{lead['id']}/consent", json={"consent_status": "opted_in"}).status_code,
            404,
        )
        other.close()

    def test_unsubscribe_link_suppression_and_expired_tampered_tokens(self):
        lead = self._create_lead("unsub@example.com", consent_status="opted_in")
        token = self.security_mod.sign_unsubscribe_token(self.owner_id, lead["email"], lead["id"])

        # Tampered token rejected with 400
        self.assertEqual(self.client.get(f"/unsubscribe?token={token}tampered").status_code, 400)
        self.assertEqual(self.client.post("/unsubscribe", data={"token": f"{token}tampered"}).status_code, 400)

        # Expired token rejected with 410
        with patch.dict(os.environ, {"UNSUBSCRIBE_TOKEN_MAX_AGE_SECONDS": "1"}):
            from itsdangerous import SignatureExpired

            with patch.object(
                self.security_mod,
                "_unsubscribe_serializer",
                return_value=MagicMock(loads=MagicMock(side_effect=SignatureExpired("expired"))),
            ):
                self.assertEqual(self.client.get(f"/unsubscribe?token={token}").status_code, 410)
                self.assertEqual(self.client.post("/unsubscribe", data={"token": token}).status_code, 410)

        # Valid GET shows confirmation page, POST suppresses and marks opted_out
        g = self.client.get(f"/unsubscribe?token={token}")
        self.assertEqual(g.status_code, 200)
        self.assertIn("unsub@example.com", g.text)
        self.assertIn("Confirm unsubscribe", g.text)

        p = self.client.post("/unsubscribe", data={"token": token})
        self.assertEqual(p.status_code, 200)
        self.assertIn("unsubscribed", p.text.lower())

        supps = self.client.get("/api/suppressions").json()
        self.assertEqual(len(supps), 1)
        self.assertEqual(supps[0]["email"], "unsub@example.com")
        self.assertEqual(supps[0]["reason"], "unsubscribe")

        # Even if consent is switched back to opted_in, suppression list still blocks sending
        self.client.patch(f"/api/leads/{lead['id']}/consent", json={"consent_status": "opted_in"})
        blocked = self.client.post(
            f"/api/leads/{lead['id']}/send-followup",
            json={"subject": "Hi", "body": "Body"},
        )
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("suppression list", blocked.json()["detail"].lower())

        # Suppression list is scoped per user
        other = self._new_client()
        self.assertEqual(self._signup(other, "other_supp@example.com").status_code, 200)
        self.assertEqual(other.get("/api/suppressions").json(), [])
        other.close()

    def test_daily_send_cap_enforced_per_user(self):
        lead = self._create_lead("cap1@example.com", consent_status="opted_in")
        with patch.dict(os.environ, {"DAILY_EMAIL_SEND_LIMIT": "2", "EMAIL_MODE": "simulated"}):
            self.assertEqual(
                self.client.post(f"/api/leads/{lead['id']}/send-followup", json={"subject": "S1", "body": "B1"}).status_code,
                200,
            )
            self.assertEqual(
                self.client.post(f"/api/leads/{lead['id']}/send-followup", json={"subject": "S2", "body": "B2"}).status_code,
                200,
            )
            r3 = self.client.post(f"/api/leads/{lead['id']}/send-followup", json={"subject": "S3", "body": "B3"})
            self.assertEqual(r3.status_code, 429)
            self.assertIn("daily email send limit", r3.json()["detail"].lower())

            me_data = self.client.get("/api/auth/me").json()
            self.assertEqual(me_data["email"]["daily_sends_used"], 2)
            self.assertEqual(me_data["email"]["daily_send_limit"], 2)

            # A different user still has their own quota
            other = self._new_client()
            self.assertEqual(self._signup(other, "other_cap@example.com").status_code, 200)
            other_lead = other.get("/api/leads").json()[0]
            self.assertEqual(
                other.post(f"/api/leads/{other_lead['id']}/send-followup", json={"subject": "S", "body": "B"}).status_code,
                200,
            )
            other.close()

    def test_test_mode_allowlist_and_live_mode_required_config(self):
        allowed_lead = self._create_lead("allowed@example.com", consent_status="opted_in")
        blocked_lead = self._create_lead("blocked@example.com", consent_status="opted_in")

        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.content = b'{"messageId": "<msg-123@brevo>"}'
        mock_resp.json.return_value = {"messageId": "<msg-123@brevo>"}

        test_env = {
            "EMAIL_MODE": "test",
            "BREVO_API_KEY": "fake-brevo-key",
            "EMAIL_SENDER_EMAIL": "hello@verified.example",
            "EMAIL_SENDER_NAME": "CloseLine Team",
            "EMAIL_PHYSICAL_ADDRESS": "123 Main St, Ahmedabad",
            "EMAIL_TEST_ALLOWLIST": "allowed@example.com",
            "PUBLIC_BASE_URL": "https://closeline.example",
        }
        with patch.dict(os.environ, test_env):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp) as m_post:
                # Address not on allowlist is blocked without calling Brevo
                r_block = self.client.post(
                    f"/api/leads/{blocked_lead['id']}/send-followup",
                    json={"subject": "Hi", "body": "Hello there"},
                )
                self.assertEqual(r_block.status_code, 400)
                self.assertIn("allowlist", r_block.json()["detail"].lower())
                self.assertEqual(m_post.call_count, 0)

                # Allowlisted address calls Brevo with footer + unsubscribe link + headers
                r_ok = self.client.post(
                    f"/api/leads/{allowed_lead['id']}/send-followup",
                    json={"subject": "Hi Priya", "body": "Hello there"},
                )
                self.assertEqual(r_ok.status_code, 200)
                self.assertEqual(r_ok.json()["send_mode"], "test")
                self.assertEqual(m_post.call_count, 1)
                sent_json = m_post.call_args.kwargs["json"]
                self.assertEqual(sent_json["to"][0]["email"], "allowed@example.com")
                self.assertIn("CloseLine Team", sent_json["textContent"])
                self.assertIn("123 Main St, Ahmedabad", sent_json["textContent"])
                self.assertIn("https://closeline.example/unsubscribe?token=", sent_json["textContent"])
                self.assertIn("List-Unsubscribe", sent_json["headers"])

                me_test = self.client.get("/api/auth/me").json()
                self.assertEqual(me_test["email"]["mode"], "test")
                self.assertEqual(me_test["email"]["mode_label"], "Test")
                self.assertTrue(me_test["email"]["ready"])

        # Live mode refuses to send unless sender, address, and webhook secret are all set
        incomplete_live = {
            "EMAIL_MODE": "live",
            "BREVO_API_KEY": "fake-brevo-key",
            "EMAIL_SENDER_EMAIL": "hello@verified.example",
            "EMAIL_SENDER_NAME": "",
            "EMAIL_PHYSICAL_ADDRESS": "",
            "EMAIL_WEBHOOK_SECRET": "",
        }
        with patch.dict(os.environ, incomplete_live):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp) as m_post:
                me_live = self.client.get("/api/auth/me").json()
                self.assertEqual(me_live["email"]["mode"], "live")
                self.assertFalse(me_live["email"]["ready"])
                self.assertIn("EMAIL_SENDER_NAME", me_live["email"]["missing"])
                self.assertIn("EMAIL_PHYSICAL_ADDRESS", me_live["email"]["missing"])
                self.assertIn("EMAIL_WEBHOOK_SECRET", me_live["email"]["missing"])

                r_live_block = self.client.post(
                    f"/api/leads/{allowed_lead['id']}/send-followup",
                    json={"subject": "Hi", "body": "Body"},
                )
                self.assertEqual(r_live_block.status_code, 503)
                self.assertEqual(m_post.call_count, 0)

        # Live mode succeeds once all required variables are set
        complete_live = {
            **incomplete_live,
            "EMAIL_SENDER_NAME": "CloseLine Team",
            "EMAIL_PHYSICAL_ADDRESS": "123 Main St, Ahmedabad",
            "EMAIL_WEBHOOK_SECRET": "whsec-test-only",
        }
        with patch.dict(os.environ, complete_live):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp) as m_post:
                r_live_ok = self.client.post(
                    f"/api/leads/{allowed_lead['id']}/send-followup",
                    json={"subject": "Hi", "body": "Body"},
                )
                self.assertEqual(r_live_ok.status_code, 200)
                self.assertEqual(r_live_ok.json()["send_mode"], "live")
                self.assertEqual(m_post.call_count, 1)

    def test_delivery_and_bounce_webhooks_signature_and_suppression(self):
        import hashlib
        import hmac
        import json

        lead = self._create_lead("bounce@example.com", consent_status="opted_in")
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.content = b'{"messageId": "<wh-msg-1>"}'
        mock_resp.json.return_value = {"messageId": "<wh-msg-1>"}

        env = {
            "EMAIL_MODE": "live",
            "BREVO_API_KEY": "fake-brevo-key",
            "EMAIL_SENDER_EMAIL": "hello@verified.example",
            "EMAIL_SENDER_NAME": "CloseLine Team",
            "EMAIL_PHYSICAL_ADDRESS": "123 Main St, Ahmedabad",
            "EMAIL_WEBHOOK_SECRET": "whsec-super-test",
        }
        with patch.dict(os.environ, env):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp):
                self.assertEqual(
                    self.client.post(
                        f"/api/leads/{lead['id']}/send-followup",
                        json={"subject": "Hi", "body": "Body"},
                    ).status_code,
                    200,
                )

        # Missing webhook secret -> 503
        with patch.dict(os.environ, {"EMAIL_WEBHOOK_SECRET": ""}):
            self.assertEqual(self.client.post("/api/webhooks/email/brevo", json={}).status_code, 503)

        secret = "whsec-super-test"
        delivered_body = json.dumps({
            "event": "delivered",
            "email": "bounce@example.com",
            "message-id": "<wh-msg-1>",
        }).encode("utf-8")

        with patch.dict(os.environ, {"EMAIL_WEBHOOK_SECRET": secret}):
            # Missing or bad signature -> 401
            self.assertEqual(
                self.client.post(
                    "/api/webhooks/email/brevo",
                    content=delivered_body,
                    headers={"Content-Type": "application/json"},
                ).status_code,
                401,
            )
            self.assertEqual(
                self.client.post(
                    "/api/webhooks/email/brevo",
                    content=delivered_body,
                    headers={"Content-Type": "application/json", "X-CloseLine-Signature": "deadbeef"},
                ).status_code,
                401,
            )

            # Valid signature records delivered event
            del_sig = hmac.new(secret.encode("utf-8"), delivered_body, hashlib.sha256).hexdigest()
            r_del = self.client.post(
                "/api/webhooks/email/brevo",
                content=delivered_body,
                headers={"Content-Type": "application/json", "X-CloseLine-Signature": del_sig},
            )
            self.assertEqual(r_del.status_code, 200)
            self.assertEqual(r_del.json()["processed"], 1)

            # Hard bounce adds to suppression list, stops reminders, and blocks further sends
            bounce_body = json.dumps({
                "event": "hard_bounce",
                "email": "bounce@example.com",
                "message-id": "<wh-msg-1>",
            }).encode("utf-8")
            bounce_sig = "sha256=" + hmac.new(secret.encode("utf-8"), bounce_body, hashlib.sha256).hexdigest()
            r_b = self.client.post(
                "/api/webhooks/email/brevo",
                content=bounce_body,
                headers={"Content-Type": "application/json", "X-CloseLine-Signature": bounce_sig},
            )
            self.assertEqual(r_b.status_code, 200)
            self.assertEqual(r_b.json()["processed"], 1)

        updated_lead = next(item for item in self.client.get("/api/leads").json() if item["id"] == lead["id"])
        events = [a["event"] for a in updated_lead["activities"]]
        self.assertIn("Email delivered", events)
        self.assertIn("Email bounced", events)
        self.assertTrue(updated_lead["suppressed"])
        self.assertEqual(updated_lead["suppression_reason"], "hard_bounce")
        self.assertIsNone(updated_lead["followup_due_at"])

        # Further sending is blocked by suppression
        blocked = self.client.post(
            f"/api/leads/{lead['id']}/send-second-followup",
            json={"subject": "Follow up", "body": "Body"},
        )
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("hard_bounce", blocked.json()["detail"])

    def test_legacy_db_migration_adds_email_columns_and_tables(self):
        from sqlalchemy import create_engine, inspect, text

        tmp_dir = tempfile.mkdtemp()
        legacy_path = os.path.join(tmp_dir, "legacy_email.db")
        eng = create_engine("sqlite:///" + legacy_path.replace("\\", "/"))
        try:
            with eng.begin() as conn:
                conn.execute(
                    text(
                        """
                        CREATE TABLE users (
                            id INTEGER PRIMARY KEY,
                            email VARCHAR(254) UNIQUE NOT NULL,
                            password_hash VARCHAR(255) NOT NULL,
                            created_at DATETIME NOT NULL
                        )
                        """
                    )
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO users (id, email, password_hash, created_at)
                        VALUES (1, 'old@example.com', 'hash', '2026-01-01 00:00:00')
                        """
                    )
                )
                conn.execute(
                    text(
                        """
                        CREATE TABLE leads (
                            id INTEGER PRIMARY KEY,
                            full_name VARCHAR,
                            email VARCHAR,
                            status VARCHAR,
                            created_at DATETIME
                        )
                        """
                    )
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO leads (id, full_name, email, status, created_at)
                        VALUES (1, 'Old Lead', 'oldlead@example.com', 'new', '2026-01-01 00:00:00')
                        """
                    )
                )

            self.db_mod.init_db(eng)
            insp = inspect(eng)
            self.assertTrue(insp.has_table("suppressions"))
            self.assertTrue(insp.has_table("email_sends"))
            lead_cols = {c["name"] for c in insp.get_columns("leads")}
            user_cols = {c["name"] for c in insp.get_columns("users")}
            self.assertIn("consent_status", lead_cols)
            self.assertIn("last_message_id", lead_cols)
            self.assertIn("emails_sent_date", user_cols)
            self.assertIn("emails_sent_today", user_cols)

            with eng.connect() as conn:
                lrow = conn.execute(text("SELECT full_name, consent_status FROM leads WHERE id = 1")).fetchone()
                urow = conn.execute(text("SELECT email, emails_sent_today FROM users WHERE id = 1")).fetchone()
            self.assertEqual(lrow[0], "Old Lead")
            self.assertEqual(lrow[1], "unknown")
            self.assertEqual(urow[0], "old@example.com")
            self.assertEqual(urow[1], 0)
        finally:
            eng.dispose()
            try:
                os.remove(legacy_path)
                os.rmdir(tmp_dir)
            except OSError:
                pass

    def test_live_mode_requires_opted_in_consent_while_test_mode_allows_unknown(self):
        lead_unknown = self._create_lead("unknown@example.com", consent_status="unknown")
        lead_opted_out = self._create_lead("out@example.com", consent_status="opted_out")
        lead_opted_in = self._create_lead("in@example.com", consent_status="opted_in")

        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.content = b'{"messageId": "<consent-msg-1>"}'
        mock_resp.json.return_value = {"messageId": "<consent-msg-1>"}

        live_env = {
            "EMAIL_MODE": "live",
            "BREVO_API_KEY": "fake-brevo-key",
            "EMAIL_SENDER_EMAIL": "hello@verified.example",
            "EMAIL_SENDER_NAME": "CloseLine Team",
            "EMAIL_PHYSICAL_ADDRESS": "123 Main St, Ahmedabad",
            "EMAIL_WEBHOOK_SECRET": "whsec-test",
        }
        with patch.dict(os.environ, live_env):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp) as m_post:
                r_unk = self.client.post(
                    f"/api/leads/{lead_unknown['id']}/send-followup",
                    json={"subject": "Hi", "body": "Body"},
                )
                self.assertEqual(r_unk.status_code, 400)
                self.assertIn("opted_in", r_unk.json()["detail"].lower())

                r_out = self.client.post(
                    f"/api/leads/{lead_opted_out['id']}/send-followup",
                    json={"subject": "Hi", "body": "Body"},
                )
                self.assertEqual(r_out.status_code, 400)
                self.assertIn("opted out", r_out.json()["detail"].lower())
                self.assertEqual(m_post.call_count, 0)

                r_in = self.client.post(
                    f"/api/leads/{lead_opted_in['id']}/send-followup",
                    json={"subject": "Hi", "body": "Body"},
                )
                self.assertEqual(r_in.status_code, 200)
                self.assertEqual(m_post.call_count, 1)

        # Test mode keeps allowing unknown consent for allowlisted recipients, while blocking opted_out
        test_env = {
            "EMAIL_MODE": "test",
            "BREVO_API_KEY": "fake-brevo-key",
            "EMAIL_SENDER_EMAIL": "hello@verified.example",
            "EMAIL_TEST_ALLOWLIST": "unknown@example.com,out@example.com",
        }
        with patch.dict(os.environ, test_env):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp) as m_post:
                r_t_unk = self.client.post(
                    f"/api/leads/{lead_unknown['id']}/send-followup",
                    json={"subject": "Test Hi", "body": "Body"},
                )
                self.assertEqual(r_t_unk.status_code, 200)
                self.assertEqual(m_post.call_count, 1)

                r_t_out = self.client.post(
                    f"/api/leads/{lead_opted_out['id']}/send-followup",
                    json={"subject": "Test Hi", "body": "Body"},
                )
                self.assertEqual(r_t_out.status_code, 400)
                self.assertEqual(m_post.call_count, 1)

    def test_reply_to_header_uses_logged_in_user_email_and_verified_sender_from(self):
        lead = self._create_lead("replyto@example.com", consent_status="opted_in")
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.content = b'{"messageId": "<reply-msg-1>"}'
        mock_resp.json.return_value = {"messageId": "<reply-msg-1>"}

        live_env = {
            "EMAIL_MODE": "live",
            "BREVO_API_KEY": "fake-brevo-key",
            "EMAIL_SENDER_EMAIL": "hello@verified.example",
            "EMAIL_SENDER_NAME": "CloseLine Team",
            "EMAIL_PHYSICAL_ADDRESS": "123 Main St, Ahmedabad",
            "EMAIL_WEBHOOK_SECRET": "whsec-test",
        }
        with patch.dict(os.environ, live_env):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp) as m_post:
                r = self.client.post(
                    f"/api/leads/{lead['id']}/send-followup",
                    json={"subject": "Hello Priya", "body": "Checking in"},
                )
                self.assertEqual(r.status_code, 200)
                payload = m_post.call_args.kwargs["json"]
                self.assertEqual(payload["sender"]["email"], "hello@verified.example")
                self.assertEqual(payload["replyTo"], {"email": "sender@example.com"})
                self.assertNotIn("Reply-To", payload["headers"])

        with open("static/index.html", encoding="utf-8") as fh:
            ui_html = fh.read()
        self.assertIn("Replies go to", ui_html)

    def test_email_history_endpoint_and_legacy_email_sends_migration(self):
        import hashlib
        import hmac
        import json
        from sqlalchemy import create_engine, inspect, text

        lead = self._create_lead("history@example.com", consent_status="opted_in")
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.content = b'{"messageId": "<hist-msg-1>"}'
        mock_resp.json.return_value = {"messageId": "<hist-msg-1>"}

        env = {
            "EMAIL_MODE": "live",
            "BREVO_API_KEY": "fake-brevo-key",
            "EMAIL_SENDER_EMAIL": "hello@verified.example",
            "EMAIL_SENDER_NAME": "CloseLine Team",
            "EMAIL_PHYSICAL_ADDRESS": "123 Main St, Ahmedabad",
            "EMAIL_WEBHOOK_SECRET": "whsec-hist",
        }
        with patch.dict(os.environ, env):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp):
                self.assertEqual(
                    self.client.post(
                        f"/api/leads/{lead['id']}/send-followup",
                        json={"subject": "First subject", "body": "First body"},
                    ).status_code,
                    200,
                )
                mock_resp.content = b'{"messageId": "<hist-msg-2>"}'
                mock_resp.json.return_value = {"messageId": "<hist-msg-2>"}
                self.assertEqual(
                    self.client.post(
                        f"/api/leads/{lead['id']}/send-second-followup",
                        json={"subject": "Second subject", "body": "Second body"},
                    ).status_code,
                    200,
                )

            delivered_body = json.dumps({
                "event": "delivered",
                "email": "history@example.com",
                "message-id": "<hist-msg-1>",
            }).encode("utf-8")
            sig = hmac.new(b"whsec-hist", delivered_body, hashlib.sha256).hexdigest()
            self.assertEqual(
                self.client.post(
                    "/api/webhooks/email/brevo",
                    content=delivered_body,
                    headers={"Content-Type": "application/json", "X-CloseLine-Signature": sig},
                ).status_code,
                200,
            )

        hist_r = self.client.get(f"/api/leads/{lead['id']}/emails")
        self.assertEqual(hist_r.status_code, 200)
        hist = hist_r.json()
        self.assertEqual(len(hist), 2)
        by_subj = {item["subject"]: item for item in hist}
        self.assertEqual(by_subj["First subject"]["status"], "delivered")
        self.assertEqual(by_subj["Second subject"]["status"], "sent")
        self.assertIsNotNone(by_subj["First subject"]["created_at"])

        # Unauthenticated gets 401; second user gets 404
        anon = self._new_client()
        self.assertEqual(anon.get(f"/api/leads/{lead['id']}/emails").status_code, 401)
        anon.close()

        other = self._new_client()
        self.assertEqual(self._signup(other, "other_hist@example.com").status_code, 200)
        self.assertEqual(other.get(f"/api/leads/{lead['id']}/emails").status_code, 404)
        other.close()

        # Legacy email_sends table missing subject column migrates safely
        tmp_dir = tempfile.mkdtemp()
        legacy_path = os.path.join(tmp_dir, "legacy_sends.db")
        eng = create_engine("sqlite:///" + legacy_path.replace("\\", "/"))
        try:
            with eng.begin() as conn:
                conn.execute(
                    text(
                        """
                        CREATE TABLE leads (
                            id INTEGER PRIMARY KEY,
                            full_name VARCHAR,
                            email VARCHAR,
                            status VARCHAR,
                            created_at DATETIME
                        )
                        """
                    )
                )
                conn.execute(
                    text(
                        """
                        CREATE TABLE email_sends (
                            id INTEGER PRIMARY KEY,
                            owner_id INTEGER NOT NULL,
                            lead_id INTEGER NOT NULL,
                            recipient_email VARCHAR(254) NOT NULL,
                            message_id VARCHAR(255),
                            provider VARCHAR(32) NOT NULL,
                            mode VARCHAR(16) NOT NULL,
                            sequence INTEGER NOT NULL,
                            status VARCHAR(32) NOT NULL,
                            created_at DATETIME NOT NULL
                        )
                        """
                    )
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO email_sends
                            (id, owner_id, lead_id, recipient_email, message_id, provider, mode, sequence, status, created_at)
                        VALUES (1, 1, 1, 'old@example.com', 'm1', 'brevo', 'live', 1, 'sent', '2026-01-01 00:00:00')
                        """
                    )
                )

            self.db_mod.init_db(eng)
            cols = {c["name"] for c in inspect(eng).get_columns("email_sends")}
            self.assertIn("subject", cols)
            with eng.connect() as conn:
                row = conn.execute(text("SELECT recipient_email, status, subject FROM email_sends WHERE id = 1")).fetchone()
            self.assertEqual(row[0], "old@example.com")
            self.assertEqual(row[1], "sent")
            self.assertIsNone(row[2])
        finally:
            eng.dispose()
            try:
                os.remove(legacy_path)
                os.rmdir(tmp_dir)
            except OSError:
                pass

    def test_webhook_disabled_unless_secret_set(self):
        lead = self._create_lead("nodeliver@example.com", consent_status="opted_in")
        self.assertEqual(
            self.client.post(f"/api/leads/{lead['id']}/send-followup", json={"subject": "Hi", "body": "Body"}).status_code,
            200,
        )
        for empty_secret in ("", "   "):
            with patch.dict(os.environ, {"EMAIL_WEBHOOK_SECRET": empty_secret}):
                r = self.client.post(
                    "/api/webhooks/email/brevo",
                    json={"event": "hard_bounce", "email": "nodeliver@example.com"},
                )
                self.assertEqual(r.status_code, 503)
                self.assertIn("disabled", r.json()["detail"].lower())

        self.assertEqual(self.client.get("/api/suppressions").json(), [])
        updated = next(item for item in self.client.get("/api/leads").json() if item["id"] == lead["id"])
        self.assertFalse(any(a["event"] == "Email bounced" for a in updated["activities"]))


class TestSecurityAndQualityPass(_IsolatedAppTestCase):
    def setUp(self):
        super().setUp()
        self.client = self._new_client()
        r = self._signup(self.client, "sec@example.com")
        self.assertEqual(r.status_code, 200)
        self.api_key = r.json()["api_key"]
        self.owner_id = r.json()["user"]["id"]

    def tearDown(self):
        self.client.close()

    def _create_lead(self, email="sec_lead@example.com", consent_status="opted_in"):
        r = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json={
                "full_name": "Priya Nair",
                "email": email,
                "company_name": "Acme FinTech",
                "company_size": 500,
                "industry": "FinTech",
                "job_title": "VP Marketing",
                "website_visits": 10,
                "pricing_page_views": 3,
                "last_active_days": 1,
                "consent_status": consent_status,
            },
        )
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_production_requires_secret_key_and_multibyte_password_validation(self):
        with patch.dict(os.environ, {"ENV": "production", "SECRET_KEY": "", "SESSION_SECRET": ""}):
            with self.assertRaises(RuntimeError):
                self.security_mod.get_session_secret()

        pw_multibyte = "😀" * 30  # 30 chars, 120 UTF-8 bytes > bcrypt 72-byte limit
        self.assertEqual(
            self._signup(self.client, "emoji@example.com", password=pw_multibyte).status_code,
            422,
        )
        self.assertEqual(
            self.client.post("/api/auth/login", json={"email": "emoji@example.com", "password": pw_multibyte}).status_code,
            422,
        )

    def test_login_runs_dummy_verify_for_unknown_user(self):
        with patch.object(self.main_mod, "verify_dummy_password") as m_dummy:
            r = self.client.post(
                "/api/auth/login",
                json={"email": "doesnotexist@example.com", "password": "wrongpassword"},
            )
            self.assertEqual(r.status_code, 401)
            self.assertEqual(m_dummy.call_count, 1)

    def test_api_and_unsubscribe_cache_and_referrer_headers(self):
        r_leads = self.client.get("/api/leads")
        r_me = self.client.get("/api/auth/me")
        self.assertEqual(r_leads.headers.get("Cache-Control"), "no-store")
        self.assertEqual(r_me.headers.get("Cache-Control"), "no-store")

        token = self.security_mod.sign_unsubscribe_token(self.owner_id, "hdr@example.com")
        r_unsub = self.client.get(f"/unsubscribe?token={token}")
        self.assertEqual(r_unsub.status_code, 200)
        self.assertEqual(r_unsub.headers.get("Cache-Control"), "no-store")
        self.assertEqual(r_unsub.headers.get("Referrer-Policy"), "no-referrer")

    def test_unsubscribe_rate_limit_and_replay_idempotency(self):
        lead = self._create_lead("replay@example.com", consent_status="opted_in")
        token = self.security_mod.sign_unsubscribe_token(self.owner_id, lead["email"], lead["id"])

        # Replaying POST /unsubscribe twice records only one Unsubscribed event
        self.assertEqual(self.client.post("/unsubscribe", data={"token": token}).status_code, 200)
        self.assertEqual(self.client.post("/unsubscribe", data={"token": token}).status_code, 200)
        updated = next(item for item in self.client.get("/api/leads").json() if item["id"] == lead["id"])
        unsub_events = [a for a in updated["activities"] if a["event"] == "Unsubscribed"]
        self.assertEqual(len(unsub_events), 1)

        # Rate limit enforced
        self.security_mod.rate_limiter.reset()
        with patch.dict(os.environ, {"RATE_LIMIT_UNSUBSCRIBE": "2"}):
            self.assertEqual(self.client.get(f"/unsubscribe?token={token}").status_code, 200)
            self.assertEqual(self.client.get(f"/unsubscribe?token={token}").status_code, 200)
            self.assertEqual(self.client.get(f"/unsubscribe?token={token}").status_code, 429)

    def test_webhook_rate_limit_size_limit_replay_and_cross_tenant_isolation(self):
        import hashlib
        import hmac
        import json

        lead = self._create_lead("whsec@example.com", consent_status="opted_in")
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.content = b'{"messageId": "<sec-wh-1>"}'
        mock_resp.json.return_value = {"messageId": "<sec-wh-1>"}

        secret = "whsec-sec-pass"
        live_env = {
            "EMAIL_MODE": "live",
            "BREVO_API_KEY": "fake-brevo-key",
            "EMAIL_SENDER_EMAIL": "hello@verified.example",
            "EMAIL_SENDER_NAME": "CloseLine Team",
            "EMAIL_PHYSICAL_ADDRESS": "123 Main St, Ahmedabad",
            "EMAIL_WEBHOOK_SECRET": secret,
        }
        with patch.dict(os.environ, live_env):
            with patch.object(self.email_mod.httpx, "post", return_value=mock_resp):
                self.assertEqual(
                    self.client.post(
                        f"/api/leads/{lead['id']}/send-followup",
                        json={"subject": "Hi", "body": "Body"},
                    ).status_code,
                    200,
                )

            # Oversized payload (> 256 KB) rejected with 413
            big_body = b"{" + (b" " * (256 * 1024 + 50)) + b"}"
            self.assertEqual(
                self.client.post(
                    "/api/webhooks/email/brevo",
                    content=big_body,
                    headers={"Content-Type": "application/json"},
                ).status_code,
                413,
            )

            # Explicit unknown message-id with owner's email must NOT fall back and corrupt owner's lead
            bogus_body = json.dumps({
                "event": "hard_bounce",
                "email": "whsec@example.com",
                "message-id": "<unrelated-other-tenant-msg>",
            }).encode("utf-8")
            bogus_sig = hmac.new(secret.encode("utf-8"), bogus_body, hashlib.sha256).hexdigest()
            r_bogus = self.client.post(
                "/api/webhooks/email/brevo",
                content=bogus_body,
                headers={"Content-Type": "application/json", "X-CloseLine-Signature": bogus_sig},
            )
            self.assertEqual(r_bogus.status_code, 200)
            self.assertEqual(r_bogus.json()["processed"], 0)
            self.assertEqual(self.client.get("/api/suppressions").json(), [])

            # Replaying the same delivered event does not duplicate timeline events
            del_body = json.dumps({
                "event": "delivered",
                "email": "whsec@example.com",
                "message-id": "<sec-wh-1>",
            }).encode("utf-8")
            del_sig = hmac.new(secret.encode("utf-8"), del_body, hashlib.sha256).hexdigest()
            r1 = self.client.post(
                "/api/webhooks/email/brevo",
                content=del_body,
                headers={"Content-Type": "application/json", "X-CloseLine-Signature": del_sig},
            )
            r2 = self.client.post(
                "/api/webhooks/email/brevo",
                content=del_body,
                headers={"Content-Type": "application/json", "X-CloseLine-Signature": del_sig},
            )
            self.assertEqual(r1.json()["processed"], 1)
            self.assertEqual(r2.json()["processed"], 0)
            updated = next(item for item in self.client.get("/api/leads").json() if item["id"] == lead["id"])
            self.assertEqual(len([a for a in updated["activities"] if a["event"] == "Email delivered"]), 1)

            # Replaying hard_bounce does not duplicate Email bounced timeline event
            bounce_body = json.dumps({
                "event": "hard_bounce",
                "email": "whsec@example.com",
                "message-id": "<sec-wh-1>",
            }).encode("utf-8")
            bounce_sig = hmac.new(secret.encode("utf-8"), bounce_body, hashlib.sha256).hexdigest()
            b1 = self.client.post(
                "/api/webhooks/email/brevo",
                content=bounce_body,
                headers={"Content-Type": "application/json", "X-CloseLine-Signature": bounce_sig},
            )
            b2 = self.client.post(
                "/api/webhooks/email/brevo",
                content=bounce_body,
                headers={"Content-Type": "application/json", "X-CloseLine-Signature": bounce_sig},
            )
            self.assertEqual(b1.json()["processed"], 1)
            self.assertEqual(b2.json()["processed"], 0)
            updated = next(item for item in self.client.get("/api/leads").json() if item["id"] == lead["id"])
            self.assertEqual(len([a for a in updated["activities"] if a["event"] == "Email bounced"]), 1)

            # Webhook rate limit enforced
            self.security_mod.rate_limiter.reset()
            with patch.dict(os.environ, {"RATE_LIMIT_EMAIL_WEBHOOK": "2"}):
                self.assertEqual(self.client.post("/api/webhooks/email/brevo", content=del_body).status_code, 401)
                self.assertEqual(self.client.post("/api/webhooks/email/brevo", content=del_body).status_code, 401)
                self.assertEqual(self.client.post("/api/webhooks/email/brevo", content=del_body).status_code, 429)

    def test_webhook_auth_rate_limit_and_demo_reset_rate_limit(self):
        self.security_mod.rate_limiter.reset()
        lead_payload = {
            "full_name": "Test Lead",
            "email": "rl@example.com",
            "company_name": "Acme",
            "company_size": 100,
            "industry": "SaaS",
            "job_title": "VP",
        }
        with patch.dict(os.environ, {"RATE_LIMIT_WEBHOOK_AUTH": "2", "RATE_LIMIT_DEMO_RESET": "2"}):
            self.assertEqual(
                self.client.post("/api/leads/ingest", headers={"X-API-Key": "cl_bad1"}, json=lead_payload).status_code,
                401,
            )
            self.assertEqual(
                self.client.post("/api/leads/ingest", headers={"X-API-Key": "cl_bad2"}, json=lead_payload).status_code,
                401,
            )
            self.assertEqual(
                self.client.post("/api/leads/ingest", headers={"X-API-Key": "cl_bad3"}, json=lead_payload).status_code,
                429,
            )

            self.assertEqual(self.client.post("/api/demo/reset").status_code, 200)
            self.assertEqual(self.client.post("/api/demo/reset").status_code, 200)
            self.assertEqual(self.client.post("/api/demo/reset").status_code, 429)

    def test_generate_followup_checks_owner_before_lock_and_input_validation(self):
        other = self._new_client()
        self.assertEqual(self._signup(other, "other_lock@example.com").status_code, 200)
        b_lead_id = other.get("/api/leads").json()[0]["id"]
        other.close()

        # Even if User B's lead_id is locked, User A gets 404 (not 409)
        with self.main_mod._draft_lock:
            self.main_mod._drafting_ids.add(b_lead_id)
        try:
            self.assertEqual(self.client.post(f"/api/leads/{b_lead_id}/generate-followup").status_code, 404)
        finally:
            with self.main_mod._draft_lock:
                self.main_mod._drafting_ids.discard(b_lead_id)

        lead = self._create_lead("val@example.com", consent_status="opted_in")
        # CRLF in Draft subject or whitespace-only body -> 422
        self.assertEqual(
            self.client.post(
                f"/api/leads/{lead['id']}/send-followup",
                json={"subject": "Hi\r\nBcc: evil@example.com", "body": "Body"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                f"/api/leads/{lead['id']}/send-followup",
                json={"subject": "Hi", "body": "   "},
            ).status_code,
            422,
        )
        # Newline in LeadIn full_name -> 422
        self.assertEqual(
            self.client.post(
                "/api/leads/try-live",
                json={
                    "full_name": "Bad\nName",
                    "email": "nl@example.com",
                    "company_name": "Acme",
                    "company_size": 50,
                    "industry": "SaaS",
                    "job_title": "VP",
                },
            ).status_code,
            422,
        )
        # NUL byte in CSV -> 400 (not 500)
        self.assertEqual(
            self.client.post(
                "/api/leads/upload-csv",
                files={"file": ("bad.csv", b"full_name,email\nA\x00B,a@example.com\n", "text/csv")},
            ).status_code,
            400,
        )
        # Unsafe PUBLIC_BASE_URL scheme -> 503
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "javascript:alert(1)"}):
            r_bad_url = self.client.post(
                f"/api/leads/{lead['id']}/send-followup",
                json={"subject": "Hi", "body": "Body"},
            )
            self.assertEqual(r_bad_url.status_code, 503)

    def test_rate_limiter_prunes_stale_buckets(self):
        from collections import deque
        import time

        rl = self.security_mod.RateLimiter()
        expired_ts = time.monotonic() - 120.0
        for i in range(10_005):
            rl._buckets[("test", f"ip-{i}")] = deque([expired_ts])
        rl.check("test", "fresh-ip", limit=5, window_seconds=60)
        self.assertLess(len(rl._buckets), 10)
        self.assertIn(("test", "fresh-ip"), rl._buckets)


class TestCRMImportAndExport(_IsolatedAppTestCase):
    def setUp(self):
        super().setUp()
        self.client = self._new_client()
        r = self._signup(self.client, "crm_owner@example.com")
        self.assertEqual(r.status_code, 200)
        self.api_key = r.json()["api_key"]

    def tearDown(self):
        self.client.close()

    def test_hubspot_nested_v1_and_flat_payloads_ingest_validate_and_dedupe(self):
        # HubSpot v3 nested properties payload
        hs_v3 = {
            "properties": {
                "firstname": "Priya",
                "lastname": "Nair",
                "email": "HubSpot@Example.com",
                "company": "Acme FinTech",
                "numberofemployees": "500",
                "industry": "FinTech",
                "jobtitle": "VP Marketing",
                "hs_analytics_num_visits": "12",
                "hs_pricing_page_views": "3",
                "hs_analytics_source": "ORGANIC_SEARCH",
            }
        }
        # Requires valid API key
        self.assertEqual(self.client.post("/api/leads/ingest", json=hs_v3).status_code, 401)

        r1 = self.client.post("/api/leads/ingest", headers={"X-API-Key": self.api_key}, json=hs_v3)
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        self.assertFalse(d1["duplicate"])
        self.assertEqual(d1["crm_format"], "hubspot")
        self.assertEqual(d1["full_name"], "Priya Nair")
        self.assertEqual(d1["email"], "hubspot@example.com")
        self.assertEqual(d1["company_name"], "Acme FinTech")
        self.assertEqual(d1["company_size"], 500)
        self.assertEqual(d1["job_title"], "VP Marketing")
        self.assertEqual(d1["lead_source"], "ORGANIC_SEARCH")
        self.assertEqual(d1["score"], 94)

        # HubSpot v1 wrapped {value: ...} payload with same email deduplicates and applies opt-out
        hs_v1 = {
            "properties": {
                "firstname": {"value": "Priya"},
                "lastname": {"value": "Nair"},
                "email": {"value": "HUBSPOT@example.com"},
                "company": {"value": "Acme FinTech"},
                "numberofemployees": {"value": "1500"},
                "industry": {"value": "FinTech"},
                "jobtitle": {"value": "VP Marketing"},
                "hs_email_optout": {"value": "true"},
            }
        }
        r2 = self.client.post("/api/leads/ingest", headers={"X-API-Key": self.api_key}, json=hs_v1)
        self.assertEqual(r2.status_code, 200)
        d2 = r2.json()
        self.assertTrue(d2["duplicate"])
        self.assertEqual(d2["id"], d1["id"])
        self.assertEqual(d2["company_size"], 1500)
        self.assertEqual(d2["consent_status"], "opted_out")

        # Flat HubSpot payload validation error (invalid employee count) -> 422
        hs_bad = {
            "firstname": "Bad",
            "lastname": "Row",
            "email": "bad_hs@example.com",
            "company": "Bad Co",
            "numberofemployees": "not-a-number",
            "industry": "SaaS",
            "jobtitle": "Founder",
        }
        self.assertEqual(
            self.client.post("/api/leads/ingest", headers={"X-API-Key": self.api_key}, json=hs_bad).status_code,
            422,
        )

    def test_salesforce_direct_and_wrapped_payloads_ingest_validate_and_dedupe(self):
        from datetime import datetime, timedelta, timezone

        two_days_ago = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")
        sf_direct = {
            "FirstName": "Rohan",
            "LastName": "Mehta",
            "Email": "SFLead@Example.com",
            "Company": "Vertex SaaS",
            "NumberOfEmployees": 250,
            "Industry": "SaaS",
            "Title": "Director of Sales",
            "LeadSource": "Web-to-Lead",
            "WebsiteVisits__c": 8,
            "PricingPageViews__c": 2,
            "LastActivityDate": two_days_ago,
        }
        r1 = self.client.post("/api/leads/ingest", headers={"X-API-Key": self.api_key}, json=sf_direct)
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        self.assertFalse(d1["duplicate"])
        self.assertEqual(d1["crm_format"], "salesforce")
        self.assertEqual(d1["full_name"], "Rohan Mehta")
        self.assertEqual(d1["email"], "sflead@example.com")
        self.assertEqual(d1["company_name"], "Vertex SaaS")
        self.assertEqual(d1["company_size"], 250)
        self.assertEqual(d1["lead_source"], "Web-to-Lead")
        self.assertEqual(d1["last_active_days"], 2)

        # Wrapped Salesforce record with same email deduplicates and marks opted_out
        sf_wrapped = {
            "sobject": {
                "FirstName": "Rohan",
                "LastName": "Mehta",
                "Email": "sflead@example.com",
                "Company": "Vertex SaaS",
                "NumberOfEmployees": 1200,
                "Industry": "SaaS",
                "Title": "VP Sales",
                "HasOptedOutOfEmail": True,
            }
        }
        r2 = self.client.post("/api/leads/ingest", headers={"X-API-Key": self.api_key}, json=sf_wrapped)
        self.assertEqual(r2.status_code, 200)
        d2 = r2.json()
        self.assertTrue(d2["duplicate"])
        self.assertEqual(d2["id"], d1["id"])
        self.assertEqual(d2["company_size"], 1200)
        self.assertEqual(d2["consent_status"], "opted_out")

        # Invalid Salesforce payload (missing Company) -> 422
        sf_bad = {
            "FirstName": "No",
            "LastName": "Company",
            "Email": "noco@example.com",
            "NumberOfEmployees": 50,
            "Industry": "SaaS",
            "Title": "Founder",
        }
        self.assertEqual(
            self.client.post("/api/leads/ingest", headers={"X-API-Key": self.api_key}, json=sf_bad).status_code,
            422,
        )

    def test_csv_export_scoped_to_owner_with_score_tier_stage_outcome_and_formula_safety(self):
        import csv
        import io

        anon = self._new_client()
        self.assertEqual(anon.get("/api/leads/export").status_code, 401)
        anon.close()

        # Ingest a lead with a formula-like company name for User A and close it as won
        la = self.client.post(
            "/api/leads/ingest",
            headers={"X-API-Key": self.api_key},
            json={
                "full_name": "Alice OwnerA",
                "email": "alice_a@example.com",
                "company_name": "=HYPERLINK(\"http://evil\")",
                "company_size": 500,
                "industry": "SaaS",
                "job_title": "VP Sales",
                "website_visits": 10,
                "pricing_page_views": 3,
                "last_active_days": 1,
            },
        ).json()
        self.assertEqual(
            self.client.patch(
                f"/api/leads/{la['id']}/stage",
                json={"stage": "Closed", "outcome": "won", "outcome_reason": "Signed contract"},
            ).status_code,
            200,
        )

        # User B ingests a private lead that must NOT appear in User A's export
        client_b = self._new_client()
        rb = self._signup(client_b, "crm_other@example.com")
        self.assertEqual(rb.status_code, 200)
        key_b = rb.json()["api_key"]
        client_b.post(
            "/api/leads/ingest",
            headers={"X-API-Key": key_b},
            json={
                "full_name": "Bob SecretB",
                "email": "bob_secret@example.com",
                "company_name": "Secret Co",
                "company_size": 300,
                "industry": "FinTech",
                "job_title": "CEO",
            },
        )
        client_b.close()

        exp = self.client.get("/api/leads/export")
        self.assertEqual(exp.status_code, 200)
        self.assertIn("text/csv", exp.headers.get("content-type", ""))
        self.assertEqual(exp.headers.get("cache-control"), "no-store")
        self.assertIn("attachment;", exp.headers.get("content-disposition", ""))

        rows = list(csv.DictReader(io.StringIO(exp.text)))
        self.assertEqual(len(rows), 26)
        for col in ("score", "tier", "stage", "outcome", "outcome_reason"):
            self.assertIn(col, rows[0])

        emails = {row["email"] for row in rows}
        self.assertIn("alice_a@example.com", emails)
        self.assertNotIn("bob_secret@example.com", emails)

        alice_row = next(row for row in rows if row["email"] == "alice_a@example.com")
        self.assertEqual(alice_row["stage"], "Closed")
        self.assertEqual(alice_row["outcome"], "won")
        self.assertEqual(alice_row["outcome_reason"], "Signed contract")
        self.assertTrue(alice_row["company_name"].startswith("'="))


class TestViteFrontendServing(_IsolatedAppTestCase):
    def test_app_serves_vite_build_and_assets_and_blocks_traversal(self):
        import re

        dist_index = self.main_mod.FRONTEND_DIST_DIR / "index.html"
        if not dist_index.is_file():
            self.skipTest(
                "frontend/dist/index.html not found; build the frontend first (cd frontend && npm ci && npm run build)."
            )

        with self._new_client() as c:
            landing = c.get("/")
            self.assertEqual(landing.status_code, 200)

            app_resp = c.get("/app")
            self.assertEqual(app_resp.status_code, 200)
            self.assertIn("/app/assets/", app_resp.text)

            asset_urls = re.findall(r'(?:src|href)="(/app/assets/[^"]+)"', app_resp.text)
            self.assertGreaterEqual(len(asset_urls), 2)
            for url in asset_urls:
                ar = c.get(url)
                self.assertEqual(ar.status_code, 200, url)
                self.assertGreater(len(ar.content), 0, url)
                self.assertIn("immutable", ar.headers.get("cache-control", ""))

            # Traversal outside frontend/dist/assets is rejected
            trav = c.get("/app/assets/../../app/main.py")
            self.assertEqual(trav.status_code, 404)


if __name__ == "__main__":
    unittest.main()
