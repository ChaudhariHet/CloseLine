"""Rule-based score: firmographic fit (40) + behavioural intent (60)."""
import re

TARGETS = {"saas", "fintech", "manufacturing", "healthcare", "retail"}

def score_breakdown(d):
    fit_reasons, fit_score = [], 0
    intent_reasons, intent_score = [], 0

    def add_fit(points, label):
        nonlocal fit_score
        fit_score += points
        fit_reasons.append(f"{label} (+{points})")

    def add_intent(points, label):
        nonlocal intent_score
        intent_score += points
        intent_reasons.append(f"{label} (+{points})")

    size = d["company_size"]
    add_fit(15 if size >= 1000 else 12 if size >= 200 else 8 if size >= 50 else 3, f"{size} employees")
    if d["industry"].lower() in TARGETS:
        add_fit(10, "Target industry")
    title = d["job_title"].lower()
    if re.search(r"\b(vp|director|founder|head|chief|ceo|cto|cmo)\b", title):
        add_fit(15, "Decision-maker")
    elif "manager" in title:
        add_fit(8, "Manager-level")

    if d["pricing_page_views"]:
        add_intent(min(d["pricing_page_views"] * 10, 30), "Pricing page views")
    if d["website_visits"]:
        add_intent(min(d["website_visits"], 15), "Website visits")
    days = d["last_active_days"]
    if days <= 30:
        add_intent(15 if days <= 7 else 7, f"Active {days} days ago")

    total = fit_score + intent_score
    tier = "Hot" if total >= 75 else "Warm" if total >= 45 else "Cold"
    return {
        "score": total,
        "tier": tier,
        "reasons": fit_reasons + intent_reasons,
        "fit_score": fit_score,
        "intent_score": intent_score,
        "fit_reasons": fit_reasons,
        "intent_reasons": intent_reasons,
    }

def score_lead(d):
    b = score_breakdown(d)
    return b["score"], b["tier"], b["reasons"]

NEXT_ACTIONS = {
    "Hot": "Call today",
    "Warm": "Send industry example",
    "Cold": "Add to nurture list",
}

def next_action(tier):
    return NEXT_ACTIONS.get(tier, "Add to nurture list")
