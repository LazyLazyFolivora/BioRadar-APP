#!/usr/bin/env python3
"""
BioRadar APP Mock v1.1 自测脚本（零依赖，只用标准库）。

用法：
    python selftest.py
可选环境变量：
    MOCK_PORT   指定 v1.1 mock 用的端口（不设则 8787，被占用时自动换一个空闲端口）
    OLD_MOCK    v1.0 原件路径（做兼容性核对用，默认桌面上的原件；找不到就跳过这一步）

做的事（v1.2 起另加标签、评议、线索卡、N10、N11 的断言，见“v1.2 增补”各节）：
  1. 在子进程里起 mock_server.py，逐个请求 v1.0 的 14 个接口和 v1.1 的 9 个新接口并断言；
  2. 检查文稿里每个引用的 version_id / media_sha256 都能调通 v1.0 的溯源和媒体接口；
  3. 检查已读、订阅、反馈会真的改状态，以及各种 404；
  4. 在另一个端口起 v1.0 原件，对同一批 v1.0 请求各取一次，递归比较：v1.0 出现过的键在 v1.1 里必须还在、类型不变。
最后打印通过、失败条数；有失败时退出码为 1。
"""

import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_MOCK = os.path.join(HERE, "mock_server.py")
OLD_MOCK = os.environ.get(
    "OLD_MOCK",
    r"C:\Users\Administrator\Desktop\BioRadar-APP接口契约与Mock服务-v1.0\mock_server.py",
)
M = "/api/v1/mobile/"

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

PASS = 0
FAIL = 0
FAILURES = []


