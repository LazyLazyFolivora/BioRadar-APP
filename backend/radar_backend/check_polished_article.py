#!/usr/bin/env python3
"""
BioRadar-APP 首页润色稿一致性自查脚本（纯 Python 标准库，零外部依赖）。

学生开发包 V2，作为模块导入。非空及空对象的 comparison 都排除。

核查维度（全部 PASS 方可发布）：
  - title_ok:             标题长度 18–34 字符
  - body_len_ok:          正文去空格 220–420 字，2–3 段
  - drug_org_ok:          药名/研发代号/英文专名回源原卡，拦截未授权自造译名
  - number_ok:            全部数字/百分比/剂量/样本量/批号回源原卡（防四舍五入与编造）
  - denominator_scope_ok: 数字分母与口径快检（计划入组 vs 实际入组、预印本、拟纳入公示）
  - date_ok:              全部具体日期回源原卡 + 零相对时间词（今日/目前/近日/当前等）
  - clean_body_ok:        零内嵌角标/来源标签（[1]、[事实]、[算法]、[联网生成]、L1-L5 等）
  - no_conflict_ok:       零「与原件不一致」冲突联网内容混入正文
  - traceable_ok:         paragraph_trace 覆盖每段且全部 evidence_ids 合法存在
"""

import re

FORBIDDEN_RELATIVE_TIME = [
    "今日",
    "今天",
    "目前",
    "近日",
    "昨天",
    "昨日",
    "日前",
    "近期",
    "刚刚",
    "现阶段",
    "当前",
    "本周",
    "上周",
    "下周",
    "本月",
    "上月",
    "下月",
    "今年以来",
]

FORBIDDEN_TAG_PATTERNS = [
    r"\[\d+\]",
    r"【\d+】",
    r"\[(?:事实|算法|联网生成|模型译名|原件|解读|背景|线索|核验|图谱中文名|待核)[^\]]*\]",
    r"【(?:事实|算法|联网生成|模型译名|原件|解读|背景|线索|核验|图谱中文名|待核)[^】]*】",
    r"[（(]\s*(?:来源|出处|引文|依据|见\s*L[1-5]|L[1-5])[^）)]*[）)]",
    r"(?:^|[\s（(\[，。、；：])L[1-5](?:$|[\s）)\]，。、；：])",
    r"(?:^|[\s（(\[，。、；：])[NPMGWR]\d{1,2}(?:$|[\s）)\]，。、；：])",
    r"(?:原卡|本卡|该卡|该卡片|BioCheck|联网生成)",
]

ALLOWED_UNIVERSAL_CODES = {
    "FDA",
    "NMPA",
    "CDE",
    "EMA",
    "PMDA",
    "USP",
    "ADC",
    "ORR",
    "PFS",
    "OS",
    "AE",
    "AEs",
    "SAE",
    "Hb",
    "HbA1c",
    "GI",
    "PD-1",
    "PD-L1",
    "GLP-1",
    "CAR-T",
    "AAV",
    "VLP",
    "IC50",
    "EC50",
    "Q2W",
    "QW",
    "QD",
    "BID",
    "cGMP",
    "Phase",
    "IIb",
    "Ia",
    "Ib",
    "IIa",
    "III",
    "II",
    "I",
    "USD",
    "RMB",
    "nM",
    "uM",
    "mg",
    "mL",
    "dL",
    "dl",
    "mmol",
    "ABR",
    "nHL",
    "CBT",
    "UDS",
    "CI",
    "mFAS",
    "ITT",
    "FFP",
    "SLE",
    "OSA",
    "FAERS",
    "ILD",
    "BTD",
    "HIV-1",
    "IDH",
    "FAK",
    "ERK",
    "IPP",
    "FCM",
    "MBM",
}

UNVERIFIED_TRANSLATION_TRAPS = [
    "默沙东",
    "艾伯维",
    "盛迪亚",
    "维生素K1",
    "安立生坦",
    "帕博利珠单抗",
    "仑伐替尼",
    "纳曲酮",
    "丁丙诺啡",
    "雷珠单抗",
    "诺适得",
    "自然·医学",
    "透明质酸酶",
]


