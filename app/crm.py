"""CRM payload field-mapping (HubSpot & Salesforce) and safe CSV helpers."""
from datetime import datetime, timezone
from typing import Any

_HUBSPOT_KEYS = {
    "firstname",
    "lastname",
    "jobtitle",
    "numberofemployees",
    "numemployees",
    "hs_analytics_num_visits",
    "hs_analytics_source",
    "hs_pricing_page_views",
    "hs_email_optout",
    "notes_last_updated",
}

_SALESFORCE_KEYS = {
    "FirstName",
    "LastName",
    "Email",
    "Company",
    "Title",
    "Industry",
    "NumberOfEmployees",
    "LeadSource",
    "HasOptedOutOfEmail",
    "LastActivityDate",
    "WebsiteVisits__c",
    "PricingPageViews__c",
    "LastActiveDays__c",
    "Name",
}


def _unwrap_value(val: Any) -> Any:
    """Unwrap HubSpot v1 property objects like {'value': '...'}."""
    if isinstance(val, dict) and "value" in val:
        return val["value"]
    return val


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        return val.strip().lower() in ("true", "1", "yes", "y")
    return False


def _to_int(val: Any, default: Any = None) -> Any:
    if val is None or (isinstance(val, str) and not val.strip()):
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val) if val.is_integer() else val
    if isinstance(val, str):
        cleaned = val.replace(",", "").strip()
        try:
            return int(cleaned)
        except ValueError:
            return val
    return val


def _first_present(d: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if k in d and d[k] is not None:
            v = d[k]
            if not (isinstance(v, str) and not v.strip()):
                return v
    return None


def _days_since_iso(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        # HubSpot notes_last_updated can be epoch milliseconds or seconds
        ts = float(val)
        if ts > 1e11:
            ts /= 1000.0
        try:
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            return max(0, (datetime.now(timezone.utc).date() - dt.date()).days)
        except (OSError, OverflowError, ValueError):
            return None
    if not isinstance(val, str) or not val.strip():
        return None
    raw = val.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc).date() - dt.date()).days)
    except ValueError:
        return None


def _map_hubspot(props: dict[str, Any]) -> dict[str, Any]:
    unwrapped = {k: _unwrap_value(v) for k, v in props.items()}
    first = _first_present(unwrapped, "firstname") or ""
    last = _first_present(unwrapped, "lastname") or ""
    joined = " ".join(str(p).strip() for p in (first, last) if str(p).strip())
    full_name = _first_present(unwrapped, "full_name") or joined or _first_present(unwrapped, "name")

    raw_last_active = _first_present(unwrapped, "last_active_days")
    if raw_last_active is not None:
        last_active_days = _to_int(raw_last_active, 0)
    else:
        derived = _days_since_iso(_first_present(unwrapped, "notes_last_updated"))
        last_active_days = derived if derived is not None else 0

    explicit_consent = _first_present(unwrapped, "consent_status")
    if explicit_consent is not None:
        consent_status = explicit_consent
    elif _to_bool(unwrapped.get("hs_email_optout")):
        consent_status = "opted_out"
    else:
        consent_status = "unknown"

    return {
        "full_name": full_name,
        "email": _first_present(unwrapped, "email"),
        "company_name": _first_present(unwrapped, "company_name", "company"),
        "company_size": _to_int(_first_present(unwrapped, "company_size", "numberofemployees", "numemployees")),
        "industry": _first_present(unwrapped, "industry"),
        "job_title": _first_present(unwrapped, "job_title", "jobtitle"),
        "lead_source": _first_present(unwrapped, "lead_source", "hs_analytics_source") or "hubspot",
        "website_visits": _to_int(_first_present(unwrapped, "website_visits", "hs_analytics_num_visits"), 0),
        "pricing_page_views": _to_int(_first_present(unwrapped, "pricing_page_views", "hs_pricing_page_views"), 0),
        "last_active_days": last_active_days,
        "consent_status": consent_status,
    }


def _map_salesforce(rec: dict[str, Any]) -> dict[str, Any]:
    first = _first_present(rec, "FirstName") or ""
    last = _first_present(rec, "LastName") or ""
    joined = " ".join(str(p).strip() for p in (first, last) if str(p).strip())
    full_name = _first_present(rec, "full_name", "Name") or joined

    raw_last_active = _first_present(rec, "LastActiveDays__c", "last_active_days")
    if raw_last_active is not None:
        last_active_days = _to_int(raw_last_active, 0)
    else:
        derived = _days_since_iso(_first_present(rec, "LastActivityDate"))
        last_active_days = derived if derived is not None else 0

    explicit_consent = _first_present(rec, "consent_status")
    if explicit_consent is not None:
        consent_status = explicit_consent
    elif _to_bool(rec.get("HasOptedOutOfEmail")):
        consent_status = "opted_out"
    else:
        consent_status = "unknown"

    return {
        "full_name": full_name,
        "email": _first_present(rec, "Email", "email"),
        "company_name": _first_present(rec, "Company", "company_name"),
        "company_size": _to_int(_first_present(rec, "NumberOfEmployees", "company_size")),
        "industry": _first_present(rec, "Industry", "industry"),
        "job_title": _first_present(rec, "Title", "job_title"),
        "lead_source": _first_present(rec, "LeadSource", "lead_source") or "salesforce",
        "website_visits": _to_int(_first_present(rec, "WebsiteVisits__c", "website_visits"), 0),
        "pricing_page_views": _to_int(_first_present(rec, "PricingPageViews__c", "pricing_page_views"), 0),
        "last_active_days": last_active_days,
        "consent_status": consent_status,
    }


def normalize_ingest_payload(raw: Any) -> tuple[dict[str, Any], str]:
    """Map HubSpot-style, Salesforce-style, or native CloseLine JSON into LeadIn fields."""
    if not isinstance(raw, dict):
        raise ValueError("Payload must be a JSON object.")

    # HubSpot v1/v3 nested properties object
    if isinstance(raw.get("properties"), dict):
        return _map_hubspot(raw["properties"]), "hubspot"

    # Salesforce wrapped record
    for wrapper in ("sobject", "record", "Lead"):
        if isinstance(raw.get(wrapper), dict):
            return _map_salesforce(raw[wrapper]), "salesforce"

    # Salesforce flat PascalCase Lead payload
    if any(k in raw for k in _SALESFORCE_KEYS):
        return _map_salesforce(raw), "salesforce"

    # HubSpot flat lowercase payload
    if any(k in raw for k in _HUBSPOT_KEYS) or ("company" in raw and "company_name" not in raw):
        return _map_hubspot(raw), "hubspot"

    return raw, "native"


def csv_safe_cell(value: Any) -> str:
    """Serialize a cell value safely for CSV export, neutralizing formula injection."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text
