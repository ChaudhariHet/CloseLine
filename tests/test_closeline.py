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

    def test_rate_limit_fallback_and_key_redaction(self):
        from app import followup

        fake_key = "test-secret-gemini-key-12345"
        req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/test:generateContent")
        resp = httpx.Response(429, request=req, text=f"RESOURCE_EXHAUSTED quota for {fake_key}")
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
        self.assertNotIn(fake_key, joined_logs)


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp()
        cls._db_path = os.path.join(cls._tmpdir, "test_closeline.db")
        cls._env_patch = patch.dict(
            os.environ,
            {
                "DATABASE_URL": "sqlite:///" + cls._db_path.replace("\\", "/"),
                "GEMINI_API_KEY": "",
            },
        )
        cls._env_patch.start()
        import app.db
        import app.main

        importlib.reload(app.db)
        importlib.reload(app.main)
        cls.main_mod = app.main
        cls.client = TestClient(app.main.app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.main_mod.engine.dispose()
        cls._env_patch.stop()
        try:
            os.remove(cls._db_path)
            os.rmdir(cls._tmpdir)
        except OSError:
            pass

    def setUp(self):
        r = self.client.post("/api/demo/reset")
        self.assertEqual(r.status_code, 200)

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
            r1 = self.client.post("/api/leads/ingest?draft_now=true", json=payload)
            self.assertEqual(r1.status_code, 200)
            d1 = r1.json()
            self.assertFalse(d1["duplicate"])
            self.assertEqual(d1["email"], "priya@example.com")
            self.assertEqual(d1["score"], 94)
            self.assertEqual(d1["draft_source"], "ai")
            self.assertEqual(mock_gen.call_count, 1)

            # Submitting the same email with different case updates the existing lead instead of adding a duplicate
            r2 = self.client.post(
                "/api/leads/ingest?draft_now=true",
                json={**payload, "email": "PRIYA@example.com", "company_size": 1500},
            )
            self.assertEqual(r2.status_code, 200)
            d2 = r2.json()
            self.assertTrue(d2["duplicate"])
            self.assertEqual(d2["id"], d1["id"])
            self.assertEqual(d2["score"], 97)
            self.assertEqual(len(self.client.get("/api/leads").json()), 26)
            # Already drafted: no extra AI call on duplicate update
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

        # Qualified stops reminders on a second sent lead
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


if __name__ == "__main__":
    unittest.main()