def build_safe_card_payload(card: dict, columns_map: dict | None = None):
    """
    将底座原始五层精品卡清洗为可送入 DeepSeek 的安全输入，同时返回：
      - payload:            已剔除「与原件不一致」冲突项的五层 JSON
      - evidence_map:       合法 evidence_id -> 原卡内容映射
      - excluded_conflicts: 被剔除的冲突联网条目（仅供「查看证据」置顶展示）
    """
    columns_map = columns_map or {
        "regulatory": "监管",
        "clinical": "临床",
        "research": "科研",
        "pharmacy": "药学",
        "industry": "产业",
        "frontline": "一线",
    }
    w = card.get("web") or card.get("internet_context") or {}
    evidence_map = {}

    l1_obj = {
        "id": "L1",
        "display_title": card.get("display_title") or card.get("title") or "",
        "raw_title": card.get("title") or "",
        "old_title": card.get("old") or "",
        "group_badge": card.get("group_badge"),
        "first_group_names": card.get("first_group_names") or [],
        "summary": card.get("summary") or "",
        "names": [
            {"origin": n.get("origin"), "kind": n.get("kind"), "zh": n.get("zh"), "raw": n.get("raw")}
            for n in (card.get("names") or [])
        ],
    }
    evidence_map["L1"] = f"L1：{l1_obj['display_title']}"

    l2_numbers = []
    for i, num in enumerate(card.get("numbers") or [], 1):
        eid = f"N{i}"
        txt = num.get("text") if isinstance(num, dict) else str(num)
        lbl = num.get("label", "") if isinstance(num, dict) else ""
        l2_numbers.append({"id": eid, "label": lbl, "text": txt or ""})
        evidence_map[eid] = f"L2（{lbl}）：{txt}"

    l3_points = []
    for i, pt in enumerate(card.get("points") or card.get("look_points") or [], 1):
        eid = f"P{i}"
        txt = pt.get("text") if isinstance(pt, dict) else str(pt)
        tp = pt.get("type", "") if isinstance(pt, dict) else ""
        l3_points.append({"id": eid, "source": "原件", "type": tp, "text": txt or ""})
        evidence_map[eid] = f"L3（{tp}）：{txt}"

    l4_mined = []
    for i, m in enumerate(card.get("mined") or [], 1):
        eid = f"M{i}"
        l4_mined.append(
            {"id": eid, "source": "算法", "detector": m.get("detector", ""), "text": m.get("text", "")}
        )
        evidence_map[eid] = f"L4 算法：{m.get('text', '')}"

    l4_graph = []
    for i, g in enumerate(card.get("graph") or [], 1):
        eid = f"G{i}"
        l4_graph.append(
            {
                "id": eid,
                "name": g.get("name"),
                "stage": g.get("stage"),
                "basis": g.get("basis"),
                "targets": g.get("targets") or [],
                "peers": g.get("peers"),
                "active": g.get("active"),
            }
        )
        evidence_map[eid] = f"L4 图谱：{g.get('name')}（最高阶段 {g.get('stage')}）"

    l5_web_safe, excluded_conflicts = [], []
    w_idx = 0
    for bucket in ("points", "background"):
        for item in w.get(bucket) or []:
            if item.get("comparison") is not None:
                excluded_conflicts.append(
                    {
                        "bucket": bucket,
                        "type": item.get("type", ""),
                        "text": item.get("text", ""),
                        "comparison": item.get("comparison"),
                    }
                )
                continue
            w_idx += 1
            eid = f"W{w_idx}"
            verified = item.get("origin_status") == "verified" and bool(item.get("evidence"))
            tier = "联网生成·有出处" if verified else "联网生成·出处未核实"
            l5_web_safe.append(
                {
                    "id": eid,
                    "bucket": bucket,
                    "type": item.get("type", ""),
                    "tier": tier,
                    "text": item.get("text", ""),
                }
            )
            evidence_map[eid] = f"L5 {tier}：{item.get('text', '')}"

    l5_readers = []
    for i, (role, txt) in enumerate((w.get("readers") or card.get("readers") or {}).items(), 1):
        eid = f"R{i}"
        l5_readers.append({"id": eid, "role": role, "text": txt})
        evidence_map[eid] = f"L5 读者关注（{role}）：{txt}"

    payload = {
        "meta": {
            "seq": card.get("seq"),
            "column_zh": columns_map.get(card.get("column", ""), card.get("column", "")),
            "subtag": card.get("subtag") or "",
            "card_type": card.get("type") or "",
            "verify_label": card.get("label") or "",
            "date": card.get("date") or "",
            "publisher": card.get("publisher") or "",
            "preprint": bool(card.get("preprint")),
            "protected_no_abstract": bool(card.get("protected")),
            "excluded_conflict_count": len(excluded_conflicts),
        },
        "L1_fact_title_and_names": l1_obj,
        "L2_numbers": l2_numbers,
        "L3_original_points": l3_points,
        "L4_mining_and_graph": {"mined": l4_mined, "graph": l4_graph},
        "L5_web_safe": l5_web_safe,
        "L5_readers": l5_readers,
        "valid_evidence_ids": list(evidence_map.keys()),
    }
    return payload, evidence_map, excluded_conflicts


