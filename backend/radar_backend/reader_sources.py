"""Project stored provenance into reader-facing references without exposing raw data."""

from __future__ import annotations

from datetime import date
from urllib.parse import urlsplit

SOURCE_NAMES = {
    "clinicaltrials": "ClinicalTrials.gov",
    "pubmed": "PubMed",
    "europe_pmc": "Europe PMC",
    "chictr": "中国临床试验注册中心",
    "nmpa": "国家药品监督管理局",
    "cde": "国家药监局药品审评中心",
    "fda": "美国食品药品监督管理局",
    "ema": "欧洲药品管理局",
    "hkex": "香港交易所",
}


def safe_url(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme in {"https", "http"}
            and parsed.hostname
            and not parsed.username
            and not parsed.password
        ):
            return value
    except ValueError:
        pass
    return None


def label(value) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    text = value.strip()
    if any(x in text for x in ("{", "}", "<", ">", "\n", "MCP", "snapshot:", "evidence:")):
        return ""
    return text[:300]


def reader_sources(card: dict) -> list[dict]:
    sources = []
    seen = set()

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            url = safe_url(value.get("url") or value.get("source_url"))
            source_id = value.get("source_id")
            title = label(value.get("title"))
            if url and (source_id or title):
                name = SOURCE_NAMES.get(str(source_id)) or urlsplit(url).hostname
                published = value.get("published_at")
                if isinstance(published, dict):
                    published = published.get("value")
                try:
                    published = date.fromisoformat(str(published)[:10]).isoformat()
                except ValueError:
                    published = None
                key = (url, published)
                if key not in seen:
                    seen.add(key)
                    sources.append({"name": name, "title": title, "published_at": published, "url": url})
            for key, child in value.items():
                if key not in {"ontology_envelope", "coverage_ledger"} and isinstance(child, (list, dict)):
                    visit(child)

    visit(card)
    if sources:
        return sources
    source_id = str(card.get("source_name", ""))
    name = SOURCE_NAMES.get(source_id) or label(source_id)
    if not name or "_" in name or ":" in name:
        name = "研究资料"
    return [{"name": name, "title": "", "published_at": None, "url": None}]


def reader_source_groups(cards: list[dict]) -> list[list[dict]]:
    """A compact response may omit the source label another citation of that version contains."""
    groups = [reader_sources(card) for card in cards]
    by_version = {}

    def versions(value):
        found = set()
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"version_id", "evidence_version_id"} and isinstance(child, str) and child:
                    found.add(child)
                elif isinstance(child, (list, dict)):
                    found.update(versions(child))
        elif isinstance(value, list):
            for child in value:
                found.update(versions(child))
        return found

    for card, sources in zip(cards, groups, strict=True):
        version = card.get("evidence_version_id")
        # Multi-version cards keep their own sources, but cannot donate an ambiguous list.
        if version and versions(card) == {version} and any(source["url"] for source in sources):
            by_version.setdefault(version, sources)
    return [
        by_version.get(card.get("evidence_version_id"), sources)
        if sources == [{"name": "研究资料", "title": "", "published_at": None, "url": None}]
        else sources
        for card, sources in zip(cards, groups, strict=True)
    ]
