import importlib
import os
import tempfile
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
        import app.main
        import app.security

        importlib.reload(app.security)
        importlib.reload(app.db)
        importlib.reload(app.main)
        cls.main_mod = app.main
        cls.db_mod = app.db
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


if __name__ == "__main__":
    unittest.main()
