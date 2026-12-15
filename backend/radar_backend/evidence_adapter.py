"""Adapters for observed MCP v3 envelopes and v1-preview cards.

An inspected original is an evidence fragment, never an upstream event card or
an implicitly verified claim. Raw fields and multi-version citations are kept.
"""

from __future__ import annotations

import copy
import hashlib
import json

from .card_contract import CARD_V13, CARD_VERSIONS, key_facts, source_excerpt


def envelope(payload: dict) -> dict:
    nested = payload.get("ontology_envelope")
    return nested if isinstance(nested, dict) else payload


def coverage(payload: dict) -> dict:
    env = envelope(payload)
    ledger = env.get("coverage_ledger") or payload.get("coverage") or {}
    return {
        "status": env.get("status", "unresolved"),
        "as_of_date": env.get("as_of", env.get("as_of_date")),
        "coverage": ledger,
        "coverage_statement": payload.get("coverage_statement") or env.get("denominator", ""),
        "sources_fresh_to": payload.get("sources_fresh_to") or ledger.get("sources_fresh_to", {}),
        "guardrail_note": env.get("guardrail_notice") or payload.get("guardrail_note"),
        "rank_withheld_reason": env.get("rank_withheld_reason"),
        "source_three_parts": env.get("source_three_parts", {}),
        "is_preview": payload.get("is_preview", False),
        "preview_notice": payload.get("preview_notice"),
        "stale_sources": payload.get("stale_sources", []),
        "slot_empty": payload.get("phase2b_slot_empty", payload.get("slot_empty", [])),
    }


def card_fields(raw: dict, payload: dict) -> dict:
    card = copy.deepcopy(raw)
    env = envelope(payload)
    card["is_preview"] = bool(payload.get("is_preview") or env.get("is_preview") or card.get("is_preview"))
    version = card.get("schema_version")
    if isinstance(version, str) and version in CARD_VERSIONS:
        refs = card.get("citations") or []
        fact = card.get("fact")
        anchor = fact.get("version_id") if isinstance(fact, dict) else None
        current = next(
            (r for r in refs if anchor and r.get("version_id") == anchor),
            None,
        ) or next((r for r in refs if r.get("support_note") == "current_version"), None)
        current = current or (refs[0] if refs else {})
        verification = card.get("verify") or {}
        key_point = card.get("key_point")
        card.update(
            record_kind="upstream_card",
            card_revision=str(card.get("revision", "")),
            evidence_version_id=current.get("version_id"),
            source_name=current.get("proposer") or current.get("source_id") or "未提供来源名称",
            source_tier=current.get("source_tier"),
            summary=key_point if key_point and key_point != "库内暂无" else (
                card.get("summary_zh") or card.get("headline_template", "")
            ),
            support_note=card.get("guardrail_notice", ""),
            as_of_date=card.get("as_of", env.get("as_of")),
            event_date=card.get("event_time"),
            verification_status=verification.get("biocheck_status", "pending"),
            is_preview=card["is_preview"],
        )
        if version == CARD_V13:
            card.setdefault("title", card.get("headline_template"))
        # Even an apparent success code cannot override an explicit publication veto.
        if (
            verification.get("allow_auto_publish") is not True
            or card["is_preview"]
            or verification.get("mode") == "dry_run"
        ):
            card["verification_status"] = "pending"
        if card.get("card_type") == "judgment_card":
            card["result_nature"] = "judgment"
    return card


def inspected_evidence(payload: dict) -> list[dict]:
    """Only the observed evidence_inspect schema is accepted, not arbitrary text."""
    env = envelope(payload)
    if "ontology_envelope" not in payload or env.get("status") not in {"ok", "incomplete_coverage"}:
        return []
    records = []
    for item in payload.get("inspected", []):
        if not isinstance(item, dict):
            continue
        if (
            item.get("found") is not True
            or item.get("parse_gate_blocked") is not False
            or not all(
                isinstance(item.get(k), str) and item[k].strip()
                for k in ("version_id", "source_id", "record_id", "excerpt")
            )
        ):
            continue
        identity = [item["source_id"], item["record_id"], item["version_id"], item["excerpt"]]
        key = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()
        records.append(
            {
                "card_id": "evidence:" + key,
                "record_kind": "evidence_fragment",
                "upstream_card_id": None,
                "card_revision": item["version_id"],
                "evidence_version_id": item["version_id"],
                "result_nature": {"fact": "fact", "judgment": "judgment"}.get(
                    env.get("result_nature"), "clue"
                ),
                "verification_status": "pending",
                "source_name": item["source_id"],
                "source_tier": (env.get("source_three_parts") or {}).get("source_tier"),
                "summary": item["excerpt"],
                "title": item.get("title"),
                "support_note": "版本锚定原件摘录；只支持摘录中的陈述，不代表临床结论或事件卡已核验。",
                "as_of_date": env.get("as_of"),
                "is_preview": bool(payload.get("is_preview") or env.get("is_preview")),
                "citations": [copy.deepcopy(item)],
                "original": copy.deepcopy(item),
                "guardrail_notice": env.get("guardrail_notice"),
            }
        )
    return records


