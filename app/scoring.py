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

def score_gap(d):
    """Explain what a Warm or Cold lead is missing to reach the next tier, using exact scoring rules."""
    b = score_breakdown(d)
    tier = b["tier"]
    if tier == "Hot":
        return {"next_tier": None, "points_needed": 0, "suggestions": []}
    next_tier = "Hot" if tier == "Warm" else "Warm"
    target = 75 if next_tier == "Hot" else 45
    needed = max(0, target - b["score"])
    suggestions = []

    pricing_pts = min(d["pricing_page_views"] * 10, 30)
    if pricing_pts < 30:
        gain = 30 - pricing_pts
        suggestions.append({"category": "intent", "max_gain": gain, "label": f"Pricing page views (+10 each, up to +{gain})"})

    days = d["last_active_days"]
    active_pts = 15 if days <= 7 else 7 if days <= 30 else 0
    if active_pts < 15:
        gain = 15 - active_pts
        suggestions.append({"category": "intent", "max_gain": gain, "label": f"Active within the last 7 days (+{gain})"})

    visit_pts = min(d["website_visits"], 15)
    if visit_pts < 15:
        gain = 15 - visit_pts
        suggestions.append({"category": "intent", "max_gain": gain, "label": f"Additional website visits (+1 each, up to +{gain})"})

    title = d["job_title"].lower()
    title_pts = 15 if re.search(r"\b(vp|director|founder|head|chief|ceo|cto|cmo)\b", title) else 8 if "manager" in title else 0
    if title_pts < 15:
        gain = 15 - title_pts
        suggestions.append({"category": "fit", "max_gain": gain, "label": f"Decision-maker role (VP, Director, Head, Founder, C-level) (+{gain})"})

    if d["industry"].lower() not in TARGETS:
        suggestions.append({"category": "fit", "max_gain": 10, "label": "Target industry (SaaS, FinTech, Manufacturing, Healthcare, Retail) (+10)"})

    size = d["company_size"]
    size_pts = 15 if size >= 1000 else 12 if size >= 200 else 8 if size >= 50 else 3
    if size_pts < 15:
        gain = 15 - size_pts
        suggestions.append({"category": "fit", "max_gain": gain, "label": f"Larger company size (up to +{gain} at 1,000+ employees)"})

    suggestions.sort(key=lambda x: (0 if x["category"] == "intent" else 1, -x["max_gain"]))
    return {"next_tier": next_tier, "points_needed": needed, "suggestions": suggestions}
