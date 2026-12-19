"""Read upstream cards without conflating event dates and query cutoff dates."""

import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from jsonschema import Draft202012Validator

from .config import ROOT

CARD_V1 = "bioradar.upstream_card.v1"
CARD_V13 = "bioradar.upstream_card.v1.3"
CARD_VERSIONS = {CARD_V1, CARD_V13}
CARD_TYPES = {"fact_card", "judgment_card", "update_notice_card", "lead_card"}
BEIJING = timezone(timedelta(hours=8))
OFFICIAL_EXCERPT_SOURCES = frozenset(
    (
        "hkex", "hkex_reports", "cninfo", "sec_8k", "sec_filings", "nmpa", "cde", "cde_xxgk",
        "cde_gs", "cde_hymlj", "cde_zdyz", "cde_ftjpz", "atlas_claims:cde_accept", "fda_press",
        "fda_crl", "fda_warning_letters", "fda_api_enforcement", "fda_drug_safety", "fda_api_drug_label",
        "fda_api_drugsfda", "fda_drugsfda_files", "fda_api_orangebook", "fda_orangebook_files",
        "ema", "ema_medicines", "who_don", "clinicaltrials", "chictr", "cde_ctr",
    )
)


@lru_cache(maxsize=1)
def card_validator():
    schema = json.loads((ROOT / "config/upstream-card-v1.3.json").read_text("utf-8-sig"))
    # Local pull/backfill extensions predate the v1.3.6 distribution schema.
    for field in ("numbers", "look_points", "readers", "rank_reasons"):
        schema["properties"].setdefault(field, {"type": ["array", "null"]})
    schema["properties"].setdefault("web_suggested_title", {"type": ["string", "null"]})
    schema["properties"].setdefault("rank_score", {"type": ["number", "null"]})
    schema["properties"].setdefault("_backfill", {"type": "boolean"})
    schema["properties"].setdefault("watchlist_ids", {
        "type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 128},
    })
    return Draft202012Validator(schema)


def app_blocks(card, kind):
    payload = card.get("app_blocks")
    blocks = payload.get("blocks") if isinstance(payload, dict) else None
    return [b for b in blocks if isinstance(b, dict) and b.get("block_type") == kind] if isinstance(blocks, list) else []


def event_timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=BEIJING)


def source_excerpt(card, *, version_id=None):
    excerpt = card.get("source_excerpt")
    if not isinstance(excerpt, dict) or excerpt.get("is_statutory_official") is not True:
        return None
    source = excerpt.get("source_name")
    text = excerpt.get("text")
    if (
        not isinstance(source, str)
        or source not in OFFICIAL_EXCERPT_SOURCES
        or not isinstance(text, str)
        or not 1 <= len(text) <= 1500
    ):
        return None
    anchor = excerpt.get("version_id")
    matches = {
        ref["version_id"] for ref in card.get("citations") or []
        if isinstance(ref, dict) and ref.get("source_id") == source and isinstance(ref.get("version_id"), str)
    }
    if not matches or (anchor is not None and (not isinstance(anchor, str) or anchor not in matches)):
        return None
    if not anchor and len(matches) == 1:
        anchor = next(iter(matches))
    if version_id and anchor != version_id:
        return None
    return {"text": text, "source_name": source, "version_id": anchor, "truncated": excerpt.get("truncated")}


def key_facts(card, *, version_id=None):
    facts = []
    entries = card.get("key_facts")
    if not isinstance(entries, list):
        return facts
    for entry in entries[:5]:
        if not isinstance(entry, dict) or not isinstance(entry.get("text"), str) or not entry["text"].strip():
            continue
        anchor, offset = entry.get("version_id"), entry.get("char_offset")
        if version_id and anchor != version_id:
            continue
        if entry.get("fact_type") != "batch_summary" and (
            not isinstance(anchor, str) or not anchor.strip() or type(offset) is not int or offset < 0
        ):
            continue
        facts.append({key: entry[key] for key in ("text", "fact_type", "version_id", "char_offset") if key in entry})
    return facts