def publication_blocked(card: dict) -> bool:
    return bool(
        card.get("is_preview")
        or card.get("card_type") == "update_notice_card"
        or card.get("parse_gate_blocked")
        or (card.get("verify") or {}).get("allow_auto_publish") is False
        or (card.get("verify") or {}).get("mode") == "dry_run"
    )


def routed_rows(payload):
    """Project only search hits, never routing diagnostics or rollup examples."""
    route = payload.get("route_result")
    hits = route.get("hits") if isinstance(route, dict) else None
    if not isinstance(hits, list):
        return []
    rows = []
    for hit in hits:
        if not isinstance(hit, dict) or hit.get("found") is False:
            continue
        if hit.get("parse_gate_blocked") or hit.get("pdf_body_withheld_by_gate"):
            continue
        text = hit.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        row = {"text": text.strip()}
        for key in ("source", "record_id", "source_id", "version_id"):
            if isinstance(hit.get(key), (str, int)):
                row[key] = hit[key]
        rows.append(row)
    return rows


def source_rows(payload):
    """Read flat scope pages and named evidence_search collections, never rollup examples."""
    groups = [payload]
    groups.extend(v for k, v in payload.items() if isinstance(v, dict) and
                  k not in {"ontology_envelope", "rollup_summary", "route_result", "coverage"})
    return routed_rows(payload) + [
        row for group in groups if isinstance(group.get("items"), list)
        for row in group["items"] if isinstance(row, dict) and row.get("found") is not False
    ]


def row_excerpt(row):
    fields = ("title", "brief_title", "company", "applicant", "sponsor", "date", "action_date",
              "publish_date", "announcement_date", "event_date", "disclosure_date", "pub_date",
              "application_no", "nct_id", "phase", "status", "start_date", "primary_completion_date",
              "completion_date", "enrollment", "conditions", "interventions", "product_name",
              "drug_name", "source_id", "version_id", "record_id", "pdf_body_withheld_by_gate",
              "parse_gate_blocked", "summary", "excerpt", "snippet", "metadata")
    out = {}
    text = row.get("text")
    if isinstance(text, str) and not row.get("parse_gate_blocked") and not row.get("pdf_body_withheld_by_gate"):
        out["text"] = text if len(text) <= 1200 else text[:1200] + "…（节选）"
        if isinstance(row.get("source"), str):
            out["source"] = row["source"][:120]
    for key in fields:
        value = row.get(key)
        if value is None or value == "":
            continue
        if len(json.dumps(value, ensure_ascii=False)) <= 460:
            out[key] = value
        elif key in {"summary", "excerpt", "snippet"} and isinstance(value, str):
            out[key] = value[:420] + "…（节选）"
    return out


def result_excerpt(body, limit=2400):
    """Prefer selected records over routing diagnostics, even for short search results."""
    if "route_result" in body:
        body = {"items": source_rows(body)}
    encoded = json.dumps(body, ensure_ascii=False)
    if len(encoded) <= limit:
        return encoded
    rows = source_rows(body)
    if rows:
        selected = []
        for row in rows[:8]:
            item = row_excerpt(row)
            if item and len(json.dumps([*selected, item], ensure_ascii=False)) < limit - 40:
                selected.append(item)
        if selected:
            return "原始记录节选，非全量：" + json.dumps(selected, ensure_ascii=False)
    lines = ["结构化结果节选，未展示内容不可据此否定。"]
    remaining = limit - len(lines[0])

    def visit(value, path):
        nonlocal remaining
        if remaining < 12:
            return
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for i, child in enumerate(value[:8]):
                visit(child, f"{path}[{i}]")
        elif value is not None and value != "":
            line = f"{path}={value}"
            if len(line) < remaining:
                lines.append(line)
                remaining -= len(line) + 1

    visit(body, "")
    return "\n".join(lines)


def missing_search_records(tool, payload):
    if tool not in {"evidence_search", "scope_slice"}:
        return False
    if tool == "evidence_search" and ("route_result" in payload or "rollup_summary" in payload):
        return not any(row_excerpt(row) for row in source_rows(payload))
    rollup = payload.get("rollup_summary")
    empty = payload.get("total_count") == 0 or (isinstance(rollup, dict) and rollup.get("total_count") == 0)
    return empty and not source_rows(payload)