def check(cond, name, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        FAILURES.append(name)
        print(f"  [失败] {name} {detail}")
    return cond


def section(title):
    print(f"\n== {title} ==")


def port_free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def pick_port(preferred):
    if port_free(preferred):
        return preferred
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(script, port):
    env = dict(os.environ, MOCK_PORT=str(port), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([sys.executable, script, str(port)] if "BioRadar-APP接口契约与Mock服务-v1.0" in script else [sys.executable, script],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=os.path.dirname(script))
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            OPENER.open(base + "/health", timeout=1).read()
            return proc, base
        except Exception:
            if proc.poll() is not None:
                break
            time.sleep(0.15)
    proc.kill()
    raise RuntimeError(f"服务没起来：{script}（端口 {port}）")


class Client:
    def __init__(self, base):
        self.base = base

    def raw(self, method, path, body=None):
        url = self.base + urllib.parse.quote(path, safe="/:?=&,%")
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with OPENER.open(req, timeout=10) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def get(self, path):
        st, h, b = self.raw("GET", path)
        return st, h, b, _json(b)

    def post(self, path, body):
        st, h, b = self.raw("POST", path, body)
        return st, h, b, _json(b)


def _json(b):
    try:
        return json.loads(b.decode("utf-8"))
    except Exception:
        return None


ENV_KEYS = ["code", "status", "message", "contract_version", "coverage_statement", "data"]


def env_ok(name, resp, status=200, expect_status="normal", code0=True):
    st, h, b, j = resp
    ok = check(st == status, f"{name}: HTTP {status}", f"实际 {st}")
    if not check(isinstance(j, dict), f"{name}: 返回是 JSON 对象"):
        return None
    check(all(k in j for k in ENV_KEYS), f"{name}: 信封字段齐全", str([k for k in ENV_KEYS if k not in j]))
    check(j.get("contract_version") == "v1.1", f"{name}: contract_version == v1.1")
    check(j.get("mock") is True, f"{name}: mock == true")
    check(isinstance(j.get("sources_fresh_to"), dict) and j["sources_fresh_to"], f"{name}: sources_fresh_to 是非空字典")
    if code0:
        check(j.get("code") == 0, f"{name}: code == 0")
    if expect_status:
        check(j.get("status") == expect_status, f"{name}: status == {expect_status}", f"实际 {j.get('status')}")
    return j


BLOCK_TYPES = {"heading", "paragraph", "bullet_list", "stat_row", "figure", "table", "callout", "coverage_note", "judgment_box"}
BLOCK_TYPES_V12 = {"expert_commentary", "lead_notice"}
DOC_KEYS = ["doc_id", "doc_type", "kind", "title", "lead", "cover_media_sha256", "published_at", "updated_at", "revision",
            "topic_ids", "tags", "object_refs", "nature_label", "verify", "confidence_parts", "blocks", "citations",
            "judgment", "corrections", "based_on", "exportable_formats", "my_mark"]
JUDGMENT_KEYS = ["judgment_id", "claim", "alternatives", "falsifiers", "review_by", "state", "state_history", "event_key"]
SEEN = {"cp_parts": {}, "block_types": set(), "natures": set(), "support_levels": set(), "cp_states": set(), "stated_plan_note": False}


def check_doc(c, doc, label, is_report):
    check(all(k in doc for k in DOC_KEYS), f"{label}: 文稿字段齐全", str([k for k in DOC_KEYS if k not in doc]))
    check(doc["doc_type"] == ("report" if is_report else "article"), f"{label}: doc_type 正确")
    check(isinstance(doc["verify"], dict) and all(k in doc["verify"] for k in ("status", "checked_at", "checked_sentences", "unsupported_sentences")),
          f"{label}: verify 结构")
    check(isinstance(doc["based_on"], dict) and "cards" in doc["based_on"] and "originals" in doc["based_on"], f"{label}: based_on 结构")
    check(len(doc["confidence_parts"]) > 0 and all({"part", "label", "state", "text"} <= set(p) for p in doc["confidence_parts"]),
          f"{label}: confidence_parts 有内容且结构对")
    for p in doc["confidence_parts"]:
        SEEN["cp_states"].add(p["state"])
        SEEN["cp_parts"].setdefault(p["part"], set()).add(doc["doc_id"])
    check(doc["verify"].get("allow_auto_publish") is True and doc["verify"].get("mode"), f"{label}: verify 有 allow_auto_publish 和 mode")
    cids = {ct["id"] for ct in doc["citations"]}
    # v1.2：线索卡可以没有任何官方引用（社媒独有的消息，还没有官方来源）
    check(len(cids) == len(doc["citations"]) and (len(cids) > 0 or doc.get("card_kind") == "lead"), f"{label}: 引用 id 唯一且非空")
    bids = [b["block_id"] for b in doc["blocks"]]
    check(len(set(bids)) == len(bids) and all(bids), f"{label}: block_id 唯一")
    for ct in doc["citations"]:
        for k in ("id", "label", "tier", "source_tier", "version_id", "media_sha256", "card_id", "support_level", "support_note"):
            if k not in ct:
                check(False, f"{label}: 引用 {ct.get('id')} 缺字段 {k}")
        SEEN["support_levels"].add(ct["support_level"])
        if ct["support_level"] == "stated_plan" and ct.get("support_note"):
            SEEN["stated_plan_note"] = True
        if ct["support_level"] != "stated_done":
            check(bool(ct.get("support_note")), f"{label}: 引用 {ct['id']} 不是 stated_done 时带 support_note")
        # 角标要能调通溯源
        st, h, b, j = c.get(M + "provenance/" + ct["version_id"])
        check(st == 200 and j and j["data"].get("version_id") == ct["version_id"], f"{label}: 引用 {ct['id']} 溯源 {ct['version_id']} 返回 200 且就是它")
        if ct["media_sha256"]:
            st, h, b = c.raw("GET", M + "media/" + ct["media_sha256"])
            check(st == 200, f"{label}: 引用 {ct['id']} 媒体 {ct['media_sha256']} 返回 200")

    def cid_ok(ids, where):
        for i in ids:
            check(i in cids, f"{label}: {where} 引用 {i} 存在于 citations")

    for blk in doc["blocks"]:
        SEEN["block_types"].add(blk["type"])
        check(blk["type"] in BLOCK_TYPES | BLOCK_TYPES_V12, f"{label}: 块类型 {blk['type']} 已知")
        t = blk["type"]
        if t == "paragraph":
            SEEN["natures"].add(blk["nature"])
            cid_ok(blk["citation_ids"], blk["block_id"])
        elif t == "bullet_list":
            for it in blk["items"]:
                SEEN["natures"].add(it["nature"])
                cid_ok(it["citation_ids"], blk["block_id"])
        elif t == "stat_row":
            for it in blk["items"]:
                check({"label", "value", "unit", "subtext", "citation_ids"} <= set(it), f"{label}: stat_row 字段")
                cid_ok(it["citation_ids"], blk["block_id"])
        elif t == "figure":
            cid_ok([blk["citation_id"]], blk["block_id"])
            st, h, b = c.raw("GET", M + "media/" + blk["media_sha256"])
            check(st == 200 and "svg" in h.get("Content-Type", ""), f"{label}: figure {blk['media_sha256']} 媒体接口 200")
        elif t == "table":
            check(all(len(r) == len(blk["columns"]) for r in blk["rows"]), f"{label}: 表格每行列数一致")
            cid_ok(blk["citation_ids"], blk["block_id"])
        elif t == "judgment_box":
            check(doc["judgment"] is not None and doc["judgment"]["judgment_id"] == blk["judgment_id"], f"{label}: judgment_box 对应顶层 judgment")
        elif t == "heading":
            check(blk["level"] in (1, 2, 3), f"{label}: heading level 1-3")
    if doc["judgment"]:
        check(all(k in doc["judgment"] for k in JUDGMENT_KEYS), f"{label}: judgment 字段齐全")
    for co in doc["corrections"]:
        check({"revision", "at", "type", "summary", "before", "after", "reason"} <= set(co), f"{label}: corrections 字段")


# ---------------------------------------------------------------------------
def run_v11_tests(c):
    section("信封与基础")
    j = env_ok("GET /health", c.get("/health"))
    st, h, b = c.raw("GET", "/")
    check(st == 200 and "v1.1" in b.decode("utf-8") and "/api/v1/mobile/feed" in b.decode("utf-8"), "首页说明页是 v1.1 且列出了新接口链接")
    for link in ("objects/search?q=渠道", "articles/art_20261206_001", "reports/rep_js_rank/export?format=docx", "judgments", "notifications", "meta"):
        check(link in b.decode("utf-8"), f"首页含链接 {link}")
    st, h, b = c.raw("OPTIONS", M + "feed")
    check(st == 204 and h.get("Access-Control-Allow-Origin") == "*", "CORS 预检 204 且放行")
    st, h, b, jj = c.get("/no/such/path")
    check(st == 404 and jj and jj["status"] == "unresolved", "未知路径 404 + unresolved")

    section("v1.0 的 14 个接口")
    j = env_ok("1 auth/login", c.post(M + "auth/login", {"username": "leader_demo", "password": "123456"}))
    check(j and j["data"].get("token", "").startswith("mock_bioradar_token_"), "登录返回 token")
    j = env_ok("2 scope/options", c.get(M + "scope/options"))
    check(j and len(j["data"]["space_scopes"]) == 6 and len(j["data"]["monitoring_pools"]) == 3, "视域 6 个、对象池 3 个")

    j = env_ok("3 pulse", c.get(M + "pulse?space_code=320000"))
    sigs = j["data"]["important_signals"] if j else []
    check(len(sigs) == 5, "pulse 5 条重要事件")
    for s in sigs:
        check(all(k in s for k in ("doc_id", "headline", "lead")), f"pulse 事件 {s['rank']} 补了 doc_id/headline/lead")
        st, h, b, aj = c.get(M + "articles/" + s["doc_id"])
        check(st == 200, f"pulse 事件 {s['rank']} 的 doc_id 能进推文详情")
    j2 = env_ok("3 pulse category=reg", c.get(M + "pulse?category=reg"))
    check(j2 and j2["total"] == 1, "pulse 分类筛选仍然生效")
    check(j and all("subscribed" in t for t in j["data"]["pinned_topics"]), "pulse.pinned_topics 带 subscribed")

    j = env_ok("4 topics", c.get(M + "topics"))
    check(j and all("subscribed" in t for t in j["data"]["live_topics"]), "topics.live_topics 每项有 subscribed")
    check(j and all(all(k in r for k in ("doc_type", "kind", "revision", "has_correction")) for r in j["data"]["reports"]), "topics.reports 每项有 doc_type/kind/revision/has_correction")
    check(j and len(j["data"]["reports"]) == 4, "4 篇研报")
    reports = j["data"]["reports"] if j else []
    j2 = env_ok("4 topics?topic_id", c.get(M + "topics?topic_id=topic_alert"))
    check(j2 and j2["total"] == 1, "topics 按专题筛选仍然生效")

    j = env_ok("5 mcp-compile", c.post(M + "topics/mcp-compile", {"prompt": "盯住江苏和上海在做小核酸的企业"}))
    allowed = {"ontology.describe", "entity.resolve", "scope.slice", "facts.fetch", "facts.aggregate", "graph.hop",
               "evidence.search", "evidence.inspect", "verify.run", "action.execute", "recipe.run"}
    tools = j["data"]["mcp_tools"] if j else []
    check(tools and all(t["tool"] in allowed for t in tools), "mcp_tools[].tool 都是新工具名", str([t["tool"] for t in tools]))
    check(tools and all(t["slot"] and t["readable"] and re.search(r"[\u4e00-\u9fff]", t["slot"] + t["readable"]) for t in tools), "slot、readable 是中文可读")
    rid = j["data"]["recipe_id"] if j else "x"

    j = env_ok("6 mcp-create", c.post(M + "topics/mcp-create", {"recipe_id": rid, "topic_name": "自测小核酸专题", "pin_to_home": True}))
    check(j and j["data"].get("effective_status_after_action") == "专题定义已存，尚未开启推送", "mcp-create：effective_status_after_action 原句")
    frid = j["data"].get("first_report_id") if j else None
    check(bool(frid), "mcp-create 返回 first_report_id")
    if frid:
        st, h, b, rj = c.get(M + "reports/" + frid)
        check(st == 200 and rj and rj["data"]["doc_type"] == "report", "first_report_id 能进研报详情")
        if rj:
            check_doc(c, rj["data"], f"新建研报 {frid}", True)
    j = env_ok("4 topics（建后）", c.get(M + "topics"))
    check(j and any(t["label"] == "自测小核酸专题" for t in j["data"]["live_topics"]), "新建专题出现在 live_topics")
    check(j and j["data"]["reports"][0]["report_id"] == frid, "新建研报排在最前")

    # 7 ask
    j = env_ok("7 ask 默认", c.post(M + "ask", {"query": "江苏在 ADC 与小核酸赛道位次如何？"}))
    d = j["data"] if j else {}
    for k in ("facts", "clues", "citations", "followups", "judgments", "answer_blocks", "confidence_parts", "not_covered"):
        check(k in d, f"ask 返回含 {k}")
    check(d.get("not_covered") == [], "普通问题 not_covered 为空")
    check(len(d.get("judgments", [])) >= 1 and all(k in d["judgments"][0] for k in JUDGMENT_KEYS), "ask.judgments 结构")
    cids = {x["id"] for x in d.get("citations", [])}
    for blk in d.get("answer_blocks", []):
        check(blk["type"] in BLOCK_TYPES, "ask.answer_blocks 块类型已知")
        for i in blk.get("citation_ids", []):
            check(i in cids, f"ask.answer_blocks 引用 {i} 存在")
    for ct in d.get("citations", []):
        st, h, b, pj = c.get(M + "provenance/" + ct["version_id"])
        check(st == 200 and pj["data"]["version_id"] == ct["version_id"], f"ask 引用 {ct['version_id']} 溯源 200")
    j = env_ok("7 ask 尼莫", c.post(M + "ask", {"query": "尼莫地平的持有人和生产厂是谁"}))
    check(j and j["data"]["facts"] and j["data"]["judgments"], "ask 尼莫分支有 facts 和 judgments")
    for q, nm in (("医保谈判后这个药多少钱", "医保"), ("这个靶点的中国专利情况", "中国专利"), ("医保和中国专利都说说", "医保+专利")):
        j = env_ok(f"7 ask {nm}", c.post(M + "ask", {"query": q}), expect_status="slot_empty")
        d = j["data"] if j else {}
        check(d.get("not_covered"), f"ask {nm}: not_covered 非空")
        texts = [x["text"] for x in d.get("facts", [])] + [x["text"] for x in d.get("clues", [])] + \
                [x.get("text", "") for x in d.get("answer_blocks", [])]
        check(not any(re.search(r"\d", t) for t in texts), f"ask {nm}: 回答里没有任何数字")
        check(d.get("facts") == [] and d.get("clues") == [], f"ask {nm}: 没有编造事实或线索")
        check(any(b["type"] == "callout" for b in d.get("answer_blocks", [])), f"ask {nm}: 回答里明白写出暂无来源")
        if nm == "医保+专利":
            check(len(d.get("not_covered", [])) == 2, "ask 两个都问到时 not_covered 有两项")

    j = env_ok("7 ask 美国专利不拦", c.post(M + "ask", {"query": "美国专利悬崖有哪些节点"}))
    check(j and j["data"]["not_covered"] == [] and j["data"]["facts"], "ask：单独的“专利”不拦，照常回答")
    check(j and "guardrail_notice" not in j["data"], "ask：不涉及路线排位时没有 guardrail_notice")
    for q in ("小核酸路线在全国排第几", "ADC 路线位次如何", "各路线的路线对比"):
        j = env_ok(f"7 ask 路线排位 {q}", c.post(M + "ask", {"query": q}))
        d = j["data"] if j else {}
        check(bool(d.get("guardrail_notice")), f"ask {q}: 有 guardrail_notice")
        blob = " ".join(b.get("text", "") for b in d.get("answer_blocks", [])) + " ".join(x["text"] for x in d.get("facts", []) + d.get("clues", []))
        check(not re.search(r"第\s*[0-9一二三四五六七八九十]+\s*名|名次|排名第|rank", blob), f"ask {q}: answer_blocks 里没有名次")

    # 8 radar
    j = env_ok("8 radar 默认", c.get(M + "radar/overview?space_code=320000"))
    rb = j["data"]["regional_benchmark"] if j else []
    check(j and "coverage" in j and {"numerator", "denominator", "unit", "as_of"} <= set(j["coverage"]), "radar 信封有 coverage")
    check(rb and all(all(k in r for k in ("rank", "coverage", "dimension_kind")) for r in rb), "radar 每项补了 rank/coverage/dimension_kind")
    check([r["rank"] for r in rb] == [1, 2, 3, 4] and all(r["dimension_kind"] == "official_region" for r in rb), "默认 hq：名次 1-4、官方行政区")
    check(j and "rank_withheld_reason" in j["data"], "radar data 有 rank_withheld_reason")
    check(j and "guardrail_notice" not in j["data"], "hq 口径没有 guardrail_notice")
    tr = j["data"]["m5_track_trends"] if j else []
    check(tr and all(t.get("replay_status") in ("passed", "unreplayed", "failed") for t in tr), "m5_track_trends 每项有 replay_status")
    check(any(t["replay_status"] == "unreplayed" and t.get("alert_level") == "worth_watching_hint" for t in tr), "有 unreplayed 且 alert_level=worth_watching_hint 的赛道")
    j = env_ok("8 radar plant", c.get(M + "radar/overview?locality_basis=plant"), expect_status="not_built")
    rb = j["data"]["regional_benchmark"] if j else []
    check(rb and all(r["rank"] is None for r in rb), "plant：rank 全为 null")
    check(j and j["data"]["rank_withheld_reason"], "plant：给了 rank_withheld_reason")
    check(j and j["data"].get("guardrail_notice"), "plant：有 guardrail_notice")
    check(j and all(r["count"] is None for r in rb), "plant：not_built 时不给数量（不显示 0）")
    j = env_ok("8 radar trial_site", c.get(M + "radar/overview?locality_basis=trial_site"), expect_status="partial_coverage")
    check(j and all(r["rank"] is None for r in j["data"]["regional_benchmark"]), "trial_site：rank 全为 null")
    check(j and j["data"].get("guardrail_notice"), "trial_site：有 guardrail_notice")
    j = env_ok("8 radar 自定义名单", c.get(M + "radar/overview?pool_id=js_focus_43"))
    rb = j["data"]["regional_benchmark"] if j else []
    check(rb and all(r["dimension_kind"] == "custom_list" and r["list_name"] and r["list_version"] for r in rb), "pool_id=js_focus_43：custom_list + list_name + list_version")

    j = env_ok("9 calendar", c.get(M + "calendar?month=2026-12"))
    check(j and j["total"] == 5, "日历 5 个节点")
    j = env_ok("9 calendar js", c.get(M + "calendar?type=js"))
    check(j and j["total"] == 3, "日历按 js 筛选仍生效")

    j = env_ok("10 objects/search 阿得贝利", c.get(M + "objects/search?q=阿得贝利"))
    check(j and j["total"] == 1, "搜索阿得贝利 1 条")
    j = env_ok("10 objects/search BTK", c.get(M + "objects/search?q=BTK"))
    check(j and any(x["object_layer"] == "event" for x in j["data"]["items"]), "搜索能搜到 event 对象")
    j = env_ok("10 objects/search 示例生产厂", c.get(M + "objects/search?q=示例生产厂"))
    check(j and any(x["object_layer"] == "site" for x in j["data"]["items"]), "搜索能搜到 site 对象")
    j = env_ok("10 objects/search 无命中", c.get(M + "objects/search?q=不存在的东西"), expect_status="unresolved")
    j = env_ok("10 objects/search 渠道", c.get(M + "objects/search?q=药店渠道"), expect_status="channel_not_covered")
    check(j and j["data"]["items"] == [] and j["coverage_statement"], "渠道：items 为空且有 coverage_statement 说明")

    j = env_ok("11 objects/adebrelimab", c.get(M + "objects/drug:L1:adebrelimab"))
    check(j and all(k in j["data"] for k in ("header", "layer1_ingredient", "layer2_pipelines", "layer3_products", "one_hop_graph", "sections")), "L1 对象：三层照旧 + 新增 sections")
    kinds = set()
    for oid, layer in (("event:evt_btk_term_01", "event"), ("site:demo:plant_b", "site")):
        j = env_ok(f"11 objects/{oid}", c.get(M + "objects/" + oid))
        d = j["data"] if j else {}
        check(d.get("header", {}).get("object_layer") == layer, f"{oid}: object_layer == {layer}")
        check(d.get("sections"), f"{oid}: 有 sections")
        ks = {s["kind"] for s in d.get("sections", [])}
        check(ks == {"kv", "list", "timeline", "docs"}, f"{oid}: 四种 section kind 都有", str(ks))
        kinds |= ks
        if oid.startswith("event:"):
            check(bool(d.get("guardrail_notice")), f"{oid}: 对象详情带 guardrail_notice")
        for s in d.get("sections", []):
            check({"section_id", "title", "kind", "items"} <= set(s), f"{oid}: section 字段")
            for it in s["items"]:
                if s["kind"] == "docs":
                    path = M + ("reports/" if it["doc_type"] == "report" else "articles/") + it["doc_id"]
                    check(c.get(path)[0] == 200, f"{oid}: docs 项 {it['doc_id']} 能打开")
                if s["kind"] == "timeline" and it.get("version_id"):
                    check(c.get(M + "provenance/" + it["version_id"])[0] == 200, f"{oid}: 时间线 {it['version_id']} 溯源 200")
    check(kinds == {"kv", "list", "timeline", "docs"}, "对象详情四种 kind 都出现过")

    j = env_ok("12 provenance", c.get(M + "provenance/vid_ctr20254313"))
    check(j and all(k in j["data"] for k in ("support_level", "support_note", "confidence_parts")), "provenance 补了 support_level/support_note/confidence_parts")
    j = env_ok("12 provenance 会议", c.get(M + "provenance/vid_frontier_fb7023"))
    check(j and j["data"]["support_level"] == "reported_at_meeting" and j["data"]["support_note"], "FB7023 溯源是 reported_at_meeting 且带说明")
    st, h, b = c.raw("GET", M + "media/innovent_2026_p19")
    check(st == 200 and h.get("Content-Type", "").startswith("image/svg+xml"), "13 media 返回 SVG")
    j = env_ok("14 mech/evaluate", c.post(M + "mech/evaluate", {"target": "GLP1R", "disease": "MASH"}))
    for lv in ("molecule_level", "route_level"):
        check(j and all(k in j["data"][lv] for k in ("verdict", "support", "counter", "gaps", "status", "proposition")), f"mech 有 {lv} 且字段齐全")
        check(j and j["data"][lv]["status"] == "completed" and j["data"][lv]["proposition"], f"mech {lv}: status=completed 且有 proposition")
    j = env_ok("14 mech 不认识的靶点", c.post(M + "mech/evaluate", {"target": "ZZZ999", "disease": "MASH"}), expect_status="partial_coverage")
    for lv in ("molecule_level", "route_level"):
        d = j["data"][lv] if j else {}
        check(d.get("status") == "no_research_material" and d["support"] == [] and d["counter"] == [] and d["gaps"] == [], f"mech 未知靶点 {lv}: no_research_material 且数组为空")
    j = env_ok("card feedback", c.post(M + "cards/abc123/feedback", {"mark": "useful"}))
    check(j and j["data"]["saved"]["card_id"] == "abc123", "v1.0 卡片反馈仍可用")

    # ---------------- 新接口 ----------------
    section("N1 推文流 feed")
    j = env_ok("N1 feed", c.get(M + "feed"))
    items = j["data"]["items"] if j else []
    check(len(items) >= 6, "推文至少 6 篇", str(len(items)))
    for k in ("unread_notices", "next_page"):
        check(j and k in j["data"], f"feed.data 含 {k}")
    need = ["doc_id", "doc_type", "kind", "title", "lead", "cover_media_sha256", "published_at", "revision", "has_correction",
            "withdrawn", "nature_label", "verify_status", "tags", "topic_ids", "object_refs", "judgment_state"]
    check(all(all(k in it for k in need) for it in items), "feed 每项字段齐全")
    kinds_seen = {it["kind"] for it in items}
    check({"news", "alert", "judgment", "correction"} <= kinds_seen, "feed 四种 kind 都有", str(kinds_seen))
    check(sum(1 for it in items if it["kind"] == "news") >= 2, "普通快讯至少 2 篇")
    check(any(it["revision"] == 2 and it["has_correction"] for it in items), "有被更正的（revision=2）")
    wd = [it for it in items if it["withdrawn"]]
    check(len(wd) == 1, "流里有且只有一篇 withdrawn=true，且没被删")
    for kd in ("news", "alert", "judgment", "correction"):
        jj = env_ok(f"N1 feed kind={kd}", c.get(M + "feed?kind=" + kd))
        check(jj and jj["data"]["items"] and all(i["kind"] == kd for i in jj["data"]["items"]), f"feed kind={kd} 筛选正确")
    jj = env_ok("N1 feed topic_id", c.get(M + "feed?topic_id=topic_alert"))
    check(jj and jj["data"]["items"] and all("topic_alert" in i["topic_ids"] for i in jj["data"]["items"]), "feed topic_id 筛选正确")
    jj = env_ok("N1 feed since", c.get(M + "feed?since=2026-12-06"))
    check(jj and jj["data"]["items"] and all(i["published_at"] > "2026-12-06" for i in jj["data"]["items"]), "feed since 筛选正确")
    jj = env_ok("N1 feed 分页", c.get(M + "feed?page=1&page_size=3"))
    check(jj and len(jj["data"]["items"]) == 3 and jj["data"]["next_page"] == 2, "feed 分页：第 1 页 3 条，next_page=2")
    last_page = -(-jj["total"] // 3)  # v1.2 起流里多了线索卡，最后一页的页码按 total 算
    jj2 = env_ok("N1 feed 分页最后一页", c.get(M + f"feed?page={last_page}&page_size=3"))
    check(jj2 and jj2["data"]["next_page"] is None, "feed 最后一页 next_page=null")
    states = {i["judgment_state"] for i in items if i["judgment_state"]}
    check(len(states) >= 3, "feed 里 judgment_state 至少 3 种", str(states))

    section("N2 推文详情（每篇逐项检查）")
    for it in items:
        st, h, b, aj = c.get(M + "articles/" + it["doc_id"])
        jj = env_ok(f"N2 {it['doc_id']}", (st, h, b, aj))
        if jj:
            check_doc(c, jj["data"], f"推文 {it['doc_id']}", False)
    st, h, b, aj = c.get(M + "articles/art_20261204_005")
    d = aj["data"] if aj else {}
    check(d.get("revision") == 2 and len(d.get("corrections", [])) == 1 and d["corrections"][0]["type"] == "correction", "更正推文：revision=2 且有一条 correction")
    st, h, b, aj = c.get(M + "articles/art_20261204_007")
    d = aj["data"] if aj else {}
    check([x["type"] for x in d.get("corrections", [])] == ["withdrawal", "terminal_closure"], "撤回推文：corrections 有 withdrawal 和 terminal_closure")
    st, h, b, aj = c.get(M + "articles/art_20261206_004")
    d = aj["data"] if aj else {}
    check(d.get("kind") == "judgment" and d.get("nature_label") == "judgment_note" and d.get("judgment")
          and any(x["type"] == "judgment_box" for x in d["blocks"]), "研判提示推文：带完整 judgment 和 judgment_box")
    check(d.get("judgment") and all(d["judgment"][k] for k in ("alternatives", "falsifiers", "state_history")), "研判推文的 alternatives/falsifiers/state_history 非空")
    jj = env_ok("N2 404", c.get(M + "articles/art_nope"), status=404, expect_status="unresolved", code0=False)
    check(jj and jj["code"] != 0, "N2 不存在：code 非 0")
    st, h, b, aj = c.get(M + "articles/rep_js_rank")
    check(st == 404, "N2 拿研报 id 当推文 id：404")

    section("N3 研报详情")
    for r in reports:
        jj = env_ok(f"N3 {r['report_id']}", c.get(M + "reports/" + r["report_id"]))
        if jj:
            d = jj["data"]
            check_doc(c, d, f"研报 {r['report_id']}", True)
            check(d["doc_id"] == r["report_id"] and d["title"] == r["title"], f"研报 {r['report_id']}: id、标题与 v1.0 列表一致")
            check(d["authored_by"] in ("expert", "recipe", "mixed"), f"研报 {r['report_id']}: authored_by")
            h1 = [b for b in d["blocks"] if b["type"] == "heading" and b["level"] == 1]
            check(len(d["toc"]) == len(h1) and len(h1) >= 2, f"研报 {r['report_id']}: toc 与一级标题对应")
            check(all(t["block_id"] in {b["block_id"] for b in d["blocks"]} for t in d["toc"]), f"研报 {r['report_id']}: toc.block_id 存在")
            if d["authored_by"] == "recipe":
                check(bool(d.get("recipe_id")), f"研报 {r['report_id']}: recipe 稿有 recipe_id")
    jj = env_ok("N3 404", c.get(M + "reports/rep_nope"), status=404, expect_status="unresolved", code0=False)
    check(jj and jj["code"] != 0, "N3 不存在：code 非 0")

    section("N4 研报导出")
    st, h, b = c.raw("GET", M + "reports/rep_js_rank/export?format=docx")
    check(st == 200, "导出 docx 200")
    check("wordprocessingml.document" in h.get("Content-Type", ""), "docx Content-Type 正确", h.get("Content-Type", ""))
    check(h.get("Content-Disposition", "").startswith("attachment") and ".docx" in h.get("Content-Disposition", ""), "docx Content-Disposition 正确", h.get("Content-Disposition", ""))
    try:
        z = zipfile.ZipFile(io.BytesIO(b))
        check(z.testzip() is None, "docx 是合法 zip")
        check({"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= set(z.namelist()), "docx 含必需部件")
        root = ET.fromstring(z.read("word/document.xml"))
        text = "".join(t.text or "" for t in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))
        check("长三角与全国创新药位次对标" in text, "docx 正文含研报标题")
        ET.fromstring(z.read("[Content_Types].xml"))
        ET.fromstring(z.read("_rels/.rels"))
        check(True, "docx 各 XML 部件可解析")
    except Exception as e:
        check(False, "docx 能打开", repr(e))
    st, h, b = c.raw("GET", M + "reports/rep_js_rank/export?format=md")
    txt = b.decode("utf-8", "replace")
    check(st == 200 and h.get("Content-Type", "").startswith("text/markdown"), "导出 md 200 且 Content-Type 是 text/markdown")
    check(h.get("Content-Disposition", "").startswith("attachment") and ".md" in h.get("Content-Disposition", ""), "md Content-Disposition 正确")
    check(txt.startswith("# ") and "## 引用" in txt, "md 内容含标题和引用列表")
    st, h, b = c.raw("GET", M + "reports/rep_js_rank/export")
    check(st == 200 and "wordprocessingml" in h.get("Content-Type", ""), "不传 format 默认 docx")
    st, h, b, jj = c.get(M + "reports/rep_js_rank/export?format=xlsx")
    check(st == 400 and jj and jj["status"] == "unresolved" and jj["code"] != 0, "Mock 不支持的格式：400 + 说明")
    st, h, b, jj = c.get(M + "reports/rep_nope/export?format=docx")
    check(st == 404 and jj and jj["code"] != 0 and jj["status"] == "unresolved", "导出不存在的研报：404")

    section("N5 研判")
    j = env_ok("N5 judgments", c.get(M + "judgments"))
    js = j["data"]["items"] if j else []
    check(len(js) >= 3, "研判至少 3 条")
    check(len({x["state"] for x in js}) >= 3 and {"tracking", "confirmed", "refuted"} <= {x["state"] for x in js}, "研判状态各不相同（含 tracking/confirmed/refuted）")
    check(all(all(k in x for k in JUDGMENT_KEYS + ["doc_id"]) for x in js), "研判列表项字段齐全（含 event_key）并带 doc_id")
    check(len({x["state"] for x in js} & {"tracking", "confirmed", "refuted", "corroborated", "closed"}) >= 4, "研判状态在 tracking/confirmed/refuted/corroborated/closed 里至少出现 4 种")
    check(any(x.get("alert_level") == "worth_watching_hint" for x in js), "有 alert_level=worth_watching_hint 的研判")
    check(any(not any(k in x for k in ("why_flagged", "priority", "evidence_strength")) for x in js), "有不带 why_flagged/priority/evidence_strength 的研判（三栏可缺）")
    for x in js:
        check(c.get(M + "articles/" + x["doc_id"])[0] == 200, f"研判 {x['judgment_id']} 的 doc_id 能打开")
        jd = env_ok(f"N5 {x['judgment_id']}", c.get(M + "judgments/" + x["judgment_id"]))
        check(jd and jd["data"]["judgment_id"] == x["judgment_id"] and jd["data"]["related_docs"], f"研判详情 {x['judgment_id']} 带 related_docs")
        if jd:
            for rd in jd["data"]["related_docs"]:
                p = M + ("reports/" if rd["doc_type"] == "report" else "articles/") + rd["doc_id"]
                check(c.get(p)[0] == 200, f"研判 {x['judgment_id']} related_docs {rd['doc_id']} 能打开")
    j = env_ok("N5 state 过滤", c.get(M + "judgments?state=tracking,confirmed"))
    check(j and {x["state"] for x in j["data"]["items"]} == {"tracking", "confirmed"}, "judgments?state=tracking,confirmed 多值过滤")
    j = env_ok("N5 topic 过滤", c.get(M + "judgments?topic_id=topic_alert"))
    check(j and j["data"]["items"] and all("topic_alert" in x["topic_ids"] for x in j["data"]["items"]), "judgments?topic_id 过滤")
    jj = env_ok("N5 404", c.get(M + "judgments/jdg_nope"), status=404, expect_status="unresolved", code0=False)
    check(jj and jj["code"] != 0, "N5 不存在：code 非 0")

    section("N6 通知与已读")
    j = env_ok("N6 notifications", c.get(M + "notifications"))
    ns = j["data"]["items"] if j else []
    check(len(ns) >= 5 and {"new_doc", "correction", "withdrawal", "judgment_update", "topic_update", "terminal_closure"} <= {n["type"] for n in ns}, "通知至少 5 条，五种 type 各一条，另有 terminal_closure")
    tc = [n for n in ns if n["type"] == "terminal_closure"]
    check(tc and tc[0].get("event_key") and len(tc[0].get("field_diffs", [])) == 2 and all({"field", "label", "before", "after"} <= set(x) for x in tc[0]["field_diffs"]), "terminal_closure 通知带 event_key 和两行 field_diffs")
    cn = [n for n in ns if n["type"] == "correction"]
    check(cn and cn[0].get("field_diffs"), "更正通知也带 field_diffs")
    need = ["notice_id", "type", "title", "summary", "doc_id", "doc_type", "judgment_id", "topic_id", "created_at", "read"]
    check(all(all(k in n for k in need) for n in ns), "通知字段齐全")
    for n in ns:
        if n["doc_id"]:
            p = M + ("reports/" if n["doc_type"] == "report" else "articles/") + n["doc_id"]
            check(c.get(p)[0] == 200, f"通知 {n['notice_id']} 的 doc_id 能打开")
        if n["judgment_id"]:
            check(c.get(M + "judgments/" + n["judgment_id"])[0] == 200, f"通知 {n['notice_id']} 的 judgment_id 能打开")
    unread0 = j["data"]["unread_notices"] if j else -1
    check(unread0 == sum(1 for n in ns if not n["read"]) and unread0 > 0, "unread_notices 等于未读条数", str(unread0))
    check(c.get(M + "feed")[3]["data"]["unread_notices"] == unread0, "feed 里的 unread_notices 一致")
    j = env_ok("N6 unread_only", c.get(M + "notifications?unread_only=true"))
    check(j and all(not n["read"] for n in j["data"]["items"]) and len(j["data"]["items"]) == unread0, "unread_only=true 只给未读")
    j = env_ok("N6 since", c.get(M + "notifications?since=2026-12-06"))
    check(j and j["data"]["items"] and all(n["created_at"] > "2026-12-06" for n in j["data"]["items"]), "notifications since 过滤")
    j = env_ok("N6 read 一条", c.post(M + "notifications/read", {"notice_ids": ["ntc_001"]}))
    check(j and j["data"]["marked"] == 1 and j["data"]["unread_notices"] == unread0 - 1, "标已读一条：unread 少 1")
    check(c.get(M + "feed")[3]["data"]["unread_notices"] == unread0 - 1, "feed.unread_notices 跟着变")
    j = env_ok("N6 再读同一条", c.post(M + "notifications/read", {"notice_ids": ["ntc_001"]}))
    check(j and j["data"]["marked"] == 0 and j["data"]["unread_notices"] == unread0 - 1, "重复标已读不重复计数")
    j = env_ok("N6 notifications（已读后）", c.get(M + "notifications"))
    check(j and [n for n in j["data"]["items"] if n["notice_id"] == "ntc_001"][0]["read"] is True, "再取通知：ntc_001 已读")
    st, h, b, jj = c.post(M + "notifications/read", {})
    check(st == 400 and jj["code"] != 0, "标已读不传参数：400")
    j = env_ok("N6 read all", c.post(M + "notifications/read", {"all": True}))
    check(j and j["data"]["unread_notices"] == 0, "all=true 后未读为 0")
    check(c.get(M + "feed")[3]["data"]["unread_notices"] == 0, "feed.unread_notices 变 0")
    j = env_ok("N6 unread_only（全读后）", c.get(M + "notifications?unread_only=true"))
    check(j and j["data"]["items"] == [] and j["status"] == "normal", "全读后 unread_only 为空列表")

    section("N7 订阅")
    j = env_ok("topics 初始", c.get(M + "topics"))
    sub0 = {t["topic_id"]: t["subscribed"] for t in j["data"]["live_topics"]}
    check(sub0.get("topic_alert") is False, "topic_alert 初始未订阅")
    j = env_ok("N7 subscribe", c.post(M + "topics/topic_alert/subscribe", {"push": True}))
    check(j and j["data"]["topic_id"] == "topic_alert" and j["data"]["subscribed"] is True and j["data"]["push"] is True, "订阅返回该专题且 subscribed=true")
    check(j and j["data"].get("effective_status_after_action") == "订阅已存，演示环境不会真的推送", "订阅(开推送)：effective_status_after_action 原句")
    j = env_ok("topics（订阅后）", c.get(M + "topics"))
    check(j and {t["topic_id"]: t["subscribed"] for t in j["data"]["live_topics"]}["topic_alert"] is True, "再取 topics：subscribed 变 true")
    j = env_ok("pulse（订阅后）", c.get(M + "pulse"))
    check(j and {t["topic_id"]: t["subscribed"] for t in j["data"]["pinned_topics"]}["topic_alert"] is True, "pulse.pinned_topics 同步")
    j = env_ok("N7 取消订阅", c.post(M + "topics/topic_alert/subscribe", {"subscribed": False}))
    check(j and j["data"]["subscribed"] is False, "subscribed=false 可取消")
    check(j and j["data"].get("effective_status_after_action") == "订阅已取消", "取消订阅：effective_status_after_action 原句")
    j = env_ok("topics（取消后）", c.get(M + "topics"))
    check(j and {t["topic_id"]: t["subscribed"] for t in j["data"]["live_topics"]}["topic_alert"] is False, "取消后再取是 false")
    jj = env_ok("N7 404", c.post(M + "topics/topic_nope/subscribe", {"push": True}), status=404, expect_status="unresolved", code0=False)

    section("N8 文稿反馈")
    j = env_ok("N8 feedback", c.post(M + "docs/art_20261206_001/feedback", {"mark": "useful"}))
    check(j and j["data"]["my_mark"] == "useful", "反馈返回 my_mark")
    check(c.get(M + "articles/art_20261206_001")[3]["data"]["my_mark"] == "useful", "再取推文详情：my_mark=useful")
    c.post(M + "docs/art_20261206_001/feedback", {"mark": "known"})
    check(c.get(M + "articles/art_20261206_001")[3]["data"]["my_mark"] == "known", "改成 known 生效")
    j = env_ok("N8 研报反馈", c.post(M + "docs/rep_js_rank/feedback", {"mark": "useless"}))
    check(c.get(M + "reports/rep_js_rank")[3]["data"]["my_mark"] == "useless", "研报反馈后详情 my_mark=useless")
    c.post(M + "docs/art_20261206_001/feedback", {"mark": None})
    check(c.get(M + "articles/art_20261206_001")[3]["data"]["my_mark"] is None, "传 null 取消反馈")
    st, h, b, jj = c.post(M + "docs/art_20261206_001/feedback", {"mark": "bad"})
    check(st == 400 and jj["code"] != 0, "非法 mark：400")
    st, h, b, jj = c.post(M + "docs/doc_nope/feedback", {"mark": "useful"})
    check(st == 404 and jj["status"] == "unresolved" and jj["code"] != 0, "N8 不存在的文稿：404")

    section("N9 数据说明")
    j = env_ok("N9 meta", c.get(M + "meta"))
    d = j["data"] if j else {}
    check(d.get("contract_version") == "v1.1" and d.get("sources") and d.get("not_connected") and d.get("enums"), "meta 结构齐全")
    check({"nhsa_price", "cn_patent", "production_site", "org_region_attribution"} <= {x["code"] for x in d.get("not_connected", [])}, "meta.not_connected 含医保价、中国专利、生产场地、企业属地")
    check({"channel_not_covered", "pending_quota_exhausted", "history_closed"} <= set(d.get("enums", {}).get("status", [])), "meta.enums.status 含第十节新值")
    check({"slot_empty", "not_built", "unreplayable", "pending_review"} <= set(d.get("enums", {}).get("status", [])), "meta.enums.status 含新增值")

    section("v1.2 增补：标签、评议、线索卡")
    ENUM_TAG_KINDS = {"org", "drug", "target", "indication", "modality", "event_type"}
    COLUMNS = {"regulatory", "industry", "clinical", "research", "frontline"}
    j = env_ok("v1.2 feed", c.get(M + "feed?page_size=50"))
    fitems = j["data"]["items"] if j else []
    check(len(fitems) >= 10, "v1.2 feed 至少 10 条（含 2 条线索卡）", str(len(fitems)))
    need = ["doc_id", "doc_type", "kind", "title", "lead", "cover_media_sha256", "published_at", "revision", "has_correction",
            "withdrawn", "nature_label", "verify_status", "tags", "topic_ids", "object_refs", "judgment_state"]
    v12_need = ["entity_tags", "column_code", "commentary_count", "has_new_commentary", "card_kind"]
    check(all(all(k in it for k in v12_need) for it in fitems), "v1.2 feed 每项带 5 个可选新字段")
    check(all(isinstance(it["entity_tags"], list) and isinstance(it["commentary_count"], int)
              and isinstance(it["has_new_commentary"], bool) for it in fitems), "v1.2 feed 新字段类型对")
    check(all(it["column_code"] in COLUMNS for it in fitems), "v1.2 feed column_code 都在已知取值里")
    check(all(it["card_kind"] in ("fact", "judgment", "lead") for it in fitems), "v1.2 feed card_kind 取值已知")
    tagged = [it for it in fitems if it["entity_tags"]]
    check(len(tagged) >= 8, "至少 8 条带 entity_tags", str(len(tagged)))
    kinds_in = {t["kind"] for it in tagged for t in it["entity_tags"]}
    check(kinds_in == ENUM_TAG_KINDS, "六类标签都出现过", str(kinds_in))
    check(all(set(t) == {"tag_id", "kind", "label"} and all(isinstance(t[k], str) and t[k] for k in t)
              for it in tagged for t in it["entity_tags"]), "entity_tags 每项是 {tag_id, kind, label} 三个非空字符串")
    cnt_by_kind = {k: sum(1 for it in tagged for t in it["entity_tags"] if t["kind"] == k) for k in ENUM_TAG_KINDS}
    check(min(cnt_by_kind["org"], cnt_by_kind["drug"], cnt_by_kind["target"]) >= max(cnt_by_kind["indication"], cnt_by_kind["modality"]),
          "企业、药品、靶点标签多于适应症、技术路线", str(cnt_by_kind))
    check(any(t["tag_id"].startswith("target:") for it in tagged for t in it["entity_tags"])
          and any(t["tag_id"].startswith("indication:") for it in tagged for t in it["entity_tags"])
          and any(t["tag_id"].startswith("modality:") for it in tagged for t in it["entity_tags"])
          and any(t["tag_id"].startswith("event:") for it in tagged for t in it["entity_tags"]), "tag_id 前缀写法：target: indication: modality: event:")
    check(sum(1 for it in fitems if it["card_kind"] == "lead") == 2, "feed 里有 2 条线索卡")
    check(all(it["column_code"] == "frontline" for it in fitems if it["card_kind"] == "lead"), "线索卡都在 frontline 栏")
    check(any(it["card_kind"] == "judgment" for it in fitems) and any(it["card_kind"] == "fact" for it in fitems), "feed 里有 fact 和 judgment 卡")
    check(any(it["commentary_count"] >= 3 for it in fitems), "有带 3 条评议的卡")
    check(any(it["has_new_commentary"] for it in fitems), "有 has_new_commentary=true 的卡")
    check(all(isinstance(it.get("new_commentary_count", 0), int) and it.get("new_commentary_count", 0) >= 0 for it in fitems), "new_commentary_count 是非负整数（可不出现）")
    check(all((it.get("new_commentary_count", 0) > 0) == it["has_new_commentary"] for it in fitems), "new_commentary_count>0 当且仅当 has_new_commentary=true")
    check(all(it.get("new_commentary_count", 0) <= it["commentary_count"] for it in fitems), "new_commentary_count 不超过 commentary_count")
    check([it for it in fitems if it["doc_id"] == "art_20261206_001"][0].get("new_commentary_count") == 2, "art_20261206_001 的 new_commentary_count 是 2")
    # 旧字段仍在、没被动过
    check(all(all(k in it for k in need) for it in fitems), "v1.2 feed 仍带 v1.1 的全部字段")

    # feed 新参数
    jj = env_ok("v1.2 feed column=frontline", c.get(M + "feed?column=frontline"))
    check(jj and len(jj["data"]["items"]) == 2 and all(i["column_code"] == "frontline" for i in jj["data"]["items"]), "feed column 筛选正确")
    jj = env_ok("v1.2 feed column=clinical", c.get(M + "feed?column=clinical"))
    check(jj and jj["data"]["items"] and all(i["column_code"] == "clinical" for i in jj["data"]["items"]), "feed column=clinical 筛选正确")
    jj = env_ok("v1.2 feed column 未知值", c.get(M + "feed?column=no_such_column"))
    check(jj and jj["data"]["items"] == [] and jj["total"] == 0, "feed column 未知值：空列表，不报错")
    jj = env_ok("v1.2 feed label=药学与质量", c.get(M + "feed?label=" + urllib.parse.quote("药学与质量")))
    check(jj and jj["data"]["items"] and all("药学与质量" in i["tags"] for i in jj["data"]["items"]), "feed label 筛选正确（药学页签）")
    check(jj and len(jj["data"]["items"]) < len(fitems), "feed label 确实筛掉了一部分")
    jj = env_ok("v1.2 feed column+label", c.get(M + "feed?column=frontline&label=" + urllib.parse.quote("药学与质量")))
    check(jj and all(i["column_code"] == "frontline" and "药学与质量" in i["tags"] for i in jj["data"]["items"]), "feed column 与 label 可叠加")
    jj = env_ok("v1.2 feed label 无匹配", c.get(M + "feed?label=" + urllib.parse.quote("不存在的标签")))
    check(jj and jj["data"]["items"] == [] and jj["total"] == 0, "feed label 无匹配：空列表")
    # 原有 kind 筛选与新参数共存
    jj = env_ok("v1.2 feed kind+column", c.get(M + "feed?kind=news&column=clinical"))
    check(jj and all(i["kind"] == "news" and i["column_code"] == "clinical" for i in jj["data"]["items"]), "feed 旧参数 kind 与新参数 column 可叠加")

    # 文章详情：评议块、线索块、新对象字段
    lead_ids = [it["doc_id"] for it in fitems if it["card_kind"] == "lead"]
    all_comm = []
    stances_by_doc = {}
    img_unread_docs, folded_docs, unlinked_docs = [], [], []
    for it in fitems:
        st, h, b, aj = c.get(M + "articles/" + it["doc_id"])
        d = aj["data"] if aj else {}
        for k in ("entity_tags", "unlinked_mentions", "commentary_stats"):
            check(k in d, f"v1.2 文章 {it['doc_id']} 带 {k}")
        check(d.get("entity_tags") == it["entity_tags"], f"v1.2 文章 {it['doc_id']}：详情与列表的 entity_tags 一致")
        check(isinstance(d.get("unlinked_mentions"), list) and all(isinstance(x, str) for x in d["unlinked_mentions"]), f"v1.2 文章 {it['doc_id']}: unlinked_mentions 是字符串数组")
        cs = d.get("commentary_stats", {})
        check(set(cs) == {"primary_source_count", "commentator_count", "folded_mention_count"} and all(isinstance(v, int) and v >= 0 for v in cs.values()),
              f"v1.2 文章 {it['doc_id']}: commentary_stats 三个非负整数")
        comm_blocks = [bl for bl in d.get("blocks", []) if bl["type"] == "expert_commentary"]
        check(len(comm_blocks) == it["commentary_count"], f"v1.2 文章 {it['doc_id']}: 评议块数 == 列表的 commentary_count")
        check(cs.get("commentator_count", 0) >= len({bl["author_handle"] for bl in comm_blocks}) - 0 if comm_blocks else True,
              f"v1.2 文章 {it['doc_id']}: commentator_count 不小于评议块的作者数")
        if d.get("unlinked_mentions"):
            unlinked_docs.append(it["doc_id"])
        if cs.get("folded_mention_count", 0) > 0:
            folded_docs.append(it["doc_id"])
        stances_by_doc[it["doc_id"]] = {bl["stance"] for bl in comm_blocks}
        for bl in comm_blocks:
            all_comm.append(bl)
            ck = ["commentary_id", "author_name", "author_handle", "platform", "account_tier", "posted_at", "source_url",
                  "quote_original", "points_zh", "stance", "has_image_unread", "verify_status"]
            check(all(k in bl for k in ck), f"v1.2 评议 {bl.get('commentary_id')}: 字段齐全", str([k for k in ck if k not in bl]))
            check(bl["verify_status"] == "opinion_extracted_unverified", f"v1.2 评议 {bl['commentary_id']}: verify_status 固定")
            check(isinstance(bl["points_zh"], list) and 2 <= len(bl["points_zh"]) <= 4 and all(isinstance(x, str) for x in bl["points_zh"]),
                  f"v1.2 评议 {bl['commentary_id']}: points_zh 2 到 4 条字符串")
            check(bl["platform"] in ("x", "bluesky") and bl["account_tier"] in ("official_fast", "media", "expert")
                  and bl["stance"] in ("support", "question", "supplement"), f"v1.2 评议 {bl['commentary_id']}: 枚举取值已知")
            check(isinstance(bl["has_image_unread"], bool), f"v1.2 评议 {bl['commentary_id']}: has_image_unread 是布尔")
            check(bl["source_url"].startswith("https://example.org/") and bl["author_handle"].startswith("@example_"),
                  f"v1.2 评议 {bl['commentary_id']}: 作者和链接是明显的虚构占位")
            if bl["has_image_unread"]:
                img_unread_docs.append(it["doc_id"])
    check(len(unlinked_docs) >= 2, "至少 2 条带非空 unlinked_mentions", str(unlinked_docs))
    check(len({d for d in stances_by_doc if len(stances_by_doc[d]) >= 3}) >= 1
          and any(stances_by_doc[d] == {"support", "question", "supplement"} for d in stances_by_doc), "有一篇带 3 种不同立场的评议")
    check(len([d for d in stances_by_doc if stances_by_doc[d]]) >= 3, "至少 3 篇带评议", str(stances_by_doc))
    check(len(img_unread_docs) >= 1, "有 has_image_unread=true 的评议")
    check(len(folded_docs) >= 1, "有 folded_mention_count>0 的卡")
    check(len({bl["commentary_id"] for bl in all_comm}) == len(all_comm), "评议 commentary_id 全局唯一")
    block_ids_ok = True
    for it in fitems:
        d = c.get(M + "articles/" + it["doc_id"])[3]["data"]
        ids = [bl["block_id"] for bl in d["blocks"]]
        block_ids_ok = block_ids_ok and len(set(ids)) == len(ids)
    check(block_ids_ok, "加了评议块和线索块之后 block_id 仍然唯一")

    # 线索卡
    check(len(lead_ids) == 2, "两条线索卡")
    promoted = 0
    for lid in lead_ids:
        d = c.get(M + "articles/" + lid)[3]["data"]
        lb = [bl for bl in d["blocks"] if bl["type"] == "lead_notice"]
        check(len(lb) == 1, f"线索卡 {lid}: 有且只有 1 个 lead_notice 块")
        lead = lb[0] if lb else {}
        lk = ["claim_zh", "claimed_by", "unverified_note", "alternatives", "confirm_if", "refute_if", "promoted_to_card_id", "lead_days"]
        check(all(k in lead for k in lk), f"线索卡 {lid}: lead 字段齐全", str([k for k in lk if k not in lead]))
        check(isinstance(lead.get("alternatives"), list) and lead["alternatives"], f"线索卡 {lid}: alternatives 非空数组")
        check("未经官方证实" in lead.get("unverified_note", ""), f"线索卡 {lid}: unverified_note 含“未经官方证实”")
        check(d["card_kind"] == "lead" and d["column_code"] == "frontline", f"线索卡 {lid}: card_kind=lead，column_code=frontline")
        check("lead" in d and isinstance(d["lead"], str), f"线索卡 {lid}: 顶层 lead 仍是 v1.1 的导语字符串，没被覆盖")
        check(any(bl["type"] == "expert_commentary" for bl in d["blocks"]), f"线索卡 {lid}: 带发帖人的评议块")
        if lead.get("promoted_to_card_id"):
            promoted += 1
            check(isinstance(lead.get("lead_days"), int) and lead["lead_days"] > 0, f"线索卡 {lid}: 已并入时 lead_days 是正整数")
            check(any(ct["card_id"] == lead["promoted_to_card_id"] for ct in d["citations"]), f"线索卡 {lid}: promoted_to_card_id 能在引用里对上")
        else:
            check(lead.get("promoted_to_card_id") is None and lead.get("lead_days") is None, f"线索卡 {lid}: 未并入时两项为 null")
    check(promoted == 1, "两条线索卡里有且只有一条已并入事实卡")

    # N10 标签同类流
    section("N10 标签同类流")
    all_tags = {}
    for it in fitems:
        for t in it["entity_tags"]:
            all_tags.setdefault(t["tag_id"], t)
    check(len(all_tags) >= 15, "Mock 里至少有 15 个不同标签", str(len(all_tags)))
    for tid, t in all_tags.items():
        enc = urllib.parse.quote(tid, safe="")
        expect = [it["doc_id"] for it in fitems if any(x["tag_id"] == tid for x in it["entity_tags"])]
        jj = env_ok(f"N10 {tid}", c.get(M + f"tags/{enc}/feed?page_size=50"))
        if not jj:
            continue
        d = jj["data"]
        got = [i["doc_id"] for i in d["items"]]
        check(d["tag"] == t, f"N10 {tid}: data.tag 等于标签本身")
        check(d["total"] == len(expect) == jj["total"], f"N10 {tid}: total 对（data.total 与信封 total 相同）", f"{d['total']} vs {len(expect)}")
        check(sorted(got) == sorted(expect), f"N10 {tid}: 过滤结果正确")
        check(all(any(x["tag_id"] == tid for x in i["entity_tags"]) for i in d["items"]), f"N10 {tid}: 每条都带这个标签")
        check(all(k in d for k in ("items", "next_page", "unread_notices")), f"N10 {tid}: 结构与 feed 相同")
        check(all(all(k in i for k in need + v12_need) for i in d["items"]), f"N10 {tid}: 每项字段与 feed 相同")
        check([i["published_at"] for i in d["items"]] == sorted((i["published_at"] for i in d["items"]), reverse=True), f"N10 {tid}: 按发布时间倒序")
    # URL 编码：编码和不编码的冒号都能用，结果相同
    a1 = c.get(M + "tags/target%3ACD274/feed")[3]
    a2 = c.get(M + "tags/target:CD274/feed")[3]
    check(a1 and a2 and a1["data"] == a2["data"] and a1["data"]["total"] >= 1, "N10 冒号编码成 %3A 与不编码，结果一样")
    a3 = c.get(M + "tags/org%3Ahkex%3A01801/feed")[3]
    check(a3 and a3["data"]["tag"]["tag_id"] == "org:hkex:01801" and a3["data"]["total"] >= 1, "N10 多个冒号的 tag_id（org%3Ahkex%3A01801）能用")
    a4 = c.get(M + "tags/indication%3AMONDO_0005148/feed")[3]
    check(a4 and a4["data"]["tag"]["kind"] == "indication" and a4["data"]["total"] >= 1, "N10 适应症标签（indication%3AMONDO_0005148）能用")
    # 分页和 column
    big = max(all_tags, key=lambda x: sum(1 for it in fitems if any(y["tag_id"] == x for y in it["entity_tags"])))
    bigenc = urllib.parse.quote(big, safe="")
    p1 = c.get(M + f"tags/{bigenc}/feed?page=1&page_size=1")[3]
    check(p1 and len(p1["data"]["items"]) == 1 and p1["data"]["next_page"] == 2 and p1["data"]["total"] >= 2, f"N10 分页：{big} 第 1 页 1 条，next_page=2")
    pl = c.get(M + f"tags/{bigenc}/feed?page={p1['data']['total']}&page_size=1")[3] if p1 else None
    check(pl and len(pl["data"]["items"]) == 1 and pl["data"]["next_page"] is None, "N10 分页：最后一页 next_page=null")
    cc = c.get(M + "tags/target%3ABTK/feed?column=clinical")[3]
    check(cc and cc["data"]["total"] >= 1 and all(i["column_code"] == "clinical" for i in cc["data"]["items"]), "N10 column 筛选")
    cc = c.get(M + "tags/target%3ABTK/feed?column=frontline")[3]
    check(cc and cc["data"]["total"] == 0 and cc["data"]["items"] == [], "N10 column 筛到空：total=0，不报错")
    # 未知标签
    st, h, b, jj = c.get(M + "tags/target%3ANO_SUCH_GENE/feed")
    check(st == 200 and jj["code"] == 0 and jj["data"]["items"] == [] and jj["data"]["total"] == 0 and jj["total"] == 0, "N10 未知 tag_id：200、空列表、total=0")
    check(jj["data"]["tag"]["tag_id"] == "target:NO_SUCH_GENE", "N10 未知 tag_id：tag.tag_id 原样带回")
    st, h, b, jj = c.get(M + "tags/whatever/feed")
    check(st == 200 and jj["data"]["total"] == 0, "N10 没有冒号的未知 tag_id 也不报错")
    # 线索卡也能被标签找到
    ln = c.get(M + "tags/event%3Anda_accepted/feed")[3]
    check(ln and [i["card_kind"] for i in ln["data"]["items"]] == ["lead"], "N10 事件类型标签 event:nda_accepted 找到线索卡")

    # N11 标签概况
    section("N11 标签概况")
    for tid in ("org:hkex:01801", "org:js:hengrui", "drug:L1:adebrelimab", "drug:L1:nimodipine", "target:CD274", "target:BTK", "target:GLP1R"):
        enc = urllib.parse.quote(tid, safe="")
        jj = env_ok(f"N11 {tid}", c.get(M + f"tags/{enc}/summary"))
        if not jj:
            continue
        d = jj["data"]
        check(d["tag"]["tag_id"] == tid and d["source"] == "deterministic", f"N11 {tid}: tag 对，source=deterministic")
        check(isinstance(d["computed_at"], str) and d["computed_at"], f"N11 {tid}: computed_at 有值")
        check(isinstance(d["blocks"], list) and d["blocks"], f"N11 {tid}: blocks 非空")
        bt = {bl["type"] for bl in d["blocks"]}
        check({"stat_row", "paragraph", "bullet_list"} <= bt, f"N11 {tid}: 用了数字行、段落、列表三种文稿块", str(bt))
        check(all(bl["type"] in BLOCK_TYPES for bl in d["blocks"]), f"N11 {tid}: 只用 v1.1 已有的块类型")
        check(len({bl["block_id"] for bl in d["blocks"]}) == len(d["blocks"]), f"N11 {tid}: block_id 唯一")
        cbc = d["counts_by_column"]
        check(isinstance(cbc, dict) and set(cbc) <= COLUMNS and all(isinstance(v, int) and v >= 0 for v in cbc.values()), f"N11 {tid}: counts_by_column 结构对")
        feed_total = c.get(M + f"tags/{enc}/feed")[3]["data"]["total"]
        check(sum(cbc.values()) == feed_total, f"N11 {tid}: 各栏条数之和 == N10 的 total", f"{sum(cbc.values())} vs {feed_total}")
        stat = [bl for bl in d["blocks"] if bl["type"] == "stat_row"][0]
        check(stat["items"][0]["value"] == str(feed_total), f"N11 {tid}: 数字行里的条数与 N10 的 total 一致")
    for tid in ("indication:MONDO_0005148", "modality:adc", "modality:bispecific", "event:trial_terminated", "event:nda_accepted"):
        enc = urllib.parse.quote(tid, safe="")
        jj = env_ok(f"N11 {tid}", c.get(M + f"tags/{enc}/summary"), expect_status="summary_unavailable")
        if not jj:
            continue
        d = jj["data"]
        check(d["blocks"] == [] and d["source"] == "deterministic" and jj["coverage_statement"], f"N11 {tid}: summary_unavailable，blocks 为空，带 coverage_statement")
        check(d["tag"]["tag_id"] == tid, f"N11 {tid}: tag 对")
    jj = env_ok("N11 未知标签", c.get(M + "tags/target%3ANO_SUCH_GENE/summary"), expect_status="summary_unavailable")
    check(jj and jj["data"]["blocks"] == [], "N11 未知 tag_id：summary_unavailable、blocks 为空，不报错")
    # 概况不是现算：两次调用 computed_at 相同
    s1 = c.get(M + "tags/target%3ACD274/summary")[3]["data"]["computed_at"]
    s2 = c.get(M + "tags/target%3ACD274/summary")[3]["data"]["computed_at"]
    check(s1 == s2, "N11 computed_at 是预算好的时间，不随请求变化")

    # meta 增补
    jm = c.get(M + "meta")[3]["data"]
    check("summary_unavailable" in jm["enums"]["status"], "meta.enums.status 含 summary_unavailable")
    check(set(jm["enums"].get("tag_kind", [])) == ENUM_TAG_KINDS and set(jm["enums"].get("column_code", [])) == COLUMNS, "meta.enums 含 tag_kind 和 column_code")
    check("v1.2" in jm.get("addenda", []), "meta.addenda 含 v1.2")
    check(c.get(M + "meta")[3]["contract_version"] == "v1.1", "信封 contract_version 仍是 v1.1（v1.1 的前端不会被它吓到）")
    st, h, b = c.raw("GET", "/")
    check("tags/target%3ABTK/feed" in b.decode("utf-8") and "v1.2" in b.decode("utf-8"), "首页说明页列出了 v1.2 的链接")

    section("覆盖面汇总检查")
    check(len(SEEN["cp_parts"].get("coverage_and_freshness", ())) >= 2, "至少两篇文稿有 coverage_and_freshness 段")
    check("unreplayed" in SEEN["cp_states"], "把握分段出现过 unreplayed")
    check(SEEN["block_types"] - BLOCK_TYPES_V12 == BLOCK_TYPES, "九种块类型都在文稿里出现过", str(BLOCK_TYPES - SEEN["block_types"]))
    check(BLOCK_TYPES_V12 <= SEEN["block_types"], "v1.2 的两种新块类型也出现过", str(BLOCK_TYPES_V12 - SEEN["block_types"]))
    check({"fact", "clue", "judgment"} <= SEEN["natures"], "paragraph.nature 三种取值都出现过", str(SEEN["natures"]))
    check("stated_plan" in SEEN["support_levels"] and SEEN["stated_plan_note"], "有 stated_plan 引用且带 support_note")
    check({"missing", "partial"} <= SEEN["cp_states"], "把握分段里出现过 missing 和 partial", str(SEEN["cp_states"]))


# ---------------------------------------------------------------------------
V10_REQUESTS = [
    ("GET", "/health", None),
    ("GET", "/", None),
    ("GET", M + "scope/options", None),
    ("GET", M + "pulse?space_code=320000", None),
    ("GET", M + "pulse?category=reg", None),
    ("GET", M + "pulse?track=ADC", None),
    ("GET", M + "topics", None),
    ("GET", M + "topics?topic_id=topic_alert", None),
    ("GET", M + "radar/overview?space_code=320000", None),
    ("GET", M + "radar/overview?space_code=CN", None),
    ("GET", M + "calendar?month=2026-12", None),
    ("GET", M + "calendar?type=js", None),
    ("GET", M + "calendar?type=patent", None),
    ("GET", M + "objects/search?q=阿得贝利", None),
    ("GET", M + "objects/search?q=尼莫", None),
    ("GET", M + "objects/search?q=不存在的东西", None),
    ("GET", M + "objects/search?q=", None),
    ("GET", M + "objects/drug:L1:adebrelimab", None),
    ("GET", M + "objects/drug:L1:nimodipine", None),
    ("GET", M + "objects/org:hkex:01801", None),
    ("GET", M + "provenance/vid_ctr20254313", None),
    ("GET", M + "provenance/vid_innovent_p19", None),
    ("GET", M + "provenance/vid_fda_glp1", None),
    ("GET", M + "provenance/vid_frontier_fb7023", None),
    ("GET", M + "provenance/vid_btk_term", None),
    ("GET", M + "provenance/vid_nimodipine_l3", None),
    ("GET", M + "provenance/vid_unknown", None),
    ("GET", M + "media/innovent_2026_p19", None),
    ("GET", M + "media/frontier_aha_2026", None),
    ("GET", "/api/v1/mobile/no-such", None),
    ("POST", M + "auth/login", {"username": "leader_demo", "password": "123456"}),
    ("POST", M + "topics/mcp-compile", {"prompt": "盯住江苏和上海在做小核酸的企业"}),
    ("POST", M + "topics/mcp-compile", {"prompt": "中药保护品种到期"}),
    ("POST", M + "topics/mcp-compile", {"prompt": "FDA CRL 拒批卡点"}),
    ("POST", M + "ask", {"query": "江苏在 ADC 与小核酸赛道位次如何？"}),
    ("POST", M + "ask", {"query": "尼莫地平的持有人", "mode": "structured_ontology"}),
    ("POST", M + "ask", {"query": "深度综合", "mode": "deep_synthesis"}),
    ("POST", M + "mech/evaluate", {"target": "GLP1R", "disease": "MASH"}),
    ("POST", M + "cards/abc123/feedback", {"mark": "useful", "note": "n"}),
    ("POST", "/api/v1/mobile/no-such", {}),
    ("POST", M + "topics/mcp-create", {"recipe_id": "rcp_x", "topic_name": "兼容性核对专题", "pin_to_home": True}),
    ("GET", M + "topics", None),
    ("GET", M + "pulse", None),
]
IGNORE_VALUE_KEYS = {"token", "recipe_id", "conversation_id", "ts", "topic_id", "report_id", "published_at"}


def compare(old, new, path, issues, infos, key=""):
    if isinstance(old, dict):
        if not isinstance(new, dict):
            issues.append(f"{path}: 类型 object -> {type(new).__name__}")
            return
        for k, v in old.items():
            if k not in new:
                issues.append(f"{path}.{k}: v1.1 里没有了")
                continue
            compare(v, new[k], f"{path}.{k}", issues, infos, k)
    elif isinstance(old, list):
        if not isinstance(new, list):
            issues.append(f"{path}: 类型 array -> {type(new).__name__}")
            return
        if len(new) < len(old):
            issues.append(f"{path}: 数组变短 {len(old)} -> {len(new)}")
        for i, v in enumerate(old[:len(new)]):
            compare(v, new[i], f"{path}[{i}]", issues, infos, key)
    else:
        if old is None:
            return
        if new is None or type(old) is not type(new):
            issues.append(f"{path}: 类型 {type(old).__name__} -> {type(new).__name__}")
        elif old != new and key != "contract_version" and key not in IGNORE_VALUE_KEYS:
            infos.append(f"{path}: 值 {old!r} -> {new!r}")


def run_compat(new_client):
    section("v1.0 兼容性核对（v1.0 原件 vs v1.1）")
    if not os.path.exists(OLD_MOCK):
        print(f"  找不到 v1.0 原件 {OLD_MOCK}，跳过兼容性核对")
        return None
    old_port = pick_port(8799)
    proc, base = start_server(OLD_MOCK, old_port)
    issues, infos = [], []
    n_checked = 0
    try:
        old_client = Client(base)
        for method, path, body in V10_REQUESTS:
            o_st, o_h, o_b = old_client.raw(method, path, body)
            n_st, n_h, n_b = new_client.raw(method, path, body)
            tag = f"{method} {path}"
            n_checked += 1
            if o_st != n_st:
                issues.append(f"{tag}: HTTP 状态 {o_st} -> {n_st}")
                continue
            o_ct = o_h.get("Content-Type", "").split(";")[0]
            n_ct = n_h.get("Content-Type", "").split(";")[0]
            if o_ct != n_ct:
                issues.append(f"{tag}: Content-Type {o_ct} -> {n_ct}")
                continue
            if o_ct == "application/json":
                compare(_json(o_b), _json(n_b), tag, issues, infos)
    finally:
        proc.kill()
    check(not issues, f"v1.0 兼容：{n_checked} 个请求，v1.0 的键在 v1.1 里全在、类型不变", f"{len(issues)} 处不兼容")
    for i in issues[:30]:
        print("   不兼容：", i)
    print(f"  共比较 {n_checked} 个请求；不兼容 {len(issues)} 处；值有变化（仅提示，多为版本号外的演示数据差异或时间戳）{len(infos)} 处")
    for i in infos[:8]:
        print("   值变化：", i)
    return len(issues)


def main():
    preferred = int(os.environ.get("MOCK_PORT", "8787") or 8787)
    port = pick_port(preferred)
    if port != preferred:
        print(f"端口 {preferred} 被占用，改用 {port}")
    proc, base = start_server(NEW_MOCK, port)
    print(f"v1.1 mock 已启动：{base}")
    try:
        c = Client(base)
        run_v11_tests(c)
    finally:
        proc.kill()
    # 兼容性核对用一个全新的 v1.1 实例，避免上面测试改过的内存状态干扰
    proc2, base2 = start_server(NEW_MOCK, pick_port(port + 1 if port + 1 != 8799 else 8798))
    try:
        run_compat(Client(base2))
    finally:
        proc2.kill()
    print(f"\n通过 {PASS} 条，失败 {FAIL} 条")
    if FAIL:
        print("失败项：")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