def _source_corpus(payload: dict) -> str:
    m = payload["meta"]
    chunks = [m["column_zh"], m["subtag"], m["verify_label"], m["date"], m["publisher"]]
    l1 = payload["L1_fact_title_and_names"]
    chunks.extend(
        [l1["display_title"], l1["raw_title"], l1["old_title"], l1["summary"], l1.get("group_badge") or ""]
    )
    chunks.extend(l1.get("first_group_names") or [])
    for n in l1.get("names") or []:
        chunks.extend([n.get("zh") or "", n.get("raw") or ""])
    for x in payload["L2_numbers"]:
        chunks.extend([x["label"], x["text"]])
    for x in payload["L3_original_points"]:
        chunks.append(x["text"])
    for x in payload["L4_mining_and_graph"]["mined"]:
        chunks.append(x["text"])
    for x in payload["L4_mining_and_graph"]["graph"]:
        chunks.extend(
            [
                str(x.get("name") or ""),
                str(x.get("stage") or ""),
                str(x.get("peers") or ""),
                str(x.get("active") or ""),
            ]
        )
        chunks.extend(x.get("targets") or [])
    for x in payload["L5_web_safe"]:
        chunks.append(x["text"])
    for x in payload["L5_readers"]:
        chunks.extend([x["role"], x["text"]])
    return "\n".join(c for c in chunks if c)


def _extract_numbers(text: str) -> set[str]:
    cleaned = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    nums = set()
    for pat in (
        r"(?<![A-Za-z0-9._-])(\d+(?:\.\d+)?)(?![A-Za-z0-9._-])",
        r"(?<![A-Za-z0-9._-])(\d+(?:\.\d+)?)(?=[%‰℃]|(?:人|例|名|岁|周|天|日|月|年|个|批|起|组|级|倍|国|家|种|项|次|小时|工作日|万|亿|mg|mL|ml|g/dL|g/dl|nM|mmol|dB|±))",
        r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)(?=[/–—\-±×~])",
        r"(?<=[/–—\-±×~])(\d+(?:\.\d+)?)(?![A-Za-z0-9.])",
    ):
        for m in re.finditer(pat, cleaned):
            nums.add(m.group(1))
    return nums