def structured_evidence(tool: str, arguments: dict, payload: dict) -> list[dict]:
    """Preserve a trusted MCP result as a citation snapshot, not a fabricated event card."""
    if tool not in {"facts_fetch", "facts_aggregate", "scope_slice", "graph_hop", "evidence_search"}:
        return []
    env = envelope(payload)
    if "ontology_envelope" not in payload or env.get("status") not in {"ok", "incomplete_coverage"}:
        return []
    if tool == "facts_fetch" and not any(
        isinstance(item, dict) and item.get("found") is not False for item in payload.get("items", [])
    ):
        return []
    body = {k: v for k, v in payload.items() if k != "ontology_envelope"}
    if not body or missing_search_records(tool, body):
        return []
    identity = json.dumps([tool, arguments, payload], sort_keys=True, ensure_ascii=False)
    key = hashlib.sha256(identity.encode()).hexdigest()
    refs = {}

    def visit(value):
        if isinstance(value, dict):
            version = value.get("version_id")
            if isinstance(version, str) and version:
                refs.setdefault(version, {"version_id": version, "source": value.get("source", {})})
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(body)
    return [
        {
            "card_id": "snapshot:" + key,
            "record_kind": "mcp_result",
            "upstream_card_id": None,
            "card_revision": key,
            "evidence_version_id": next(iter(refs)) if len(refs) == 1 else None,
            "result_nature": {"fact": "fact", "judgment": "judgment"}.get(env.get("result_nature"), "clue"),
            "verification_status": "provided_by_upstream",
            "source_name": "MCP · " + tool,
            "summary": result_excerpt(body),
            "support_note": "MCP 结构化查询结果；陈述范围以本次查询参数、截止日期和覆盖说明为限。",
            "as_of_date": env.get("as_of"),
            "is_preview": bool(payload.get("is_preview") or env.get("is_preview")),
            "guardrail_notice": env.get("guardrail_notice"),
            "citations": list(refs.values()),
            "tool": tool,
            "arguments": copy.deepcopy(arguments),
            "raw_result": copy.deepcopy(payload),
        }
    ]


def writing_material(card: dict) -> dict:
    # The full snapshot stays in PostgreSQL. Avoid sending duplicate raw JSON to the model.
    # Opinions are rendered separately; do not let a fact card's attached opinions become prose facts.
    return {
        k: v
        for k, v in card.items()
        if k not in {"raw_result", "verification_receipt", "commentary", "commentary_stats"}
    }


def brief_writing_material(card: dict) -> dict:
    """Project a short writing excerpt without modifying the full citation snapshot."""
    fields = (
        "card_id", "record_kind", "result_nature", "verification_status", "title", "source_name",
        "event_date", "as_of_date", "evidence_version_id", "support_note", "guardrail_notice",
    )
    material = {name: card[name] for name in fields if card.get(name)}
    if card.get("schema_version") == CARD_V13:
        fact = card.get("fact") or {}
        point = card.get("key_point")
        fact_point = fact.get("key_point")
        points = [value for value in (point, fact_point) if value and value != "库内暂无"]
        material["excerpt"] = (points[0] if points else card.get("summary") or "")[:2400]
        if len(points) == 2 and points[1] != points[0]:
            material["fact_key_point"] = points[1][:2400]
        if card.get("summary_zh") and card["summary_zh"] != material["excerpt"]:
            material["source_summary"] = card["summary_zh"][:800]
        for key in ("entities", "key_point_provenance"):
            if card.get(key):
                material[key] = card[key]
        facts = key_facts(card)
        if facts:
            material["key_facts"] = facts
        excerpt = source_excerpt(card)
        if excerpt:
            material["source_excerpt"] = excerpt
        deal = (card.get("mining") or {}).get("deal_amount")
        if deal and deal.get("status") != "库内暂无":
            material["deal_amount"] = deal
        return material
    raw = card.get("raw_result")
    items = raw.get("items") if isinstance(raw, dict) else None
    if isinstance(items, list) and items:
        records, remaining = [], 2400
        for item in items[:4]:
            size = len(json.dumps(item, ensure_ascii=False))
            if size <= remaining:
                records.append(item)
                remaining -= size
        if records:
            material["records"] = records
            material["records_shown"] = len(records)
            material["records_returned"] = len(items)
            for name in ("total_count", "remaining_count", "truncated"):
                if name in raw:
                    material[name] = raw[name]
            return material

    original = card.get("original")
    excerpt = original.get("excerpt") if isinstance(original, dict) else None
    summary = excerpt or card.get("summary") or ""
    if not isinstance(summary, str):
        summary = json.dumps(summary, ensure_ascii=False)
    material["excerpt"] = summary[:2400]
    if len(summary) > 2400:
        material["excerpt_truncated"] = True
    return material
