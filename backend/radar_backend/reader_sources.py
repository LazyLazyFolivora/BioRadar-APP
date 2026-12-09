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
    "cde_ctr": "中国药物临床试验登记",
    "cde_gs": "药审中心公示",
    "cde_xxgk": "药审中心信息公开",
    "cde_hymlj": "中国上市药品目录集",
    "fda_orangebook_files": "FDA 橙皮书",
    "fda_api_orangebook": "FDA 橙皮书（旧接口）",
    "fda_warning_letters": "FDA 警告信",
    "fda_drug_safety": "FDA 药品安全通告",
    "fda_api_enforcement": "FDA 执法与召回",
    "cninfo": "巨潮资讯",
    "arxiv": "arXiv",
    "biorxiv": "bioRxiv",
    "medrxiv": "medRxiv",
    "sec": "美国证券交易委员会",
    "roche": "罗氏公开资料",
    "phirda": "中国医药创新促进会",
    "company_news": "企业公开资讯",
    "rss_press": "新闻订阅源",
    "who_don": "世界卫生组织疫情通报",
    "bydrug_news": "药研资讯",
    "vcbeat_news": "动脉网",
    "gdelt_doc": "GDELT 资讯",
    "nhsa_price_negotiation": "医保谈判价格与支付标准",
    "vbp_centralized_procurement": "集采中选价格与报量",
    "cn_patent_db": "中国专利",
    "production_site": "生产场地与在产供货",
    "org_region_attribution": "企业统一属地",
    "wet_lab_experiments": "内部实验记录",
    "deal_financial_terms": "授权交易金额与里程碑",
    "pharmacoeconomics_pricing": "药物经济学与采购价格",
}


def source_metadata(payload):
    """Project upstream coverage into human labels; don't expose operational status prose."""
    fresh = (
        payload.get("sources_fresh_to")
        or (payload.get("coverage_ledger") or {}).get("sources_fresh_to")
        or {}
    )
    if not isinstance(fresh, dict):
        fresh = {}
    health = payload.get("sources_latest_fetched_at") or {}
    sources = []
    retired = (
        payload.get("retired_sources") or (payload.get("coverage_ledger") or {}).get("retired_sources") or []
    )
    retired_codes = (
        set(retired)
        if isinstance(retired, dict)
        else {
            value if isinstance(value, str) else value.get("source_id") or value.get("code")
            for value in retired
            if isinstance(value, (str, dict))
        }
    )
    for code, value in fresh.items():
        if not isinstance(value, str):
            continue
        name = SOURCE_NAMES.get(code) or SOURCE_NAMES.get(code.split("_")[0]) or "其他公开资料"
        state = (health.get(code) or {}).get("health_status") if isinstance(health.get(code), dict) else None
        if code in retired_codes:
            state = "retired"
        sources.append(
            {
                "code": code,
                "name": name,
                "fresh_to": value,
                "state": {
                    "healthy": "active",
                    "archived_static_ok": "archived",
                    "empty_or_uncollected": "empty",
                    "retired": "retired",
                }.get(state, "unknown"),
            }
        )
    slots = payload.get("phase2b_slot_empty") or payload.get("slot_empty") or []
    if isinstance(slots, dict):
        slots = [{"code": key} for key in slots]
    missing = []
    for slot in slots:
        code = (
            slot
            if isinstance(slot, str)
            else (slot.get("code") or slot.get("source_id") or slot.get("slot"))
            if isinstance(slot, dict)
            else None
        )
        if code:
            missing.append(
                {
                    "code": code,
                    "name": SOURCE_NAMES.get(code, "暂未覆盖的来源"),
                    "note": "当前暂未接入，相关问题可能缺少依据。",
                }
            )
    return sources, missing, {k: v for k, v in fresh.items() if isinstance(v, str)}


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
                anchor = value.get("version_id")
                version_id = anchor if isinstance(anchor, str) else None
                key = (url, published, version_id)
                if key not in seen:
                    seen.add(key)
                    sources.append({
                        "name": name, "title": title, "published_at": published, "url": url,
                        **({"version_id": version_id} if version_id else {}),
                    })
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
