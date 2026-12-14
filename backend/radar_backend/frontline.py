"""One-source, manually reviewed frontline briefs. Never a fact-card exemption."""

from urllib.parse import urlsplit

FRONTLINE = "frontline-review"


def is_lead(card):
    verify = card.get("verify") or {}
    lead = card.get("lead") or {}
    if not isinstance(verify, dict) or not isinstance(lead, dict):
        return False
    if not (
        card.get("column_code") == "frontline"
        and card.get("card_type") == "lead_card"
        and card.get("result_nature") == "clue"
        and card.get("state") == "open"
        and card.get("verification_status") == "pending"
        and card.get("is_preview") is False
        and not any(card.get(k) for k in ("is_demo", "parse_gate_blocked", "notice_kind"))
        and verify.get("mode") == "social_opinion_only"
        and verify.get("status") == "opinion_extracted_unverified"
        and verify.get("biocheck_status") == "opinion_extracted_unverified"
        and verify.get("allow_auto_publish") is False
        and isinstance(lead.get("claim_zh"), str)
        and lead.get("claim_zh")
        and lead.get("unverified_note")
        and not lead.get("promoted_to_card_id")
        and card.get("evidence_version_id")
    ):
        return False
    for ref in card.get("citations") or []:
        if not isinstance(ref, dict) or ref.get("version_id") != card["evidence_version_id"]:
            continue
        try:
            url = urlsplit(str(ref.get("source_url") or ""))
        except ValueError:
            continue
        if url.scheme in ("https", "http") and url.hostname and not url.username and not url.password:
            return True
    return False


def manual_frontline(payload):
    return (
        payload.get("preset_key") == FRONTLINE
        and payload.get("source") == "platform"
        and payload.get("kind") == "brief"
        and payload.get("publication_mode") == "manual"
        and len(payload.get("editorial_sources") or []) == 1
    )
