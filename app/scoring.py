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


MIN_CALIBRATION_SAMPLE = 50

SCORING_SIGNALS = (
    {"key": "company_size_1000_plus", "label": "Company size: 1,000+ employees", "category": "fit", "current_points": 15, "max_points": 15},
    {"key": "company_size_200_999", "label": "Company size: 200–999 employees", "category": "fit", "current_points": 12, "max_points": 15},
    {"key": "company_size_50_199", "label": "Company size: 50–199 employees", "category": "fit", "current_points": 8, "max_points": 15},
    {"key": "company_size_1_49", "label": "Company size: 1–49 employees", "category": "fit", "current_points": 3, "max_points": 15},
    {"key": "target_industry", "label": "Target industry", "category": "fit", "current_points": 10, "max_points": 10},
    {"key": "decision_maker", "label": "Decision-maker role", "category": "fit", "current_points": 15, "max_points": 15},
    {"key": "manager_level", "label": "Manager-level role", "category": "fit", "current_points": 8, "max_points": 15},
    {"key": "pricing_page_views", "label": "Pricing page views", "category": "intent", "current_points": 10, "max_points": 30},
    {"key": "website_visits", "label": "Website visits", "category": "intent", "current_points": 1, "max_points": 15},
    {"key": "active_within_7d", "label": "Active within 7 days", "category": "intent", "current_points": 15, "max_points": 15},
    {"key": "active_8_30d", "label": "Active 8–30 days ago", "category": "intent", "current_points": 7, "max_points": 15},
)


def matched_signals(d):
    """Return canonical scoring signal keys that fire for a lead dict."""
    keys = []
    size = d["company_size"]
    if size >= 1000:
        keys.append("company_size_1000_plus")
    elif size >= 200:
        keys.append("company_size_200_999")
    elif size >= 50:
        keys.append("company_size_50_199")
    else:
        keys.append("company_size_1_49")

    if (d.get("industry") or "").lower() in TARGETS:
        keys.append("target_industry")

    title = (d.get("job_title") or "").lower()
    if re.search(r"\b(vp|director|founder|head|chief|ceo|cto|cmo)\b", title):
        keys.append("decision_maker")
    elif "manager" in title:
        keys.append("manager_level")

    if d.get("pricing_page_views"):
        keys.append("pricing_page_views")
    if d.get("website_visits"):
        keys.append("website_visits")

    days = d["last_active_days"]
    if days <= 7:
        keys.append("active_within_7d")
    elif days <= 30:
        keys.append("active_8_30d")

    return keys


def build_calibration_report(closed_leads):
    """Build an advisory-only weight calibration report. Never modifies scoring weights."""
    excluded_synthetic_count = sum(1 for l in closed_leads if l.get("is_synthetic"))
    eligible = [l for l in closed_leads if not l.get("is_synthetic") and l.get("outcome") in ("won", "lost")]
    sample_size = len(eligible)
    won_count = sum(1 for l in eligible if l["outcome"] == "won")
    lost_count = sample_size - won_count
    baseline_win_rate = round(won_count / sample_size, 4) if sample_size else None
    has_enough_data = sample_size >= MIN_CALIBRATION_SAMPLE

    if not has_enough_data:
        warning = (
            f"Not enough data to suggest weight changes: {sample_size} of {MIN_CALIBRATION_SAMPLE} "
            "required closed, non-synthetic leads recorded. Small samples are unreliable, and scoring "
            "weights are never changed automatically."
        )
    else:
        warning = (
            "Small or skewed samples can be unreliable. These suggestions are advisory only — "
            "CloseLine never changes scoring weights automatically."
        )

    suggestions = []
    if has_enough_data:
        eligible_signals = [(l, set(matched_signals(l))) for l in eligible]
        for sig in SCORING_SIGNALS:
            key = sig["key"]
            with_sig = [l for l, ks in eligible_signals if key in ks]
            without_sig = [l for l, ks in eligible_signals if key not in ks]
            if len(with_sig) < 5 or len(without_sig) < 5:
                continue
            wr_with = sum(1 for l in with_sig if l["outcome"] == "won") / len(with_sig)
            wr_without = sum(1 for l in without_sig if l["outcome"] == "won") / len(without_sig)
            lift = wr_with - wr_without
            cur = sig["current_points"]
            if lift >= 0.10:
                delta = 1 if cur == 1 else (3 if lift >= 0.25 else 2)
                suggested = cur + delta
                suggestions.append({
                    "key": key,
                    "label": sig["label"],
                    "category": sig["category"],
                    "current_points": cur,
                    "suggested_points": suggested,
                    "direction": "increase",
                    "sample_with": len(with_sig),
                    "sample_without": len(without_sig),
                    "win_rate_with": round(wr_with, 4),
                    "win_rate_without": round(wr_without, 4),
                    "lift": round(lift, 4),
                    "rationale": (
                        f"Win rate is {round(wr_with * 100, 1)}% with this signal vs "
                        f"{round(wr_without * 100, 1)}% without it (n={len(with_sig)})."
                    ),
                })
            elif lift <= -0.10:
                delta = 1 if cur == 1 else (3 if lift <= -0.25 else 2)
                suggested = max(0, cur - delta)
                if suggested < cur:
                    suggestions.append({
                        "key": key,
                        "label": sig["label"],
                        "category": sig["category"],
                        "current_points": cur,
                        "suggested_points": suggested,
                        "direction": "decrease",
                        "sample_with": len(with_sig),
                        "sample_without": len(without_sig),
                        "win_rate_with": round(wr_with, 4),
                        "win_rate_without": round(wr_without, 4),
                        "lift": round(lift, 4),
                        "rationale": (
                            f"Win rate is {round(wr_with * 100, 1)}% with this signal vs "
                            f"{round(wr_without * 100, 1)}% without it (n={len(with_sig)})."
                        ),
                    })
        suggestions.sort(key=lambda x: abs(x["lift"]), reverse=True)

    return {
        "min_sample_size": MIN_CALIBRATION_SAMPLE,
        "sample_size": sample_size,
        "won_count": won_count,
        "lost_count": lost_count,
        "excluded_synthetic_count": excluded_synthetic_count,
        "has_enough_data": has_enough_data,
        "baseline_win_rate": baseline_win_rate,
        "auto_applied": False,
        "warning": warning,
        "suggestions": suggestions,
    }