def _extract_dates(text: str) -> set[str]:
    dates = set()
    for m in re.finditer(r"(20\d{2})\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})\s*日?", text):
        dates.add(f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}")
    for m in re.finditer(r"(20\d{2})\s*年\s*(\d{1,2})\s*月(?!\s*\d{1,2}\s*日)", text):
        dates.add(f"{int(m.group(1)):04d}-{int(m.group(2)):02d}")
    months = {
        "jan": 1,
        "feb": 2,
        "mar": 3,
        "apr": 4,
        "may": 5,
        "jun": 6,
        "jul": 7,
        "aug": 8,
        "sep": 9,
        "oct": 10,
        "nov": 11,
        "dec": 12,
    }
    for m in re.finditer(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.?\s+(\d{1,2}),?\s+(20\d{2})\b", text, re.I
    ):
        dates.add(f"{int(m.group(3)):04d}-{months[m.group(1).lower()]:02d}-{int(m.group(2)):02d}")
    for m in re.finditer(
        r"\b(\d{2})(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)(20\d{2})\b", text, re.I
    ):
        dates.add(f"{int(m.group(3)):04d}-{months[m.group(2).lower()]:02d}-{int(m.group(1)):02d}")
    return dates


def audit_article(card: dict, draft: dict) -> dict:
    """对单篇润色稿执行全维度确定性一致性自查。"""
    payload, evidence_map, excluded_conflicts = build_safe_card_payload(card)
    source_corpus = _source_corpus(payload)
    source_lower = source_corpus.lower()

    title = (draft.get("polished_title") or "").strip()
    paragraphs = [p.strip() for p in (draft.get("paragraphs") or []) if isinstance(p, str) and p.strip()]
    body = "\n".join(paragraphs)
    body_nospace = re.sub(r"\s+", "", body)
    full_text = title + "\n" + body
    issues = []

    # 1. 长度
    title_len, body_len = len(title), len(body_nospace)
    title_ok = 18 <= title_len <= 34
    if not title_ok:
        issues.append(f"title_len={title_len} 不在 18-34 字符区间")
    body_len_ok = 220 <= body_len <= 420 and 2 <= len(paragraphs) <= 3
    if not (220 <= body_len <= 420):
        issues.append(f"body_len={body_len} 不在 220-420 字区间")
    if not (2 <= len(paragraphs) <= 3):
        issues.append(f"paragraph_count={len(paragraphs)} 应为 2-3 段")

    # 2. 纯净正文（零标签/角标）
    clean_issues = []
    for pat in FORBIDDEN_TAG_PATTERNS:
        for m in re.finditer(pat, full_text):
            if m.group(0).strip() and m.group(0).strip() in source_corpus:
                continue
            clean_issues.append(f"禁用标签/角标: `{m.group(0)}`")
            break
    clean_body_ok = not clean_issues
    issues.extend(clean_issues)

    # 3. 日期回源 + 零相对时间词（注意排除“发现阶段”误命中“现阶段”）
    date_issues = []
    for w in FORBIDDEN_RELATIVE_TIME:
        if w == "现阶段":
            if re.search(r"(?<!发)现阶段", full_text):
                date_issues.append(f"禁用相对时间词: `{w}`")
        elif w in full_text:
            date_issues.append(f"禁用相对时间词: `{w}`")
    src_dates = _extract_dates(source_corpus)
    src_dates_exp = set(src_dates)
    src_md = set()
    for d in src_dates:
        if len(d) == 10:
            src_dates_exp.update([d[:7], d[:4]])
            src_md.add(d[5:])
        elif len(d) == 7:
            src_dates_exp.add(d[:4])
    for ym in re.finditer(r"(?<![0-9])(20\d{2})(?![0-9])", source_corpus):
        src_dates_exp.add(ym.group(1))
    for d in sorted(_extract_dates(full_text)):
        if d not in src_dates_exp:
            date_issues.append(f"未授权日期: `{d}`")
    for ym in re.finditer(r"(?<![0-9])(20\d{2})\s*年", full_text):
        if ym.group(1) not in src_dates_exp:
            date_issues.append(f"未授权年份: `{ym.group(1)}年`")
    for md in re.finditer(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日", full_text):
        mmdd = f"{int(md.group(1)):02d}-{int(md.group(2)):02d}"
        if mmdd not in src_md:
            date_issues.append(f"未授权月日: `{md.group(0)}`")
    date_ok = not date_issues
    issues.extend(date_issues)

    # 4. 数字回源（先剥离日期，防止日期数字掩盖编造的样本量/周期！）
    num_issues = []
    date_strip_pat = (
        r"20\d{2}\s*[-年/.]\s*\d{1,2}(?:\s*[-月/.]\s*\d{1,2}\s*日?)?|20\d{2}\s*年|\d{1,2}\s*月\s*\d{1,2}\s*日"
    )
    src_no_dates = re.sub(date_strip_pat, " ", source_corpus)
    src_nums = _extract_numbers(src_no_dates)
    if "13 million" in source_lower or "1300万" in source_corpus:
        src_nums.update(["13", "1300"])
    if "2,130万" in source_corpus or "2130万" in source_corpus:
        src_nums.add("2130")
    for rom, dig in (
        (r"\bIII\s*期|\bphase\s*3\b|三期", "3"),
        (r"\bII\s*期|\bphase\s*2\b|二期", "2"),
        (r"\bI\s*期|\bphase\s*1\b|一期", "1"),
    ):
        if re.search(rom, source_corpus, re.I):
            src_nums.add(dig)
    draft_no_dates = re.sub(date_strip_pat, " ", full_text)
    src_nocomma = re.sub(r"(?<=\d),(?=\d{3}\b)", "", src_no_dates)
    for n in sorted(_extract_numbers(draft_no_dates)):
        if n in src_nums or re.search(rf"(?<![0-9.]){re.escape(n)}(?![0-9.])", src_nocomma):
            continue
        num_issues.append(f"未在原卡出现的数字: `{n}`")
    number_ok = not num_issues
    issues.extend(num_issues)

    # 5. 药名/代码/英文专名/未授权译名核查（用 ASCII 边界，避免中文字符导致 \b 失效！）
    code_issues = []
    for m in re.finditer(
        r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9\-+/]*\d[A-Za-z0-9\-+/]*(?![A-Za-z0-9])", full_text
    ):
        tok = m.group(0)
        if (
            tok in ALLOWED_UNIVERSAL_CODES
            or tok.lower() in source_lower
            or tok.replace("™", "").replace("®", "").lower() in source_lower
        ):
            continue
        code_issues.append(f"未在原卡出现的代码/英文专名: `{tok}`")
    # Also verify all Latin drug/org words (len >= 4) against source_lower (catches Ambrisentan->Bosentan, AbbVie->Pfizer, etc.)
    allowed_latin_lower = {u.lower() for u in ALLOWED_UNIVERSAL_CODES} | {
        "phase",
        "true",
        "false",
        "versus",
        "cell",
        "cells",
        "mice",
        "mouse",
        "oral",
        "trial",
        "study",
        "with",
        "from",
        "into",
        "over",
        "that",
        "this",
        "high",
    }
    for m in re.finditer(r"(?<![A-Za-z])[A-Za-z]{4,}(?![A-Za-z])", full_text):
        w_lat = m.group(0)
        wl = w_lat.lower()
        if wl in allowed_latin_lower or wl in source_lower:
            continue
        code_issues.append(f"未在原卡出现的英文药名/企业/专名: `{w_lat}`")
    for zh in UNVERIFIED_TRANSLATION_TRAPS:
        if zh in full_text and zh not in source_corpus:
            code_issues.append(f"未授权中文译名/机制词: `{zh}`")
    drug_org_ok = not code_issues
    issues.extend(code_issues)

    # 6. 分母与口径确定性快检 + 证据层级
    denom_issues = []
    if "计划入组" in source_corpus and "实际入组" not in source_corpus:
        if "实际入组" in full_text or "已入组" in full_text:
            denom_issues.append("口径混淆：原卡为「计划入组」，正文误写为「实际入组/已入组」")
        for m in re.finditer(r"计划入组\s*(\d+)\s*人", source_corpus):
            num = m.group(1)
            if num in body and not re.search(
                rf"(?:计划|拟|预计)[^。；，\n]{{0,8}}{num}\s*(?:人|例|名)", body
            ):
                denom_issues.append(f"口径缺失：计划入组 {num} 人需在正文保留「计划/拟入组」口径")
    if "实际入组" in source_corpus and "计划入组" not in source_corpus and "计划入组" in full_text:
        denom_issues.append("口径混淆：原卡为「实际入组」，正文出现「计划入组」")
    if payload["meta"]["preprint"]:
        if "预印本" not in full_text or not any(
            k in full_text for k in ("未经同行评议", "未经过同行评议", "尚未经同行评议")
        ):
            denom_issues.append("证据层级缺失：预印本须注明「预印本」及「未经同行评议」")
    if "拟纳入（公示中）" in source_corpus:
        if "拟纳入" not in full_text or "公示" not in full_text:
            denom_issues.append("证据层级缺失：CDE 拟纳入公示须保留「拟纳入」与「公示」状态")
        if re.search(r"已(?:正式)?(?:纳入|获得)(?:突破性治疗|优先审评)", full_text) and not re.search(
            r"(?:尚不等同|不等同|不能据此|并非)[^。]{0,12}已(?:正式)?(?:纳入|获得)", full_text
        ):
            denom_issues.append("证据层级越界：CDE 拟纳入公示阶段不可写成已正式纳入/获得")
    denominator_scope_ok = not denom_issues
    issues.extend(denom_issues)

    # 7. 冲突联网零泄露（检查整句前缀及冲突独有子句）
    conflict_issues = []
    for cf in excluded_conflicts:
        c_txt = (cf.get("text") or "").strip()
        if not c_txt:
            continue
        if len(c_txt) >= 10 and c_txt[:16] in full_text:
            conflict_issues.append(f"冲突联网内容泄露至正文: `{c_txt[:40]}`")
            continue
        for clause in re.split(r"[，。；：、\n]+", c_txt):
            cl = clause.strip()
            if len(cl) >= 10 and cl not in source_corpus and cl in full_text:
                conflict_issues.append(f"冲突联网子句泄露至正文: `{cl}`")
                break
    no_conflict_ok = not conflict_issues
    issues.extend(conflict_issues)

    # 8. 段落溯源完整性
    trace_issues = []
    trace = draft.get("paragraph_trace") or []
    valid_ids = set(evidence_map.keys())
    if len(trace) != len(paragraphs):
        trace_issues.append(f"paragraph_trace 条数({len(trace)}) != 正文段落数({len(paragraphs)})")
    else:
        for idx, tr in enumerate(trace, 1):
            eids = tr.get("evidence_ids") or []
            if not eids:
                trace_issues.append(f"第{idx}段缺少 evidence_ids")
            bad = [e for e in eids if e not in valid_ids]
            if bad:
                trace_issues.append(f"第{idx}段存在非法 evidence_ids: {bad}")
            if not (tr.get("basis_summary") or "").strip():
                trace_issues.append(f"第{idx}段缺少 basis_summary")
    traceable_ok = not trace_issues
    issues.extend(trace_issues)

    verdict = (
        "PASS"
        if all(
            [
                title_ok,
                body_len_ok,
                drug_org_ok,
                number_ok,
                denominator_scope_ok,
                date_ok,
                clean_body_ok,
                no_conflict_ok,
                traceable_ok,
            ]
        )
        else "DIFF"
    )

    return {
        "seq": card.get("seq"),
        "polished_title": title,
        "title_chars": title_len,
        "body_chars": body_len,
        "paragraph_count": len(paragraphs),
        "title_ok": "PASS" if title_ok else "DIFF",
        "body_len_ok": "PASS" if body_len_ok else "DIFF",
        "drug_org_ok": "PASS" if drug_org_ok else "DIFF",
        "number_ok": "PASS" if number_ok else "DIFF",
        "denominator_scope_ok": "PASS" if denominator_scope_ok else "DIFF",
        "date_ok": "PASS" if date_ok else "DIFF",
        "clean_body_ok": "PASS" if clean_body_ok else "DIFF",
        "no_conflict_ok": "PASS" if no_conflict_ok else "DIFF",
        "traceable_ok": "PASS" if traceable_ok else "DIFF",
        "excluded_conflicts": len(excluded_conflicts),
        "verdict": verdict,
        "issues": issues,
    }
