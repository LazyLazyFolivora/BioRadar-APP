#!/usr/bin/env python3
"""
BioRadar 药研雷达 Mobile APP — 零依赖本地 Mock Server (v1.1)
无需 pip install 任何第三方包，Python 3.8+ 直接运行：
    python mock_server.py
默认监听：http://127.0.0.1:8787  (支持完整 CORS 跨域，方便前端 H5 / uni-app / React / Flutter 联调)
端口被占用时可换端口：环境变量 MOCK_PORT=8788，或命令行参数 python mock_server.py 8788

v1.2 增补 = 只加可选字段、开放枚举新值和两个新接口（N10 标签同类流、N11 标签概况），v1.0、v1.1 的一切照旧。

v1.1 = v1.0 的 14 个接口原样保留（只加可选字段）+ 9 个新接口（推文流、推文/研报详情、导出、研判、通知、订阅、反馈、数据说明）。
所有数据都是演示数据（信封里 mock=true），重启服务后内存状态（已读、订阅、反馈）恢复初始。
"""

import copy
import io
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.sax.saxutils import escape as _xml_escape

HOST = "127.0.0.1"
PORT = int(os.environ.get("MOCK_PORT", "8787") or 8787)
STATE_LOCK = threading.Lock()

# ===================== 内存态数据（支持真实增改演示） =====================
LIVE_TOPICS = [
    {"topic_id": "topic_region_rank", "icon": "🗺️", "label": "区域对标", "cat": "jiangsu", "is_custom_mcp": False},
    {"topic_id": "topic_frontier", "icon": "🎯", "label": "前沿赛道", "cat": "target", "is_custom_mcp": False},
    {"topic_id": "topic_alert", "icon": "🛡️", "label": "出海警戒", "cat": "reg", "is_custom_mcp": False},
    {"topic_id": "topic_pharm7", "icon": "🧪", "label": "药学七向", "cat": "pharm", "is_custom_mcp": False},
]

REPORTS = [
    {
        "report_id": "rep_js_rank",
        "topic_id": "topic_region_rank",
        "title": "长三角与全国创新药位次对标：江苏优势与短板内参",
        "summary": "按 CDE 1 类新药受理、海外 FDA 临床推进、突破性认定三维度横向对比苏/沪/京/粤，附官方原件清单。",
        "badges": ["专家定稿", "BioCheck已核"],
        "biocheck_status": "passed",
        "citation_count": 14,
        "published_at": "2026-12-04 08:30",
        "version_id": "vid_ctr20254313",
        "cover_media_sha256": "innovent_2026_p19",
        "exportable_formats": ["docx", "xlsx"],
    },
    {
        "report_id": "rep_multitarget",
        "topic_id": "topic_frontier",
        "title": "多靶标双抗与 ADC 全球竞争格局与通路拓展（MCP 活专题）",
        "summary": "基于 OptimusKG 3.2 20.19 万药理边与 22.8 万全球临床试验实时拉取，严格区分骨架内/外在研项目。",
        "badges": ["MCP活专题", "BioCheck已核"],
        "biocheck_status": "passed",
        "citation_count": 21,
        "published_at": "2026-12-04 07:15",
        "version_id": "vid_btk_term",
        "cover_media_sha256": "innovent_2026_p19",
        "exportable_formats": ["docx", "xlsx"],
    },
    {
        "report_id": "rep_crl",
        "topic_id": "topic_alert",
        "title": "FDA 完整回应函 (466 封 CRL) 共性 CMC 卡点与江苏药企出海预警",
        "summary": "梳理生产场地 FEI 缺陷、临床桥接与质量合规共性痛点，并支持 MAH ≠ 生产企业同厂批文穿透。",
        "badges": ["出海警戒", "质量/监管"],
        "biocheck_status": "passed",
        "citation_count": 19,
        "published_at": "2026-12-03 18:00",
        "version_id": "vid_fda_glp1",
        "cover_media_sha256": "innovent_2026_p19",
        "exportable_formats": ["docx"],
    },
    {
        "report_id": "rep_pharm7",
        "topic_id": "topic_pharm7",
        "title": "药学七方向：国内 341 份说明书修订与中药品种保护到期专报",
        "summary": "打通临床药学药物警戒与中药 479 项保护库，助力学院制剂、药理、中药、药事管理多学科协同。",
        "badges": ["药学七向", "BioCheck已核"],
        "biocheck_status": "passed",
        "citation_count": 11,
        "published_at": "2026-12-03 10:20",
        "version_id": "vid_nimodipine_l3",
        "cover_media_sha256": "innovent_2026_p19",
        "exportable_formats": ["docx", "xlsx"],
    },
]

COMPILED_RECIPES = {}
FEEDBACK_LOG = []

SIGNALS = [
    {
        "rank": 1,
        "event_id": "b59bd8b453e0d3eac9bd3a9a354e77fbd5c98db4571351b483ae7ba7035f54b9",
        "object_id": "drug:L1:adebrelimab",
        "object_layer": "L2",
        "company_group": "江苏恒瑞医药股份有限公司",
        "category": "industry",
        "track": "ADC",
        "title": "恒瑞医药（苏州盛迪亚）SHR-8068 联合阿得贝利单抗胆道癌 III 期临床登记（CTR20254313）",
        "source": "cde_ctr",
        "source_tier": "official_structured",
        "result_nature": "fact",
        "biocheck_status": "passed",
        "version_id": "vid_ctr20254313",
        "disclosed_date_cst": "2025-11-03",
        "late_arrival_note": "2026-12-02 补到",
        "evidence_kind": "text",
        "related_media": [],
        "guardrail_note": None,
        "cross_domain_clues": [],
    },
    {
        "rank": 2,
        "event_id": "evt_hkex_innovent_2026_p19",
        "object_id": "org:hkex:01801",
        "object_layer": "org",
        "company_group": "信达生物制药集团",
        "category": "industry",
        "track": "ADC",
        "title": "信达生物 2026 中报披露多款双抗与 ADC 临床后期管线更新（含第 19 页管线原图）",
        "source": "hkex_reports",
        "source_tier": "official_structured",
        "result_nature": "fact",
        "biocheck_status": "passed",
        "version_id": "vid_innovent_p19",
        "disclosed_date_cst": "2026-08-28",
        "late_arrival_note": None,
        "evidence_kind": "image",
        "related_media": [
            {
                "media_sha256": "innovent_2026_p19",
                "page_no": 19,
                "caption": "信达生物 2026 中报第 19 页研发管线全景图",
                "preview_url": "/api/v1/mobile/media/innovent_2026_p19",
            }
        ],
        "guardrail_note": None,
        "cross_domain_clues": [],
    },
    {
        "rank": 3,
        "event_id": "evt_fda_glp1_safety",
        "object_id": "drug:L1:semaglutide",
        "object_layer": "regulatory_doc",
        "company_group": "FDA 官方安全通讯",
        "category": "reg",
        "track": "GLP-1",
        "title": "FDA 发布 GLP-1 受体激动剂安全通讯并更新说明书风险提示",
        "source": "fda_drug_safety",
        "source_tier": "official_structured",
        "result_nature": "fact",
        "biocheck_status": "passed",
        "version_id": "vid_fda_glp1",
        "disclosed_date_cst": "2026-12-03",
        "late_arrival_note": None,
        "evidence_kind": "text",
        "related_media": [],
        "guardrail_note": "同机制线索仅作关注提醒，不断言在研受阻",
        "cross_domain_clues": [
            {
                "result_nature": "clue",
                "algorithm_trigger": "M8_graph_ripple",
                "summary": "顺图 1 跳查出本省同机制在研企业 7 家（可能相关·待核对）",
            }
        ],
    },
    {
        "rank": 4,
        "event_id": "evt_frontier_fb7023",
        "object_id": "org:js:frontier",
        "object_layer": "org",
        "company_group": "前沿生物药业（南京）股份有限公司",
        "category": "rd",
        "track": "ADC",
        "title": "前沿生物双靶点小核酸药物 FB7023 亮相 AHA 2026 国际学术年会",
        "source": "company_news",
        "source_tier": "model_or_media_clue",
        "result_nature": "clue",
        "biocheck_status": "passed",
        "version_id": "vid_frontier_fb7023",
        "disclosed_date_cst": "2026-12-03",
        "late_arrival_note": None,
        "evidence_kind": "image",
        "related_media": [
            {
                "media_sha256": "frontier_aha_2026",
                "page_no": 1,
                "caption": "前沿生物官网 AHA 2026 学术海报配图",
                "preview_url": "/api/v1/mobile/media/frontier_aha_2026",
            }
        ],
        "guardrail_note": "企业官网资讯归为线索层，不写入硬事实图谱",
        "cross_domain_clues": [],
    },
    {
        "rank": 5,
        "event_id": "evt_btk_term_01",
        "object_id": "drug:L1:adebrelimab",
        "object_layer": "L2",
        "company_group": "ClinicalTrials.gov M1 版本差异",
        "category": "rd",
        "track": "风险预警",
        "title": "海外 BTK 抑制剂 III 期临床登记状态变更为 Terminated（终止）",
        "source": "clinicaltrials",
        "source_tier": "official_structured",
        "result_nature": "fact",
        "biocheck_status": "passed",
        "version_id": "vid_btk_term",
        "disclosed_date_cst": "2026-12-04",
        "late_arrival_note": None,
        "evidence_kind": "text",
        "related_media": [],
        "guardrail_note": "临床试验终止不等同于靶点机制失败",
        "cross_domain_clues": [
            {
                "result_nature": "clue",
                "algorithm_trigger": "M8_graph_ripple",
                "summary": "顺图 1 跳提示本省 2 家重点企业存在同靶点在研管线（仅作待核线索）",
            }
        ],
    },
]

OBJECTS_DB = {
    "drug:L1:adebrelimab": {
        "header": {
            "object_id": "drug:L1:adebrelimab",
            "name_cn": "阿得贝利单抗",
            "name_en": "Adebrelimab",
            "object_layer": "L1",
            "modality": "生物药 · 单抗",
            "in_backbone": True,
            "backbone_source": "OptimusKG 3.2 (CC BY-NC-SA 4.0)",
        },
        "layer1_ingredient": {
            "targets": [{"symbol": "CD274", "alias": "PD-L1", "action": "INHIBITOR", "origin": "OptimusKG 3.2"}],
            "pathways": ["PD-L1 expression and PD-1 checkpoint pathway in cancer"],
            "kg_indications_note": "以下适应症为公开底图收录，正式获批请见 L3 上市产品层",
            "kg_indications": ["Extensive-stage small cell lung cancer"],
        },
        "layer2_pipelines": [
            {
                "reg_no": "CTR20254313",
                "phase": "III期",
                "indication": "晚期胆道癌一线治疗（联合 SHR-8068）",
                "sponsor": "苏州盛迪亚生物医药有限公司",
                "company_group": "江苏恒瑞医药股份有限公司",
                "status": "进行中",
                "version_id": "vid_ctr20254313",
            }
        ],
        "layer3_products": [
            {
                "approval_no": "国药准字S20230010",
                "product_name": "阿得贝利单抗注射液（艾瑞利）",
                "dosage_form": "注射液",
                "mah": "苏州盛迪亚生物医药有限公司",
                "manufacturer": "苏州盛迪亚生物医药有限公司",
                "rld": False,
            }
        ],
        "one_hop_graph": {
            "center_node": "阿得贝利单抗",
            "fact_edges": [
                {"target": "靶点 PD-L1", "relation": "TARGET", "line_style": "solid", "result_nature": "fact"},
                {"target": "申办方 苏州盛迪亚", "relation": "SPONSOR", "line_style": "solid", "result_nature": "fact"},
                {"target": "集团 恒瑞医药", "relation": "MEMBER_OF", "line_style": "solid", "result_nature": "fact"},
            ],
            "clue_edges": [
                {"target": "同靶点在研 (线索)", "relation": "PEER_CLUE", "line_style": "dashed", "result_nature": "clue"}
            ],
        },
    },
    "drug:L1:nimodipine": {
        "header": {
            "object_id": "drug:L1:nimodipine",
            "name_cn": "尼莫地平",
            "name_en": "Nimodipine",
            "object_layer": "L1",
            "modality": "化药 · 小分子",
            "in_backbone": True,
            "backbone_source": "OptimusKG 3.2 (CC BY-NC-SA 4.0)",
        },
        "layer1_ingredient": {
            "targets": [{"symbol": "CACNA1C", "alias": "L型钙离子通道", "action": "BLOCKER", "origin": "OptimusKG 3.2"}],
            "pathways": ["Calcium signaling pathway"],
            "kg_indications_note": "公开底图收录，非监管获批清单",
            "kg_indications": ["Subarachnoid hemorrhage"],
        },
        "layer2_pipelines": [
            {"reg_no": "NCT04892102", "phase": "III期", "indication": "动脉瘤性蛛网膜下腔出血改良制剂", "sponsor": "示例申办方", "company_group": "示例集团", "status": "已完成", "version_id": "vid_nimodipine_l3"}
        ],
        "layer3_products": [
            {
                "approval_no": "国药准字H20210001(样板)",
                "product_name": "尼莫地平片",
                "dosage_form": "片剂",
                "mah": "上市许可持有人实体 A（与生产厂严格分栏）",
                "manufacturer": "实际受托生产企业 B（支持同厂批文穿透）",
                "rld": True,
            }
        ],
        "one_hop_graph": {
            "center_node": "尼莫地平 (L1)",
            "fact_edges": [
                {"target": "靶点 CACNA1C", "relation": "BLOCKER", "line_style": "solid", "result_nature": "fact"},
                {"target": "持有人 MAH A", "relation": "MAH", "line_style": "solid", "result_nature": "fact"},
                {"target": "实际生产厂 B", "relation": "MANUFACTURER", "line_style": "solid", "result_nature": "fact"},
            ],
            "clue_edges": [
                {"target": "同厂其他批文 (线索)", "relation": "SAME_FACTORY_CLUE", "line_style": "dashed", "result_nature": "clue"}
            ],
        },
    },
}

PROVENANCE_DB = {
    "vid_ctr20254313": {
        "version_id": "vid_ctr20254313",
        "sha256": "20788aa588c69a1202b92ab9f20af5adc442301d26cb14117d630a999c56c536",
        "biocheck_status": "passed",
        "biocheck_summary": "BioCheck 逐句核验通过 · 100% 命中官方结构化原件",
        "source_tier": "official_structured",
        "source_name": "CDE 药物临床试验登记与信息公示平台 (CTR20254313)",
        "disclosed_date": "2025-11-03",
        "late_arrival_note": "2026-12-02 补到",
        "quoted_excerpt": "申办方：苏州盛迪亚生物医药有限公司（母集团：江苏恒瑞医药股份有限公司）｜药物：SHR-8068注射液、阿得贝利单抗｜适应症：晚期胆道癌一线治疗｜分期：III 期｜状态：进行中。（联系人隐私信息已脱敏）",
        "original_url": "https://www.chinadrugtrials.org.cn/clinicaltrials.searchlistdetail.dhtml?id=04454f9b05694d3f98bed35ddac1910f",
        "related_media": [],
    },
    "vid_innovent_p19": {
        "version_id": "vid_innovent_p19",
        "sha256": "8c91d4a7901f2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a2a7f",
        "biocheck_status": "passed",
        "biocheck_summary": "BioCheck 核验通过 · 已锚定港交所 2026 中报第 19 页原图",
        "source_tier": "official_structured",
        "source_name": "香港交易所披露易 · 信达生物 2026 中期报告 PDF (P19)",
        "disclosed_date": "2026-08-28",
        "late_arrival_note": None,
        "quoted_excerpt": "经 MinerU 3.4 解析提取第 19 页完整研发管线进度表并存入内网 MinIO 桶 bioradar-media，带页码与章节锚点。",
        "original_url": "https://www1.hkexnews.hk/listedco/listconews/sehk/2026/demo_p19.pdf",
        "related_media": [{"media_sha256": "innovent_2026_p19", "page_no": 19, "preview_url": "/api/v1/mobile/media/innovent_2026_p19"}],
    },
    "vid_fda_glp1": {
        "version_id": "vid_fda_glp1",
        "sha256": "91fe20c84b11a01b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4812",
        "biocheck_status": "passed",
        "biocheck_summary": "BioCheck 核验通过 · 事实与同机制线索已结构隔离",
        "source_tier": "official_structured",
        "source_name": "美国 FDA 药品安全通讯（WeKnora safety_vigilance 保底召回）",
        "disclosed_date": "2026-12-03",
        "late_arrival_note": None,
        "quoted_excerpt": "FDA Drug Safety Communication: 更新 GLP-1 受体激动剂特定临床安全风险警示，提醒临床药学与用药监护。",
        "original_url": "https://www.fda.gov/drugs/drug-safety-and-availability",
        "related_media": [],
    },
    "vid_frontier_fb7023": {
        "version_id": "vid_frontier_fb7023",
        "sha256": "44ab79d01f09887766554433221100ffeeddccbbaa9988776655443322110c41",
        "biocheck_status": "passed",
        "biocheck_summary": "已标注「企业官网线索」· 严格隔离于 Atlas 硬事实图谱",
        "source_tier": "model_or_media_clue",
        "source_name": "前沿生物（南京）官网新闻栏目（company_news 日扫）",
        "disclosed_date": "2026-12-03",
        "late_arrival_note": None,
        "quoted_excerpt": "前沿生物宣布自主研发的双靶点小核酸药物 FB7023 亮相 AHA 2026 学术年会。实质配图已过滤二维码后入 MinIO 桶。",
        "original_url": "https://www.frontierbiotech.com/news",
        "related_media": [{"media_sha256": "frontier_aha_2026", "page_no": 1, "preview_url": "/api/v1/mobile/media/frontier_aha_2026"}],
    },
    "vid_btk_term": {
        "version_id": "vid_btk_term",
        "sha256": "55cd89e12f1099887766554433221100aabbccddeeff00112233445566778899",
        "biocheck_status": "passed",
        "biocheck_summary": "BioCheck 已核 · 触发 M1 版本差异 + M8 跨领域 1 跳线索",
        "source_tier": "official_structured",
        "source_name": "ClinicalTrials.gov 增量版本差异对比",
        "disclosed_date": "2026-12-04",
        "late_arrival_note": None,
        "quoted_excerpt": "招募状态由 Recruiting 变更为 Terminated。硬护栏提醒：试验终止不等同于靶点机制失败。",
        "original_url": "https://clinicaltrials.gov/",
        "related_media": [],
    },
    "vid_nimodipine_l3": {
        "version_id": "vid_nimodipine_l3",
        "sha256": "77ef01a23b45c67d89e01f23a45b67c89d01e23f45a67b89c01d23e45f678901",
        "biocheck_status": "passed",
        "biocheck_summary": "BioCheck 已核 · Atlas L3 化学药品目录集三层样板",
        "source_tier": "official_structured",
        "source_name": "国家药审中心 · 化学药品目录集（全量 18,107 条）",
        "disclosed_date": "2026-12-04",
        "late_arrival_note": None,
        "quoted_excerpt": "L3 产品层严格分栏存储上市许可持有人（MAH）与实际生产企业，支撑质量风险同厂批文穿透。",
        "original_url": "https://www.cde.org.cn/",
        "related_media": [],
    },
}


# ===================== v1.1 增补数据（只加不改；全部内存态） =====================
# 内容只基于上面 SIGNALS / REPORTS / OBJECTS_DB / PROVENANCE_DB 里已有的事件和对象；
# “研判”和“撤回”两篇用明显的示例名（示例药业A、示例生产厂B、示例申办方），不是真实企业事件。

SOURCES_FRESH_TO = {
    "cde": "2026-12-05",
    "clinicaltrials": "2026-12-05",
    "fda_warning_letters": "2026-12-04",
    "fda_drug_safety": "2026-12-03",
    "hkex_reports": "2026-12-04",
    "company_news": "2026-12-05",
}


def _coverage(n, d, unit="家企业已认准属地"):
    return {"numerator": n, "denominator": d, "unit": unit, "as_of": "2026-12-06"}


# --- 老接口的可选新字段（在原数据上补，不动原有键） ---
for _t in LIVE_TOPICS:
    _t["subscribed"] = _t["topic_id"] == "topic_frontier"
TOPIC_PUSH = {"topic_frontier": True}

_REPORT_KIND = {"rep_js_rank": "brief", "rep_multitarget": "special", "rep_crl": "brief", "rep_pharm7": "weekly"}
for _r in REPORTS:
    _r["doc_type"] = "report"
    _r["kind"] = _REPORT_KIND.get(_r["report_id"], "special")
    _r["revision"] = 1
    _r["has_correction"] = False

for _v in PROVENANCE_DB.values():
    _v["support_level"] = "stated_done"
    _v["support_note"] = None
PROVENANCE_DB["vid_frontier_fb7023"]["support_level"] = "reported_at_meeting"
PROVENANCE_DB["vid_frontier_fb7023"]["support_note"] = "只是学术年会上的亮相，还没有正式发表或临床登记"


def _cp_label(part):
    return {"original": "原件", "verification": "逐句核查", "mechanism": "机制评价",
            "graph": "关联覆盖", "corroboration": "旁证", "replay": "历史回放",
            "coverage_and_freshness": "覆盖和新鲜度"}.get(part, part)


def _cp(**kw):
    """把握分段：kw 的每项是 部分名=(状态, 说明)。不打总分。"""
    return [{"part": k, "label": _cp_label(k), "state": v[0], "text": v[1]} for k, v in kw.items()]


for _v in PROVENANCE_DB.values():
    _v["confidence_parts"] = _cp(
        original=("ok", "原件可点开，见 original_url"),
        verification=("ok" if _v["biocheck_status"] == "passed" else "pending", _v["biocheck_summary"]),
        corroboration=("missing", "只有这一处来源，没有第二处印证"),
    )

_CIT = {
    "ctr": ("CDE CTR20254313", "官方登记", "official_structured", "vid_ctr20254313", None),
    "inno": ("信达中报 P19", "港交所原图", "official_structured", "vid_innovent_p19", "innovent_2026_p19"),
    "fda": ("FDA 药品安全通讯", "官方公告", "official_structured", "vid_fda_glp1", None),
    "front": ("前沿生物官网", "企业线索", "model_or_media_clue", "vid_frontier_fb7023", "frontier_aha_2026"),
    "btk": ("ClinicalTrials.gov 版本差异", "官方登记", "official_structured", "vid_btk_term", None),
    "l3": ("CDE 化学药品目录集", "官方结构化", "official_structured", "vid_nimodipine_l3", None),
}
_VID_EVENT = {s["version_id"]: s["event_id"] for s in SIGNALS}


def _cit(cid, key, level="stated_done", note=None):
    label, tier, st, vid, media = _CIT[key]
    return {"id": cid, "label": label, "tier": tier, "source_tier": st, "version_id": vid,
            "media_sha256": media, "card_id": _VID_EVENT.get(vid), "support_level": level, "support_note": note}


# --- 正文块 ---
def _h(text, level=1):
    return {"type": "heading", "level": level, "text": text}


def _p(text, nature="fact", cids=None):
    return {"type": "paragraph", "text": text, "nature": nature, "citation_ids": cids or []}


def _ul(*items):
    return {"type": "bullet_list", "items": [{"text": t, "nature": n, "citation_ids": c} for t, n, c in items]}


def _stat(*items):
    return {"type": "stat_row", "items": [
        {"label": a, "value": b, "unit": c, "subtext": d, "citation_ids": e} for a, b, c, d, e in items]}


def _fig(sha, caption, cid):
    return {"type": "figure", "media_sha256": sha, "caption": caption, "citation_id": cid}


def _tbl(columns, rows, caption, cids):
    return {"type": "table", "columns": columns, "rows": rows, "caption": caption, "citation_ids": cids}


def _callout(tone, text):
    return {"type": "callout", "tone": tone, "text": text}


def _cov(text):
    return {"type": "coverage_note", "text": text}


def _jbox(jid):
    return {"type": "judgment_box", "judgment_id": jid}


def _number(blocks):
    out = []
    for i, b in enumerate(blocks, 1):
        nb = {"block_id": f"b{i}"}
        nb.update(b)
        out.append(nb)
    return out


# --- 研判（4 条，状态各不相同） ---
JUDGMENTS = [
    {
        "judgment_id": "jdg_20261206_003",
        "claim": "示例生产厂B 若出现生产质量问题，同厂受托生产的批文存在断供风险（演示示例）",
        "why_flagged": "目录集样板显示该品种的在产厂家只有示例生产厂B 一家",
        "alternatives": ["示例药业A 可能已备有第二供应场地但未公开", "问题可能只涉及其他产线"],
        "falsifiers": ["30 天内企业公告已整改并通过复查", "目录集出现新的生产企业"],
        "review_by": "2027-01-05",
        "state": "tracking",
        "state_history": [
            {"state": "open", "at": "2026-12-06 08:30", "note": "立案"},
            {"state": "tracking", "at": "2026-12-06 08:31", "note": "已推送给关注该专题的 2 人"},
        ],
        "priority": "high",
        "evidence_strength": "single_source",
        "alert_level": "worth_watching_hint",
        "event_key": "evk_demo_plant_b_supply",
        "doc_id": "art_20261206_004",
        "topic_ids": ["topic_alert"],
        "related_report_ids": ["rep_crl"],
    },
    {
        "judgment_id": "jdg_20261203_001",
        "claim": "FDA 在发布 GLP-1 类安全通讯的同时，会要求更新说明书风险提示",
        "why_flagged": "安全通讯通常伴随说明书修订",
        "alternatives": ["可能只更新个别品种的说明书"],
        "falsifiers": ["通讯正文没有任何说明书修订内容"],
        "review_by": "2026-12-10",
        "state": "confirmed",
        "state_history": [
            {"state": "open", "at": "2026-12-03 08:00", "note": "立案"},
            {"state": "tracking", "at": "2026-12-03 08:01", "note": "开始跟踪"},
            {"state": "confirmed", "at": "2026-12-03 18:00", "note": "通讯正文同时更新了说明书风险提示，见原件"},
        ],
        "priority": "normal",
        "evidence_strength": "single_source",
        "alert_level": "alert",
        "event_key": "evk_fda_glp1_safety",
        "doc_id": "art_20261205_003",
        "topic_ids": ["topic_alert"],
        "related_report_ids": ["rep_pharm7"],
    },
    {
        "judgment_id": "jdg_20261204_002",
        "claim": "海外 BTK 试验终止会波及本省同靶点在研管线，使其暂停",
        "why_flagged": "顺图 1 跳提示本省 2 家重点企业存在同靶点在研管线",
        "alternatives": ["试验终止的原因可能和靶点无关"],
        "falsifiers": ["本省同靶点项目的登记状态在复看日前均未出现终止或暂停"],
        "review_by": "2026-12-06",
        "state": "refuted",
        "state_history": [
            {"state": "open", "at": "2026-12-04 09:00", "note": "立案"},
            {"state": "tracking", "at": "2026-12-04 09:01", "note": "开始跟踪"},
            {"state": "refuted", "at": "2026-12-06 09:00", "note": "本省同靶点项目的登记状态均未变化，判断不成立"},
        ],
        "priority": "normal",
        "evidence_strength": "pattern",
        "event_key": "evk_btk_term_01",
        "doc_id": "art_20261204_005",
        "topic_ids": ["topic_frontier"],
        "related_report_ids": ["rep_multitarget"],
    },
    {
        "judgment_id": "jdg_20261203_002",
        "claim": "FB7023 亮相学术年会后，近期会出现对应的临床登记",
        "why_flagged": "企业在年会上公开亮相，往往是临床推进的前奏",
        "alternatives": ["项目可能仍处在临床前阶段，不会很快登记"],
        "falsifiers": ["复看日前药审中心和 ClinicalTrials.gov 都查不到该项目的登记"],
        "review_by": "2026-12-05",
        "state": "expired",
        "state_history": [
            {"state": "open", "at": "2026-12-03 10:00", "note": "立案"},
            {"state": "tracking", "at": "2026-12-03 10:01", "note": "开始跟踪"},
            {"state": "expired", "at": "2026-12-06 08:00", "note": "到期未见下文"},
        ],
        "priority": "normal",
        "evidence_strength": "single_source",
        "event_key": "evk_frontier_fb7023",
        "doc_id": "art_20261203_006",
        "topic_ids": ["topic_frontier"],
        "related_report_ids": ["rep_multitarget"],
    },
]
JUDGMENTS.append({
    # 演示“三栏可缺”：没有 why_flagged、priority、evidence_strength
    "judgment_id": "jdg_20261206_005",
    "claim": "SHR-8068 联合阿得贝利单抗胆道癌 III 期的登记状态在年底前会保持进行中",
    "alternatives": ["登记状态可能因信息更新而变化"],
    "falsifiers": ["登记状态变为暂停、终止或撤回"],
    "review_by": "2026-12-31",
    "state": "corroborated",
    "state_history": [
        {"state": "open", "at": "2026-12-06 08:30", "note": "立案"},
        {"state": "tracking", "at": "2026-12-06 08:31", "note": "开始跟踪"},
        {"state": "corroborated", "at": "2026-12-06 08:40", "note": "登记平台公示页与登记库记录一致，已有旁证"},
    ],
    "event_key": "evk_ctr20254313",
    "doc_id": "art_20261206_001",
    "topic_ids": ["topic_frontier"],
    "related_report_ids": ["rep_js_rank"],
})
JUDGMENT_BY_ID = {j["judgment_id"]: j for j in JUDGMENTS}


def _judgment_out(j, with_doc=True):
    d = copy.deepcopy(j)
    d.pop("related_report_ids", None)
    if not with_doc:
        d.pop("doc_id", None)
        d.pop("topic_ids", None)
    return d


# --- 文稿 ---
def _make_doc(doc_id, doc_type, kind, title, lead, published_at, topic_ids, tags, object_refs, nature_label,
              blocks, citations, confidence_parts, judgment_id=None, corrections=None, revision=1,
              updated_at=None, cover=None, verify_status="passed", unsupported=0, exportable=None):
    blocks = _number(blocks)
    sentences = 0
    for b in blocks:
        if b["type"] == "paragraph":
            sentences += 1
        elif b["type"] == "bullet_list":
            sentences += len(b["items"])
    cards = {c["card_id"] for c in citations if c.get("card_id")}
    originals = {c["version_id"] for c in citations if c.get("version_id")}
    updated_at = updated_at or published_at
    return {
        "doc_id": doc_id, "doc_type": doc_type, "kind": kind, "title": title, "lead": lead,
        "cover_media_sha256": cover, "published_at": published_at, "updated_at": updated_at, "revision": revision,
        "topic_ids": topic_ids, "tags": tags, "object_refs": object_refs, "nature_label": nature_label,
        "verify": {"status": verify_status, "checked_at": updated_at, "checked_sentences": sentences,
                   "unsupported_sentences": unsupported, "allow_auto_publish": True,
                   "mode": "template" if verify_status == "verified_template" else "llm_polished_checked"},
        "confidence_parts": confidence_parts, "blocks": blocks, "citations": citations,
        "judgment": _judgment_out(JUDGMENT_BY_ID[judgment_id], with_doc=False) if judgment_id else None,
        "corrections": corrections or [],
        "based_on": {"cards": len(cards), "originals": len(originals)},
        "exportable_formats": exportable or [],
        "my_mark": None,
    }


_OBJ_ADE = {"object_id": "drug:L1:adebrelimab", "name": "阿得贝利单抗", "object_layer": "L1"}
_OBJ_NIM = {"object_id": "drug:L1:nimodipine", "name": "尼莫地平", "object_layer": "L1"}
_OBJ_INNO = {"object_id": "org:hkex:01801", "name": "信达生物制药集团", "object_layer": "org"}
_OBJ_FRONT = {"object_id": "org:js:frontier", "name": "前沿生物（南京）", "object_layer": "org"}
_OBJ_BTK_EVT = {"object_id": "event:evt_btk_term_01", "name": "海外 BTK 抑制剂 III 期登记终止", "object_layer": "event"}
_OBJ_PLANT_B = {"object_id": "site:demo:plant_b", "name": "示例生产厂B", "object_layer": "site"}

ARTICLES = {}


def _add_article(doc):
    ARTICLES[doc["doc_id"]] = doc


_add_article(_make_doc(
    "art_20261206_001", "article", "news",
    "恒瑞 SHR-8068 联合阿得贝利单抗胆道癌三期已在药审中心登记",
    "苏州盛迪亚登记的 SHR-8068 联合阿得贝利单抗晚期胆道癌一线三期试验，登记状态为进行中。",
    "2026-12-06 08:30", ["topic_frontier"], ["ADC", "三期"], [_OBJ_ADE], "mixed",
    [
        _p("苏州盛迪亚生物医药有限公司（母集团：江苏恒瑞医药股份有限公司）在药审中心登记了 SHR-8068 注射液联合阿得贝利单抗用于晚期胆道癌一线治疗的 III 期试验，登记号 CTR20254313，状态为进行中。",
           "fact", ["c1"]),
        _stat(("分期", "III", "期", "晚期胆道癌一线", ["c1"]),
              ("状态", "进行中", "", "登记平台显示", ["c1"]),
              ("公示日期", "2025-11-03", "", "2026-12-02 补到", ["c1"])),
        _p("登记信息写有预计主要终点完成的时间在 2026 年 12 月，这只是登记时的计划，是否按期要看后续登记更新。",
           "clue", ["c2"]),
        _cov("只统计药审中心登记平台已公示的记录，联系人信息已脱敏。"),
        _jbox("jdg_20261206_005"),
    ],
    [_cit("c1", "ctr"),
     _cit("c2", "ctr", "stated_plan", "登记只写了预计完成时间，是否按期要看后续登记")],
    _cp(original=("ok", "1 份官方登记原件，可点开"),
        verification=("ok", "2 句全部有依据"),
        mechanism=("missing", "这条不涉及机制"),
        graph=("partial", "同靶点在研项目只是线索，还没有逐个人工核对"),
        corroboration=("missing", "目前只有登记库一处来源"),
        coverage_and_freshness=("partial", "药审中心登记采到 2026-12-05，只统计已公示的记录"),
        replay=("missing", "这类提示还没做过历史回放")),
    judgment_id="jdg_20261206_005",
))

_add_article(_make_doc(
    "art_20261206_002", "article", "news",
    "信达生物 2026 中报更新后期管线，第 19 页有管线全景图",
    "信达生物 2026 中报披露多款双抗与 ADC 临床后期管线更新，原图可直接查看。",
    "2026-12-06 08:10", ["topic_frontier"], ["ADC", "双抗"], [_OBJ_INNO], "fact_report",
    [
        _p("信达生物 2026 年中期报告披露了多款双抗与 ADC 临床后期管线的更新，第 19 页是完整的研发管线进度表。",
           "fact", ["c1"]),
        _fig("innovent_2026_p19", "信达生物 2026 中报第 19 页研发管线全景图", "c1"),
        _tbl(["项目", "靶点/类型", "阶段"],
             [["IBI363", "PD-1/IL-2α", "III 期"], ["IBI343", "CLDN18.2 ADC", "III 期"]],
             "据第 19 页管线图摘录两项", ["c1"]),
        _ul(("中报披露日期为 2026-08-28", "fact", ["c1"]),
            ("管线图已解析后存入受控图库，可点图片放大", "fact", ["c1"])),
        _cov("表格按管线图原样摘录，没有二次计算。"),
    ],
    [_cit("c1", "inno")],
    _cp(original=("ok", "1 份港交所原件，页图可点开"),
        verification=("ok", "3 句全部有依据"),
        mechanism=("missing", "这条不涉及机制"),
        corroboration=("pending", "公司公告层面的第二处印证还在等待")),
    cover="innovent_2026_p19",
))

_add_article(_make_doc(
    "art_20261205_003", "article", "alert",
    "FDA 发布 GLP-1 受体激动剂安全通讯，说明书风险提示同步更新",
    "官方安全通讯更新了 GLP-1 受体激动剂的特定风险警示，请对照在用说明书核对。",
    "2026-12-05 18:00", ["topic_alert"], ["GLP-1", "安全通讯"], [{"object_id": "drug:L1:semaglutide", "name": "司美格鲁肽", "object_layer": "L1"}],
    "mixed",
    [
        _callout("warn", "这是官方安全提示的转述，不构成用药建议；请以官方原文和在用说明书为准。"),
        _p("FDA 发布药品安全通讯，更新 GLP-1 受体激动剂的特定临床安全风险警示，并同步更新说明书风险提示。",
           "fact", ["c1"]),
        _p("顺图 1 跳查出本省同机制在研企业 7 家，可能相关，待核对。同机制线索只作关注提醒，不断言在研受阻。",
           "clue", ["c2"]),
        _jbox("jdg_20261203_001"),
    ],
    [_cit("c1", "fda"),
     _cit("c2", "fda", "inferred", "同机制关系是图谱推出来的，不是通讯原文写的")],
    _cp(original=("ok", "1 份官方通讯，可点开"),
        verification=("ok", "2 句全部有依据"),
        graph=("partial", "同机制企业 7 家是线索，还没有人工核对"),
        corroboration=("missing", "只有 FDA 一处来源"),
        coverage_and_freshness=("ok", "FDA 药品安全通讯采到 2026-12-03"),
        replay=("missing", "这类提示还没做过历史回放")),
    judgment_id="jdg_20261203_001", updated_at="2026-12-05 18:00",
))

_add_article(_make_doc(
    "art_20261206_004", "article", "judgment",
    "示例生产厂B 若出现质量问题，同厂批文有断供风险（演示示例）",
    "目录集样板里，某品种的在产厂家只有一家，这家一旦出问题就没有替补。",
    "2026-12-06 08:30", ["topic_alert"], ["同厂批文", "研判"], [_OBJ_NIM, _OBJ_PLANT_B], "judgment_note",
    [
        _callout("info", "本文中的企业名称是演示用的示例名，不是真实企业事件。"),
        _h("事实部分", 2),
        _p("目录集样板显示，尼莫地平片的上市许可持有人（示例药业A）和实际受托生产企业（示例生产厂B）分栏登记，两者不是同一家。",
           "fact", ["c1"]),
        _tbl(["品种", "持有人", "生产企业"], [["尼莫地平片（样板）", "示例药业A", "示例生产厂B"]],
             "目录集样板分栏结果", ["c1"]),
        _h("判断部分", 2),
        _p("如果示例生产厂B 的生产出现问题，同厂受托生产的其他批文也可能受影响。这是由分栏结构推出来的判断，不是原文写的。",
           "judgment", ["c2"]),
        _jbox("jdg_20261206_003"),
    ],
    [_cit("c1", "l3"),
     _cit("c2", "l3", "inferred", "由持有人和生产厂分栏推出同厂风险，原文没有这句话")],
    _cp(original=("ok", "1 份目录集样板原件，可点开"),
        verification=("ok", "3 句全部有依据"),
        graph=("partial", "同厂其他批文只是线索，还没有逐个核对"),
        corroboration=("missing", "目前只有目录集一处来源"),
        replay=("unreplayed", "这类提示还没做过历史回放")),
    judgment_id="jdg_20261206_003",
))

_add_article(_make_doc(
    "art_20261204_005", "article", "news",
    "海外 BTK 抑制剂 III 期登记状态变更为终止",
    "ClinicalTrials.gov 登记显示，一项海外 BTK 抑制剂 III 期试验的招募状态变更为 Terminated。",
    "2026-12-04 09:00", ["topic_frontier"], ["BTK", "风险预警"], [_OBJ_BTK_EVT], "mixed",
    [
        _callout("warn", "试验终止不等同于靶点机制失败，只说明这项试验停了。"),
        _p("ClinicalTrials.gov 登记显示，一项海外 BTK 抑制剂 III 期试验的招募状态由 Recruiting 变更为 Terminated。",
           "fact", ["c1"]),
        _p("顺图 1 跳提示本省 2 家重点企业存在同靶点在研管线，仅作待核线索。", "clue", ["c2"]),
        _jbox("jdg_20261204_002"),
    ],
    [_cit("c1", "btk"),
     _cit("c2", "btk", "inferred", "同靶点关系是图谱推出来的，登记原文没有写")],
    _cp(original=("ok", "1 份登记版本差异原件，可点开"),
        verification=("ok", "2 句全部有依据"),
        graph=("partial", "同靶点本省企业 2 家，只是线索"),
        corroboration=("missing", "只有登记库一处来源")),
    judgment_id="jdg_20261204_002", revision=2, updated_at="2026-12-06 09:10",
    corrections=[{
        "revision": 2, "at": "2026-12-06 09:10", "type": "correction",
        "summary": "“靶点机制被否定”更正为“试验终止不等同于靶点机制失败”",
        "before": "该试验终止，说明 BTK 靶点机制被否定",
        "after": "试验终止不等同于靶点机制失败，只说明这项试验停了",
        "reason": "原稿措辞超出了登记原文能支持的范围",
    }],
))

_add_article(_make_doc(
    "art_20261203_006", "article", "news",
    "前沿生物双靶点小核酸药物 FB7023 亮相 AHA 2026",
    "企业官网称 FB7023 亮相国际学术年会，目前只是线索，还没有登记或发表。",
    "2026-12-03 10:00", ["topic_frontier"], ["小核酸", "线索"], [_OBJ_FRONT], "mixed",
    [
        _callout("info", "企业官网资讯归为线索层，不写入硬事实图谱。"),
        _p("前沿生物（南京）官网宣布，自主研发的双靶点小核酸药物 FB7023 亮相 AHA 2026 学术年会。",
           "clue", ["c1"]),
        _fig("frontier_aha_2026", "前沿生物官网 AHA 2026 学术海报配图", "c1"),
        _jbox("jdg_20261203_002"),
    ],
    [_cit("c1", "front", "reported_at_meeting", "只是学术年会上的亮相，还没有正式发表或临床登记")],
    _cp(original=("ok", "1 份企业官网页面，可点开"),
        verification=("pending", "官网资讯只作线索，没有逐句核查到官方登记"),
        corroboration=("missing", "没有官方登记或公告印证"),
        replay=("missing", "这类提示还没做过历史回放")),
    judgment_id="jdg_20261203_002", cover="frontier_aha_2026", verify_status="pending",
))

_add_article(_make_doc(
    "art_20261204_007", "article", "news",
    "示例申办方 尼莫地平改良制剂三期已完成（演示示例，已撤回）",
    "本文因企业归属有误已撤回，保留供读过的人查看。",
    "2026-12-04 15:00", ["topic_pharm7"], ["示例", "已撤回"], [_OBJ_NIM], "fact_report",
    [
        _p("示例集团旗下示例申办方的尼莫地平改良制剂（NCT04892102）III 期试验，状态显示为已完成。",
           "fact", ["c1"]),
    ],
    [_cit("c1", "l3")],
    _cp(original=("ok", "1 份原件，可点开"),
        verification=("missing", "撤回后不再核查")),
    revision=3, updated_at="2026-12-05 11:25", verify_status="flagged", unsupported=1,
    corrections=[{
        "revision": 2, "at": "2026-12-05 11:20", "type": "withdrawal",
        "summary": "本文已撤回：登记记录的企业归属有误",
        "before": "示例申办方的改良制剂三期已完成",
        "after": "本文撤回，不再提供结论",
        "reason": "引用的登记记录属于另一家申办方，归属错误",
    }, {
        "revision": 3, "at": "2026-12-05 11:25", "type": "terminal_closure",
        "summary": "这条线到此结案：登记已撤回，不再更新",
        "before": "状态：招募中；累计推迟 973 天",
        "after": "状态：已撤回；不再更新",
        "reason": "登记库显示试验已撤回",
    }],
))

_add_article(_make_doc(
    "art_20261206_008", "article", "correction",
    "关于《海外 BTK 抑制剂 III 期登记状态变更为终止》的更正说明",
    "原稿“靶点机制被否定”的说法超出登记原文，已更正。",
    "2026-12-06 09:10", ["topic_frontier"], ["更正说明"], [_OBJ_BTK_EVT], "fact_report",
    [
        _p("12 月 4 日刊发的 BTK 抑制剂 III 期登记状态一文，把试验终止写成靶点机制被否定，登记原文不支持这一说法，现予更正。",
           "fact", ["c1"]),
        _tbl(["项目", "原稿", "更正后"],
             [["试验终止的含义", "靶点机制被否定", "只说明这项试验停了，不等同于靶点机制失败"]],
             "更正前后对照", ["c1"]),
    ],
    [_cit("c1", "btk")],
    _cp(original=("ok", "1 份登记版本差异原件，可点开"), verification=("ok", "1 句全部有依据，按固定模板生成"),
        replay=("missing", "这类提示还没做过历史回放")),
    verify_status="verified_template",
))

# ===================== v1.2 增补：标签与社媒评议（只加可选字段，不动已有的） =====================
# 说明：下面所有社媒作者、账号、帖子链接、原文都是明显虚构的占位，不是真实的人或帖子。
def _tag(tag_id, kind, label):
    return {"tag_id": tag_id, "kind": kind, "label": label}


T_HENGRUI = _tag("org:js:hengrui", "org", "江苏恒瑞医药")
T_INNO = _tag("org:hkex:01801", "org", "信达生物")
T_FRONT = _tag("org:js:frontier", "org", "前沿生物（南京）")
T_PHARMA_A = _tag("org:demo:pharma_a", "org", "示例药业A")
T_ADE = _tag("drug:L1:adebrelimab", "drug", "阿得贝利单抗")
T_SEMA = _tag("drug:L1:semaglutide", "drug", "司美格鲁肽")
T_NIM = _tag("drug:L1:nimodipine", "drug", "尼莫地平")
T_PDL1 = _tag("target:CD274", "target", "PD-L1")
T_PD1 = _tag("target:PDCD1", "target", "PD-1")
T_CLDN = _tag("target:CLDN18", "target", "CLDN18.2")
T_GLP1R = _tag("target:GLP1R", "target", "GLP-1R")
T_BTK = _tag("target:BTK", "target", "BTK")
T_IND_T2D = _tag("indication:MONDO_0005148", "indication", "2 型糖尿病")
T_MOD_ADC = _tag("modality:adc", "modality", "抗体偶联药物")
T_MOD_BI = _tag("modality:bispecific", "modality", "双特异性抗体")
T_MOD_SIRNA = _tag("modality:sirna", "modality", "小核酸")
T_EV_REG = _tag("event:trial_registered", "event_type", "试验登记")
T_EV_SAFE = _tag("event:safety_communication", "event_type", "安全通讯")
T_EV_TERM = _tag("event:trial_terminated", "event_type", "试验终止")
T_EV_READ = _tag("event:clinical_readout", "event_type", "临床数据披露")
T_EV_NDA = _tag("event:nda_accepted", "event_type", "上市申请受理")


def _comm(cid, name, handle, platform, tier, posted_at, url, quote, points, stance, image=False):
    return {"commentary_id": cid, "author_name": name, "author_handle": handle, "platform": platform,
            "account_tier": tier, "posted_at": posted_at, "source_url": url, "quote_original": quote,
            "points_zh": points, "stance": stance, "has_image_unread": image,
            "verify_status": "opinion_extracted_unverified"}


def _comm_block(c):
    b = {"type": "expert_commentary"}
    b.update(c)
    return b


def _lead_block(lead):
    b = {"type": "lead_notice"}
    b.update(lead)
    return b


def _append_blocks(doc, blocks):
    n = len(doc["blocks"])
    for i, b in enumerate(blocks, 1):
        nb = {"block_id": f"b{n + i}"}
        nb.update(b)
        doc["blocks"].append(nb)


# 每篇推文的标签、栏目、卡片类型（已有 8 篇）
_V12_META = {
    "art_20261206_001": dict(column="clinical", card="fact", unlinked=["SHR-8068", "晚期胆道癌"],
                             tags=[T_HENGRUI, T_ADE, T_PDL1, T_EV_REG]),
    "art_20261206_002": dict(column="industry", card="fact", unlinked=["IBI363", "IBI343"],
                             tags=[T_INNO, T_PD1, T_CLDN, T_MOD_ADC, T_MOD_BI]),
    "art_20261205_003": dict(column="regulatory", card="fact", unlinked=[],
                             tags=[T_SEMA, T_GLP1R, T_IND_T2D, T_EV_SAFE]),
    "art_20261206_004": dict(column="regulatory", card="judgment", unlinked=[],
                             tags=[T_PHARMA_A, T_NIM]),
    "art_20261204_005": dict(column="clinical", card="fact", unlinked=[],
                             tags=[T_BTK, T_EV_TERM]),
    "art_20261203_006": dict(column="research", card="fact", unlinked=["FB7023"],
                             tags=[T_FRONT, T_MOD_SIRNA, T_EV_READ]),
    "art_20261204_007": dict(column="clinical", card="fact", unlinked=[], tags=[T_NIM]),
    "art_20261206_008": dict(column="clinical", card="fact", unlinked=[], tags=[T_BTK, T_EV_TERM]),
}

# 文字标签：“药学与质量”视图（首页“药学”页签用）
ARTICLES["art_20261206_004"]["tags"].append("药学与质量")
ARTICLES["art_20261204_007"]["tags"].append("药学与质量")

_V12_COMMENTARY = {
    "art_20261206_001": [
        _comm("cmt_001_1", "示例专家甲", "@example_expert_a", "x", "expert", "2026-12-06 10:05",
              "https://example.org/post/1", "（示例原文）登记信息和公司此前披露的方向是吻合的。",
              ["认为登记内容与此前披露的方向一致", "提醒这只是登记，不是结果"], "support"),
        _comm("cmt_001_2", "示例媒体乙", "@example_media_b", "bluesky", "media", "2026-12-06 11:20",
              "https://example.org/post/2", "（示例原文）预计完成时间只是计划，后面可能改。",
              ["指出预计完成时间只是登记时的计划", "建议等登记更新后再判断进度"], "question"),
        _comm("cmt_001_3", "示例专家丙", "@example_expert_c", "x", "expert", "2026-12-06 13:40",
              "https://example.org/post/3", "（示例原文）同类联合方案在别的瘤种里也有登记，可以对照。",
              ["补充说同类联合方案在其他瘤种也有登记", "可作对照，但不能直接外推"], "supplement"),
    ],
    "art_20261205_003": [
        _comm("cmt_003_1", "示例官方快讯号", "@example_official_fast", "x", "official_fast", "2026-12-05 18:30",
              "https://example.org/post/4", "（示例原文）安全通讯已发布，说明书同步更新。",
              ["快讯转述通讯已发布", "提到说明书风险提示同步更新"], "supplement"),
    ],
    "art_20261204_005": [
        _comm("cmt_005_1", "示例专家丁", "@example_expert_d", "bluesky", "expert", "2026-12-04 12:10",
              "https://example.org/post/5", "（示例原文）见图：终止原因栏写的是申办方决定。",
              ["帖子配图里提到终止原因是申办方决定（要点没有读图，只据正文）", "认为不宜读成机制失败"], "supplement", True),
        _comm("cmt_005_2", "示例媒体戊", "@example_media_e", "x", "media", "2026-12-04 14:00",
              "https://example.org/post/6", "（示例原文）终止原因登记里没写清楚，还要等公告。",
              ["指出登记里终止原因写得不清楚", "建议等企业公告"], "question"),
    ],
}
_V12_COMM_STATS = {
    "art_20261206_001": (1, 3, 0),
    "art_20261205_003": (1, 1, 4),
    "art_20261204_005": (1, 2, 0),
}
_V12_NEW_COMM = {"art_20261206_001": 2, "art_20261205_003": 1}  # 用户上次看之后新增的评议条数

for _id, _m in _V12_META.items():
    _a = ARTICLES[_id]
    _a["entity_tags"] = _m["tags"]
    _a["unlinked_mentions"] = _m["unlinked"]
    _a["column_code"] = _m["column"]
    _a["card_kind"] = _m["card"]
    _cm = _V12_COMMENTARY.get(_id, [])
    if _cm:
        _append_blocks(_a, [_comm_block(c) for c in _cm])
    _pc, _nc, _fc = _V12_COMM_STATS.get(_id, (_a["based_on"]["originals"], 0, 0))
    _a["commentary_stats"] = {"primary_source_count": _pc, "commentator_count": _nc, "folded_mention_count": _fc}

# --- 两条线索卡（社媒独有，还没有官方来源证实） ---
_LEAD1_COMM = _comm("cmt_009_1", "示例专家甲", "@example_expert_a", "x", "expert", "2026-12-03 18:10",
                    "https://example.org/post/7", "（示例原文）听说这个联合方案的三期已经在药审中心挂出来了。",
                    ["称这个联合方案的三期已在药审中心挂出", "没有给出登记号"], "support")
_LEAD1 = {
    "claim_zh": "社媒称恒瑞 SHR-8068 联合阿得贝利单抗胆道癌三期已在药审中心登记",
    "claimed_by": "示例专家甲（@example_expert_a）",
    "unverified_note": "示例专家甲的说法，发出时未经官方证实",
    "alternatives": ["可能是把另一项登记记错了", "可能说的是计划，不是已经登记"],
    "confirm_if": "药审中心登记平台出现对应登记号，状态为进行中",
    "refute_if": "复看日前登记平台查不到，且企业没有任何公告",
    "promoted_to_card_id": SIGNALS[0]["event_id"],
    "lead_days": 3,
}
_add_article(_make_doc(
    "art_20261203_009", "article", "news",
    "社媒线索：恒瑞联合方案胆道癌三期或已登记（12-06 官方登记已证实）",
    "12 月 3 日有社媒说这项三期已登记，当时没有官方来源；12 月 6 日药审中心登记出现，比官方早 3 天。",
    "2026-12-03 18:20", ["topic_frontier"], ["线索", "三期"], [_OBJ_ADE], "judgment_note",
    [
        _callout("warn", "这是社媒上的说法，发出时未经官方证实。"),
        _p("12 月 3 日，示例专家甲在社媒上称，苏州盛迪亚的 SHR-8068 联合阿得贝利单抗胆道癌三期已在药审中心登记，没有给出登记号。",
           "clue", []),
        _p("12 月 6 日，药审中心登记平台出现登记号 CTR20254313，状态为进行中，与这条说法相符。", "fact", ["c1"]),
    ],
    [_cit("c1", "ctr")],
    _cp(original=("ok", "1 份官方登记原件，可点开；社媒说法本身没有官方来源"),
        verification=("pending", "社媒部分是观点摘录，未核实"),
        corroboration=("ok", "后来被官方登记证实"),
        replay=("missing", "这类线索还没做过历史回放")),
    verify_status="pending",
))
_add_article(_make_doc(
    "art_20261206_010", "article", "news",
    "社媒线索：示例药业A 尼莫地平改良制剂或已递交上市申请（未经官方证实）",
    "有社媒称示例药业A 已递交上市申请，药审中心登记平台暂时查不到，目前只是线索。",
    "2026-12-06 21:40", ["topic_pharm7"], ["线索", "药学与质量"], [_OBJ_NIM], "judgment_note",
    [
        _callout("warn", "这是社媒上的说法，目前没有官方来源证实。"),
        _p("12 月 6 日晚，示例媒体乙在社媒上称，示例药业A 的尼莫地平改良制剂已向药审中心递交上市申请。药审中心登记平台目前查不到对应受理记录。",
           "clue", []),
    ],
    [],
    _cp(original=("missing", "没有官方原件"),
        verification=("pending", "社媒说法是观点摘录，未核实"),
        corroboration=("missing", "没有第二处印证")),
    verify_status="pending",
))
_LEAD2_COMM = _comm("cmt_010_1", "示例媒体乙", "@example_media_b", "bluesky", "media", "2026-12-06 21:30",
                    "https://example.org/post/8", "（示例原文）据说改良制剂的上市申请已经递上去了。",
                    ["称改良制剂的上市申请已递交", "没有给出受理号"], "support")
_LEAD2 = {
    "claim_zh": "社媒称示例药业A 的尼莫地平改良制剂已向药审中心递交上市申请",
    "claimed_by": "示例媒体乙（@example_media_b）",
    "unverified_note": "示例媒体乙的说法，未经官方证实",
    "alternatives": ["可能只是递交了沟通交流申请，不是上市申请", "可能已递交但受理号还没公示"],
    "confirm_if": "药审中心登记平台出现该品种的上市申请受理记录",
    "refute_if": "复看日前查不到受理记录，且企业公告否认",
    "promoted_to_card_id": None,
    "lead_days": None,
}
for _id, _lead, _cm, _tags, _col in (
        ("art_20261203_009", _LEAD1, _LEAD1_COMM, [T_HENGRUI, T_ADE, T_PDL1, T_EV_REG], "frontline"),
        ("art_20261206_010", _LEAD2, _LEAD2_COMM, [T_PHARMA_A, T_NIM, T_EV_NDA], "frontline")):
    _a = ARTICLES[_id]
    _append_blocks(_a, [_lead_block(_lead), _comm_block(_cm)])
    _a["entity_tags"] = _tags
    _a["unlinked_mentions"] = ["晚期胆道癌"] if _id == "art_20261203_009" else []
    _a["column_code"] = _col
    _a["card_kind"] = "lead"
    _a["commentary_stats"] = {"primary_source_count": 1 if _id == "art_20261203_009" else 0,
                              "commentator_count": 1, "folded_mention_count": 0}

def _commentary_count(a):
    return sum(1 for b in a["blocks"] if b["type"] == "expert_commentary")


# 标签注册表：tag_id -> 标签（从卡上收集，N10、N11 用）。tag_id 只当不透明字符串。
TAG_REG = {}
for _a in ARTICLES.values():
    for _t in _a.get("entity_tags", []):
        TAG_REG.setdefault(_t["tag_id"], _t)
COLUMN_CODES = ["regulatory", "industry", "clinical", "research", "frontline"]
TAG_KIND_BY_PREFIX = {"org": "org", "drug": "drug", "target": "target", "indication": "indication",
                      "modality": "modality", "event": "event_type"}


def _tag_arts(tag_id, column=None):
    arts = [a for a in ARTICLES.values() if any(t["tag_id"] == tag_id for t in a.get("entity_tags", []))
            and (not column or a.get("column_code") == column)]
    return sorted(arts, key=lambda a: a["published_at"], reverse=True)


def _tag_obj(tag_id):
    t = TAG_REG.get(tag_id)
    if t:
        return dict(t)
    return {"tag_id": tag_id, "kind": TAG_KIND_BY_PREFIX.get(tag_id.split(":", 1)[0]), "label": None}


def build_tag_summary(tag_id):
    tag = _tag_obj(tag_id)
    arts = _tag_arts(tag_id)
    counts = {c: 0 for c in COLUMN_CODES}
    for a in arts:
        counts[a["column_code"]] = counts.get(a["column_code"], 0) + 1
    data = {"tag": tag, "blocks": [], "counts_by_column": counts, "computed_at": "2026-12-07 06:00",
            "source": "deterministic"}
    if tag["kind"] not in ("org", "drug", "target") or not arts:
        return data, "summary_unavailable", "这类标签暂时没有概况卡，按“暂无概况”显示；下面的同类流照常。"
    src = {"org": "上游 facts_fetch(mode=profile) 的企业档案", "drug": "上游 facts_fetch(mode=profile) 的药品档案",
           "target": "上游 scope_slice(entity_type=target) 的圈选结果"}[tag["kind"]]
    ncols = sum(1 for v in counts.values() if v)
    blocks = [
        _stat(("相关内容", str(len(arts)), "条", "本地同类卡", []),
              ("最近一条", arts[0]["published_at"][:10], "", "发布日期", []),
              ("涉及栏目", str(ncols), "个", "分布见 counts_by_column", [])),
        _p(f"{tag['label']}：本地共有 {len(arts)} 条相关内容。概况取自{src}（Mock 里用本地示例代替）。", "fact", []),
        _ul(*[(a["title"], "fact" if a["card_kind"] != "lead" else "clue", []) for a in arts[:3]]),
        _cov("概况由程序按定时任务预先算好，不是大模型写的，也不是点开时现算的；数字原样显示。"),
    ]
    data["blocks"] = _number(blocks)
    return data, "normal", "概况每天早上预先算好一次，只统计本地已入库的卡。"


# 文稿 ID -> 对应 v1.0 SIGNALS 事件（用于 pulse 里补 doc_id/headline/lead）
EVENT_DOC = {
    SIGNALS[0]["event_id"]: "art_20261206_001",
    SIGNALS[1]["event_id"]: "art_20261206_002",
    SIGNALS[2]["event_id"]: "art_20261205_003",
    SIGNALS[3]["event_id"]: "art_20261203_006",
    SIGNALS[4]["event_id"]: "art_20261204_005",
}

# --- 研报详情（4 篇现有研报） ---
REPORT_DOCS = {}


def _add_report(rep_id, **kw):
    r = next(x for x in REPORTS if x["report_id"] == rep_id)
    extra = {k: kw.pop(k) for k in ("authored_by", "recipe_id") if k in kw}
    doc = _make_doc(rep_id, "report", r["kind"], r["title"], r["summary"], r["published_at"], [r["topic_id"]],
                    [b for b in r["badges"]], kw.pop("object_refs"), kw.pop("nature_label"),
                    kw.pop("blocks"), kw.pop("citations"), kw.pop("confidence_parts"),
                    cover=r["cover_media_sha256"], exportable=list(r["exportable_formats"]), **kw)
    doc["authored_by"] = extra.get("authored_by", "expert")
    if "recipe_id" in extra:
        doc["recipe_id"] = extra["recipe_id"]
    REPORT_DOCS[rep_id] = doc


_add_report(
    "rep_js_rank", object_refs=[_OBJ_ADE, _OBJ_INNO], nature_label="fact_report", authored_by="expert",
    blocks=[
        _h("一、说明"),
        _p("本期只引用已核的原件事实；各省位次数字以态势页为准，本文不自行排名。", "fact", []),
        _h("二、CDE 受理维度"),
        _p("江苏恒瑞（苏州盛迪亚）的 SHR-8068 联合阿得贝利单抗胆道癌 III 期已在药审中心登记（CTR20254313），状态为进行中。",
           "fact", ["c1"]),
        _h("三、海外临床推进维度"),
        _p("海外一项 BTK 抑制剂 III 期试验的登记状态变更为 Terminated。", "fact", ["c2"]),
        _callout("warn", "试验终止不等同于靶点机制失败。"),
        _h("四、突破性认定维度"),
        _p("本期没有已核的突破性认定条目，所以这一维度不做对比。", "clue", []),
        _tbl(["维度", "本期已核事件", "来源"],
             [["CDE 受理", "SHR-8068 联合阿得贝利单抗胆道癌 III 期登记", "CDE CTR20254313"],
              ["海外临床推进", "BTK 抑制剂 III 期登记状态变更为终止", "ClinicalTrials.gov 版本差异"],
              ["突破性认定", "本期暂无已核条目", "—"]],
             "三个维度本期可引用的已核事件", ["c1", "c2"]),
        _cov("只统计已认准属地的 31 家企业（共 43 家），未认准的单列，不计入对比。"),
    ],
    citations=[_cit("c1", "ctr"), _cit("c2", "btk")],
    confidence_parts=_cp(original=("ok", "2 份官方原件，均可点开"), verification=("ok", "4 句全部有依据"),
                         graph=("partial", "只覆盖已认准属地的 31/43 家"),
                         corroboration=("missing", "每个维度只有一处来源"),
                         coverage_and_freshness=("partial", "药审中心采到 2026-12-05，临床试验登记采到 2026-12-05；属地认定 31/43"),
                         replay=("missing", "这类内参还没做过历史回放")),
)

_add_report(
    "rep_multitarget", object_refs=[_OBJ_INNO, _OBJ_FRONT], nature_label="mixed", authored_by="recipe",
    recipe_id="rcp_multitarget_demo",
    blocks=[
        _h("一、后期管线"),
        _p("信达生物 2026 中报第 19 页披露的后期管线里，IBI363（PD-1/IL-2α）和 IBI343（CLDN18.2 ADC）均已处于 III 期。",
           "fact", ["c1"]),
        _fig("innovent_2026_p19", "信达生物 2026 中报第 19 页研发管线全景图", "c1"),
        _h("二、小核酸线索"),
        _p("前沿生物（南京）官网称双靶点小核酸药物 FB7023 亮相 AHA 2026，目前只是线索。", "clue", ["c2"]),
        _h("三、风险提示"),
        _stat(("登记状态变化", "Terminated", "", "BTK 抑制剂 III 期，海外登记", ["c3"])),
        _ul(("试验终止不等同于靶点机制失败", "fact", ["c3"]),
            ("本省同靶点在研管线只作待核线索", "clue", ["c3"])),
        _cov("本专题由配方自动生成；严格区分骨架内和骨架外在研项目，骨架外的一律不进事实。"),
    ],
    citations=[_cit("c1", "inno"), _cit("c2", "front", "reported_at_meeting", "只是学术年会上的亮相，还没有正式发表或登记"),
               _cit("c3", "btk")],
    confidence_parts=_cp(original=("ok", "3 份原件，均可点开"), verification=("partial", "FB7023 一句只作线索，没有逐句核查到官方登记"),
                         mechanism=("missing", "这个专题没做机制评价"),
                         graph=("partial", "同靶点企业只是线索，还没有逐个人工核对"),
                         replay=("missing", "这个专题还没做过历史回放")),
)

_add_report(
    "rep_crl", object_refs=[_OBJ_NIM, _OBJ_PLANT_B], nature_label="mixed", authored_by="mixed",
    judgment_id="jdg_20261206_003",
    blocks=[
        _h("一、同厂批文穿透"),
        _p("目录集样板把上市许可持有人和实际受托生产企业分栏登记，尼莫地平片的持有人是示例药业A，生产企业是示例生产厂B（演示示例）。",
           "fact", ["c1"]),
        _h("二、官方安全通讯"),
        _p("FDA 近期发布了 GLP-1 受体激动剂安全通讯，属于官方安全提示。", "fact", ["c2"]),
        _h("三、研判"),
        _jbox("jdg_20261206_003"),
        _cov("本篇的企业名称为演示示例名；完整回应函共性卡点的统计口径以专题页说明为准。"),
    ],
    citations=[_cit("c1", "l3"), _cit("c2", "fda")],
    confidence_parts=_cp(original=("ok", "2 份原件，均可点开"), verification=("ok", "2 句全部有依据"),
                         graph=("partial", "同厂其他批文是线索，还没有逐个核对"),
                         replay=("missing", "这类内参还没做过历史回放")),
)

_add_report(
    "rep_pharm7", object_refs=[_OBJ_NIM], nature_label="fact_report", authored_by="expert",
    blocks=[
        _h("一、说明书与药物警戒"),
        _p("FDA 发布 GLP-1 受体激动剂安全通讯并更新说明书风险提示，可供临床药学做用药监护参考。", "fact", ["c1"]),
        _h("二、目录集三层样板"),
        _p("化学药品目录集把持有人和生产企业严格分栏存储，是同厂批文穿透的基础。", "fact", ["c2"]),
        _ul(("尼莫地平片已完成三层样板核验", "fact", ["c2"]),
            ("安全通讯涉及的说明书修订需对照在用说明书核对", "fact", ["c1"])),
        _callout("info", "本期专报只摘录已核的官方原件，不含未核实的传闻。"),
    ],
    citations=[_cit("c1", "fda"), _cit("c2", "l3")],
    confidence_parts=_cp(original=("ok", "2 份原件，均可点开"), verification=("ok", "3 句全部有依据"),
                         corroboration=("partial", "说明书修订只见 FDA 一处，国内说明书比对未做"),
                         replay=("missing", "这类专报还没做过历史回放")),
)


def _gen_report_doc(rep):
    """mcp-create 新建的活专题研报：现场生成一个小文稿。"""
    doc = _make_doc(
        rep["report_id"], "report", rep["kind"], rep["title"], rep["summary"], rep["published_at"] if rep["published_at"][0].isdigit() else time.strftime("%Y-%m-%d %H:%M"),
        [rep["topic_id"]], list(rep["badges"]), [_OBJ_FRONT], "mixed",
        [
            _h("一、本期命中"),
            _p("前沿生物（南京）官网称双靶点小核酸药物 FB7023 亮相 AHA 2026，目前只是线索。", "clue", ["c1"]),
            _cov("这是首次生成的演示稿，配方命中范围以专题页说明为准。"),
        ],
        [_cit("c1", "front", "reported_at_meeting", "只是学术年会上的亮相，还没有正式发表或临床登记")],
        _cp(original=("ok", "1 份企业官网页面，可点开"), verification=("pending", "官网资讯只作线索"),
            replay=("missing", "新建专题没有历史回放")),
        cover=rep["cover_media_sha256"], exportable=list(rep["exportable_formats"]), verify_status="pending")
    doc["authored_by"] = "recipe"
    doc["recipe_id"] = rep.get("recipe_id") or "rcp_generated"
    return doc


def _report_doc(report_id):
    rep = next((r for r in REPORTS if r["report_id"] == report_id), None)
    if rep is None:
        return None
    doc = REPORT_DOCS.get(report_id) or _gen_report_doc(rep)
    doc = copy.deepcopy(doc)
    doc["toc"] = [{"block_id": b["block_id"], "text": b["text"]} for b in doc["blocks"]
                  if b["type"] == "heading" and b.get("level") == 1]
    doc["my_mark"] = DOC_MARKS.get(report_id)
    return doc


def _article_doc(doc_id):
    a = ARTICLES.get(doc_id)
    if a is None:
        return None
    doc = copy.deepcopy(a)
    doc["my_mark"] = DOC_MARKS.get(doc_id)
    doc["withdrawn"] = any(c["type"] == "withdrawal" for c in doc["corrections"])
    return doc


def _doc_brief(doc_id):
    a = ARTICLES.get(doc_id)
    if a:
        return {"doc_id": doc_id, "doc_type": "article", "kind": a["kind"], "title": a["title"]}
    r = next((x for x in REPORTS if x["report_id"] == doc_id), None)
    if r:
        return {"doc_id": doc_id, "doc_type": "report", "kind": r["kind"], "title": r["title"]}
    return None


def _feed_item(a):
    j = JUDGMENT_BY_ID.get(a["judgment"]["judgment_id"]) if a["judgment"] else None
    return {
        "doc_id": a["doc_id"], "doc_type": a["doc_type"], "kind": a["kind"], "title": a["title"], "lead": a["lead"],
        "cover_media_sha256": a["cover_media_sha256"], "published_at": a["published_at"], "revision": a["revision"],
        "has_correction": bool(a["corrections"]),
        "withdrawn": any(c["type"] == "withdrawal" for c in a["corrections"]),
        "nature_label": a["nature_label"], "verify_status": a["verify"]["status"],
        "tags": a["tags"], "topic_ids": a["topic_ids"], "object_refs": a["object_refs"],
        "judgment_state": j["state"] if j else None,
        # v1.2 可选字段
        "entity_tags": a.get("entity_tags", []), "column_code": a.get("column_code"),
        "commentary_count": _commentary_count(a), "has_new_commentary": a["doc_id"] in _V12_NEW_COMM,
        "new_commentary_count": _V12_NEW_COMM.get(a["doc_id"], 0),
        "card_kind": a.get("card_kind", "fact"),
    }


DOC_MARKS = {}

# --- 通知（五种类型各一条，另有一条已读） ---
NOTICES = [
    {"notice_id": "ntc_001", "type": "correction", "title": "一篇你读过的推文已更正",
     "summary": "“靶点机制被否定”更正为“试验终止不等同于靶点机制失败”",
     "doc_id": "art_20261204_005", "doc_type": "article", "judgment_id": None, "topic_id": None,
     "created_at": "2026-12-06 09:10", "read": False,
     "event_key": "evk_btk_term_01",
     "field_diffs": [{"field": "termination_meaning", "label": "试验终止的含义", "before": "靶点机制被否定", "after": "不等同于靶点机制失败"}]},
    {"notice_id": "ntc_002", "type": "withdrawal", "title": "一篇你读过的推文已撤回",
     "summary": "本文已撤回：登记记录的企业归属有误",
     "doc_id": "art_20261204_007", "doc_type": "article", "judgment_id": None, "topic_id": None,
     "created_at": "2026-12-05 11:20", "read": False},
    {"notice_id": "ntc_003", "type": "new_doc", "title": "新推文：恒瑞 SHR-8068 联合方案胆道癌三期已登记",
     "summary": "登记状态为进行中",
     "doc_id": "art_20261206_001", "doc_type": "article", "judgment_id": None, "topic_id": None,
     "created_at": "2026-12-06 08:30", "read": False},
    {"notice_id": "ntc_004", "type": "judgment_update", "title": "研判状态变了：已证伪",
     "summary": "本省同靶点项目的登记状态均未变化，判断不成立",
     "doc_id": "art_20261204_005", "doc_type": "article", "judgment_id": "jdg_20261204_002", "topic_id": None,
     "created_at": "2026-12-06 09:00", "read": False},
    {"notice_id": "ntc_005", "type": "topic_update", "title": "你关注的专题“前沿赛道”有新内容",
     "summary": "新增研报与推文各 1 篇",
     "doc_id": "rep_multitarget", "doc_type": "report", "judgment_id": None, "topic_id": "topic_frontier",
     "created_at": "2026-12-06 07:30", "read": False},
    {"notice_id": "ntc_007", "type": "terminal_closure", "title": "一件事已结案：登记已撤回",
     "summary": "这条线到此结案：登记已撤回，不再更新",
     "doc_id": "art_20261204_007", "doc_type": "article", "judgment_id": None, "topic_id": None,
     "created_at": "2026-12-05 11:25", "read": False,
     "event_key": "evk_demo_sponsor_trial",
     "field_diffs": [{"field": "status", "label": "状态", "before": "招募中", "after": "已撤回"},
                     {"field": "delay_days", "label": "累计推迟", "before": "973 天", "after": "不再更新"}]},
    {"notice_id": "ntc_006", "type": "new_doc", "title": "新推文：信达生物 2026 中报更新后期管线",
     "summary": "第 19 页有管线全景图",
     "doc_id": "art_20261206_002", "doc_type": "article", "judgment_id": None, "topic_id": None,
     "created_at": "2026-12-05 20:00", "read": True},
]


def unread_notices():
    return sum(1 for n in NOTICES if not n["read"])


# --- 新类型对象：事件、场地 ---
def _docs_items(*ids):
    return [_doc_brief(i) for i in ids]


OBJECTS_DB["event:evt_btk_term_01"] = {
    "header": {"object_id": "event:evt_btk_term_01", "name_cn": "海外 BTK 抑制剂 III 期登记终止",
               "name_en": "BTK inhibitor phase III registration terminated", "object_layer": "event",
               "in_backbone": False, "summary": "ClinicalTrials.gov 增量版本差异：招募状态变更为 Terminated"},
    "sections": [
        {"section_id": "basic", "title": "基本信息", "kind": "kv", "items": [
            {"key": "事件类型", "value": "登记状态变更"}, {"key": "披露日期", "value": "2026-12-04"},
            {"key": "状态变化", "value": "Recruiting → Terminated"}, {"key": "来源", "value": "ClinicalTrials.gov 增量版本差异对比"}]},
        {"section_id": "notes", "title": "要点", "kind": "list", "items": [
            {"text": "试验终止不等同于靶点机制失败", "nature": "fact"},
            {"text": "本省 2 家重点企业存在同靶点在研管线（待核线索）", "nature": "clue"}]},
        {"section_id": "timeline", "title": "时间线", "kind": "timeline", "items": [
            {"at": "2026-12-04", "text": "招募状态由 Recruiting 变更为 Terminated", "version_id": "vid_btk_term"},
            {"at": "2026-12-06", "text": "推文更正：试验终止不等同于靶点机制失败", "version_id": None}]},
        {"section_id": "docs", "title": "相关推文和研报", "kind": "docs",
         "items": _docs_items("art_20261204_005", "art_20261206_008", "rep_multitarget")},
    ],
}
OBJECTS_DB["event:evt_btk_term_01"]["guardrail_notice"] = "同靶点关系只是线索，不得据此判断靶点机制失败或本省企业管线受阻"
OBJECTS_DB["site:demo:plant_b"] = {
    "header": {"object_id": "site:demo:plant_b", "name_cn": "示例生产厂B", "name_en": "Demo Plant B",
               "object_layer": "site", "in_backbone": False, "summary": "演示用示例场地，不是真实企业"},
    "sections": [
        {"section_id": "basic", "title": "基本信息", "kind": "kv", "items": [
            {"key": "场地角色", "value": "受托生产企业"}, {"key": "关联品种", "value": "尼莫地平片（样板）"},
            {"key": "关联持有人", "value": "示例药业A"}, {"key": "数据说明", "value": "演示用示例，不是真实企业"}]},
        {"section_id": "products", "title": "同厂批文", "kind": "list", "items": [
            {"text": "国药准字H20210001(样板)", "nature": "fact"},
            {"text": "同厂其他批文（线索，待核对）", "nature": "clue"}]},
        {"section_id": "timeline", "title": "时间线", "kind": "timeline", "items": [
            {"at": "2026-12-04", "text": "化学药品目录集样板收录该场地", "version_id": "vid_nimodipine_l3"}]},
        {"section_id": "docs", "title": "相关推文和研报", "kind": "docs",
         "items": _docs_items("art_20261206_004", "rep_crl")},
    ],
}
# 老对象详情也补一个通用的 sections（可选字段）
for _oid, _o in list(OBJECTS_DB.items()):
    if "sections" not in _o:
        _o["sections"] = [
            {"section_id": "basic", "title": "基本信息", "kind": "kv", "items": [
                {"key": "名称", "value": _o["header"]["name_cn"]}, {"key": "层级", "value": _o["header"]["object_layer"]},
                {"key": "类型", "value": _o["header"]["modality"]}]},
            {"section_id": "docs", "title": "相关推文和研报", "kind": "docs",
             "items": _docs_items("art_20261206_001", "rep_js_rank") if "adebrelimab" in _oid
             else _docs_items("art_20261206_004", "rep_pharm7")},
        ]

EXTRA_CATALOG = [
    {"object_id": "event:evt_btk_term_01", "object_layer": "event", "name": "海外 BTK 抑制剂 III 期登记终止",
     "aliases": ["BTK", "Terminated", "evt_btk_term_01"], "badges": ["事件", "风险预警"], "in_backbone": False},
    {"object_id": "site:demo:plant_b", "object_layer": "site", "name": "示例生产厂B",
     "aliases": ["Demo Plant B", "受托生产企业"], "badges": ["生产场地", "演示示例"], "in_backbone": False},
]


# --- 启动自检：所有引用的 version_id / media 必须真实存在 ---
def _selfcheck_data():
    docs = list(ARTICLES.values()) + list(REPORT_DOCS.values())
    for d in docs:
        for c in d["citations"]:
            assert c["version_id"] in PROVENANCE_DB, (d["doc_id"], c["version_id"])
            if c["card_id"]:
                assert c["card_id"] in {s["event_id"] for s in SIGNALS}
        ids = {c["id"] for c in d["citations"]}
        for b in d["blocks"]:
            for cid in b.get("citation_ids", []) + ([b["citation_id"]] if b.get("citation_id") else []):
                assert cid in ids, (d["doc_id"], cid)
            for it in b.get("items", []) if b["type"] in ("bullet_list", "stat_row") else []:
                for cid in it.get("citation_ids", []):
                    assert cid in ids, (d["doc_id"], cid)


_selfcheck_data()


def envelope(data, total=None, status="normal", coverage="按已核江苏省重点标杆企集团口径及官方结构化源统计；未核属地单列。",
             cov=None, code=0, message="ok"):
    body = {
        "code": code,
        "status": status,
        "message": message,
        "contract_version": "v1.1",
        "coverage_statement": coverage,
    }
    if cov is not None:
        body["coverage"] = cov
    body["sources_fresh_to"] = SOURCES_FRESH_TO
    body["mock"] = True
    if total is not None:
        body["total"] = total
    body["data"] = data
    return body


def error_envelope(http_status, message):
    return envelope({"error": message}, status="unresolved", code=http_status, message=message,
                    coverage="请求的对象不存在或参数不合法。")


def make_svg_chart(title, subtitle):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="520" height="220" viewBox="0 0 520 220">
  <rect width="520" height="220" rx="14" fill="#F8FAFC" stroke="#CBD5E1"/>
  <text x="24" y="34" font-family="sans-serif" font-size="16" font-weight="bold" fill="#0F3D6E">{title}</text>
  <text x="24" y="54" font-family="sans-serif" font-size="11" fill="#64748B">{subtitle} · MinIO Mock 预览图</text>
  <text x="24" y="96" font-family="sans-serif" font-size="12" fill="#0F172A">IBI363 (PD-1/IL-2α)</text>
  <rect x="175" y="82" width="260" height="18" rx="6" fill="#0F3D6E"/>
  <text x="444" y="96" font-family="sans-serif" font-size="11" font-weight="bold" fill="#0F3D6E">III 期</text>
  <text x="24" y="136" font-family="sans-serif" font-size="12" fill="#0F172A">IBI343 (CLDN18.2 ADC)</text>
  <rect x="175" y="122" width="290" height="18" rx="6" fill="#0D9488"/>
  <text x="472" y="136" font-family="sans-serif" font-size="11" font-weight="bold" fill="#0D9488">III 期</text>
  <text x="24" y="176" font-family="sans-serif" font-size="12" fill="#0F172A">FB7023 (双靶点小核酸)</text>
  <rect x="175" y="162" width="165" height="18" rx="6" fill="#475569"/>
  <text x="348" y="176" font-family="sans-serif" font-size="11" font-weight="bold" fill="#475569">早期/AHA</text>
</svg>""".encode("utf-8")


INDEX_LINKS_V10 = [
    ("/api/v1/mobile/scope/options", "GET /api/v1/mobile/scope/options", "01B 战略视域展开面板"),
    ("/api/v1/mobile/pulse?space_code=320000", "GET /api/v1/mobile/pulse", "01 快讯脉冲首页"),
    ("/api/v1/mobile/topics", "GET /api/v1/mobile/topics", "02 可编排专题工作台"),
    ("/api/v1/mobile/radar/overview?space_code=320000", "GET /api/v1/mobile/radar/overview", "04 高位态势与区域位次对标"),
    ("/api/v1/mobile/calendar?month=2026-12", "GET /api/v1/mobile/calendar", "05 关键节点与美国专利悬崖"),
    ("/api/v1/mobile/objects/search?q=阿得贝利", "GET /api/v1/mobile/objects/search?q=阿得贝利", "全局对象秒查"),
    ("/api/v1/mobile/objects/drug:L1:adebrelimab", "GET /api/v1/mobile/objects/drug:L1:adebrelimab", "06 三层档案与 1 跳图谱"),
    ("/api/v1/mobile/provenance/vid_ctr20254313", "GET /api/v1/mobile/provenance/vid_ctr20254313", "06 原件溯源与 BioCheck"),
    ("/api/v1/mobile/media/innovent_2026_p19", "GET /api/v1/mobile/media/innovent_2026_p19", "MinIO 管线原图预览流"),
]
INDEX_LINKS_V11 = [
    ("/api/v1/mobile/feed", "GET /api/v1/mobile/feed", "N1 推文流（可加 ?kind=alert 等）"),
    ("/api/v1/mobile/articles/art_20261206_001", "GET /api/v1/mobile/articles/art_20261206_001", "N2 推文详情（普通快讯）"),
    ("/api/v1/mobile/articles/art_20261206_004", "GET /api/v1/mobile/articles/art_20261206_004", "N2 推文详情（研判提示）"),
    ("/api/v1/mobile/articles/art_20261204_005", "GET /api/v1/mobile/articles/art_20261204_005", "N2 推文详情（已更正）"),
    ("/api/v1/mobile/articles/art_20261204_007", "GET /api/v1/mobile/articles/art_20261204_007", "N2 推文详情（已撤回）"),
    ("/api/v1/mobile/reports/rep_js_rank", "GET /api/v1/mobile/reports/rep_js_rank", "N3 研报详情"),
    ("/api/v1/mobile/reports/rep_js_rank/export?format=docx", "GET /api/v1/mobile/reports/rep_js_rank/export?format=docx", "N4 研报导出（Word）"),
    ("/api/v1/mobile/reports/rep_js_rank/export?format=md", "GET /api/v1/mobile/reports/rep_js_rank/export?format=md", "N4 研报导出（Markdown）"),
    ("/api/v1/mobile/judgments", "GET /api/v1/mobile/judgments", "N5 研判列表（可加 ?state=tracking,confirmed）"),
    ("/api/v1/mobile/judgments/jdg_20261206_003", "GET /api/v1/mobile/judgments/jdg_20261206_003", "N5 研判详情"),
    ("/api/v1/mobile/notifications", "GET /api/v1/mobile/notifications", "N6 通知（可加 ?unread_only=true）"),
    ("/api/v1/mobile/meta", "GET /api/v1/mobile/meta", "N9 数据说明"),
    ("/api/v1/mobile/radar/overview?locality_basis=plant", "GET /api/v1/mobile/radar/overview?locality_basis=plant", "04 产线口径：not_built，名次留空"),
    ("/api/v1/mobile/radar/overview?pool_id=js_focus_43", "GET /api/v1/mobile/radar/overview?pool_id=js_focus_43", "04 自定义名单口径"),
    ("/api/v1/mobile/objects/search?q=渠道", "GET /api/v1/mobile/objects/search?q=渠道", "状态演示：channel_not_covered"),
    ("/api/v1/mobile/objects/event:evt_btk_term_01", "GET /api/v1/mobile/objects/event:evt_btk_term_01", "06 事件对象（header + sections）"),
    ("/api/v1/mobile/objects/site:demo:plant_b", "GET /api/v1/mobile/objects/site:demo:plant_b", "06 场地对象（header + sections）"),
]
INDEX_LINKS_V12 = [
    ("/api/v1/mobile/feed?column=frontline", "GET /api/v1/mobile/feed?column=frontline", "v1.2 推文流按栏目筛（线索卡在“一线”栏）"),
    ("/api/v1/mobile/feed?label=药学与质量", "GET /api/v1/mobile/feed?label=药学与质量", "v1.2 推文流按文字标签筛（药学页签）"),
    ("/api/v1/mobile/articles/art_20261206_001", "GET /api/v1/mobile/articles/art_20261206_001", "v1.2 带 3 条评议的推文（支持、质疑、补充各一）"),
    ("/api/v1/mobile/articles/art_20261203_009", "GET /api/v1/mobile/articles/art_20261203_009", "v1.2 线索卡（已被官方证实，lead_days=3）"),
    ("/api/v1/mobile/articles/art_20261206_010", "GET /api/v1/mobile/articles/art_20261206_010", "v1.2 线索卡（未证实）"),
    ("/api/v1/mobile/tags/target%3ABTK/feed", "GET /api/v1/mobile/tags/target%3ABTK/feed", "N10 标签同类流（tag_id 里的冒号编码成 %3A）"),
    ("/api/v1/mobile/tags/org%3Ahkex%3A01801/summary", "GET /api/v1/mobile/tags/org%3Ahkex%3A01801/summary", "N11 标签概况（企业）"),
    ("/api/v1/mobile/tags/modality%3Aadc/summary", "GET /api/v1/mobile/tags/modality%3Aadc/summary", "N11 summary_unavailable 示例（技术路线）"),
]
INDEX_POSTS_V11 = [
    "POST /api/v1/mobile/notifications/read  {\"notice_ids\":[\"ntc_001\"]} 或 {\"all\":true}",
    "POST /api/v1/mobile/topics/{topic_id}/subscribe  {\"push\":true}",
    "POST /api/v1/mobile/docs/{doc_id}/feedback  {\"mark\":\"useful\"}",
]


def build_index_html(port):
    def li(items):
        return "\n".join(f'<li><a href="{u}" target="_blank">{t}</a> — {d}</li>' for u, t, d in items)

    posts = "\n".join(f"<li><code>{p}</code></li>" for p in INDEX_POSTS_V11)
    v12 = li(INDEX_LINKS_V12)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>BioRadar APP Mock Server v1.1</title>
<style>body{{font-family:-apple-system,sans-serif;max-width:860px;margin:32px auto;padding:0 18px;color:#0F172A;background:#F5F7FA}}
.card{{background:#fff;border:1px solid #E2E8F0;border-radius:14px;padding:18px 22px;margin-bottom:16px}}
h1{{color:#0F3D6E;margin-top:0}} code{{background:#EEF2F6;padding:2px 6px;border-radius:5px}}
a{{color:#0D9488;text-decoration:none;font-weight:600}} li{{margin:8px 0}}</style></head>
<body>
<div class="card"><h1>BioRadar 移动 APP 本地 Mock Server v1.1 运行中</h1>
<p>当前地址：<code>http://127.0.0.1:{port}</code> ｜ 状态：<strong>v1.0 的 14 个接口 + v1.1 的 9 个新接口在线（CORS 全放行）</strong></p>
<p>所有数据都是演示数据（返回里 <code>mock=true</code>），页面角落请显示“演示数据”。前端开发期将 <code>BASE_URL</code> 设为本地址即可联调；真服务就绪后只改 <code>BASE_URL</code> 一行。</p></div>
<div class="card"><h3>v1.0 接口：一键点击测试 GET</h3><ul>
{li(INDEX_LINKS_V10)}
</ul></div>
<div class="card"><h3>v1.1 新接口：一键点击测试 GET</h3><ul>
{li(INDEX_LINKS_V11)}
</ul></div>
<div class="card"><h3>v1.2 增补（标签与社媒评议）：一键点击测试 GET</h3><ul>
{v12}
</ul></div>
<div class="card"><h3>v1.1 新接口：POST（用 curl 或前端发请求）</h3><ul>
{posts}
</ul></div></body></html>""".encode("utf-8")


# ===================== v1.1 辅助函数 =====================
def _decorate_signal(sig):
    """pulse 的 important_signals：有对应推文就补 doc_id / headline / lead（可选字段）。"""
    out = dict(sig)
    doc_id = EVENT_DOC.get(sig["event_id"])
    if doc_id:
        a = ARTICLES[doc_id]
        out["doc_id"] = doc_id
        out["headline"] = a["title"]
        out["lead"] = a["lead"]
    return out


def _page(items, qs, default_size=10):
    try:
        page = max(1, int(qs.get("page", 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        size = min(50, max(1, int(qs.get("page_size", default_size))))
    except (TypeError, ValueError):
        size = default_size
    start = (page - 1) * size
    nxt = page + 1 if start + size < len(items) else None
    return items[start:start + size], nxt


def build_radar(qs):
    basis = qs.get("locality_basis", "hq")
    pool_id = qs.get("pool_id")
    space = qs.get("space_code", "320000")
    is_cn = space == "CN"
    kpis = (
        [
            {"label": "A/港/美上市企", "value": "600家", "subtext": "法定披露全覆盖"},
            {"label": "CDE 受理底账", "value": "15.5万", "subtext": "2016–2026 全量"},
            {"label": "全球临床试验", "value": "22.8万", "subtext": "106万行历史快照"},
        ]
        if is_cn else
        [
            {"label": "江苏1类受理", "value": "184", "subtext": "全国领先位次"},
            {"label": "海外临床出海", "value": "38项", "subtext": "近季新增 +9"},
            {"label": "质量警戒线索", "value": "3条", "subtext": "已做同厂穿透"},
        ]
    )
    bench = [
        {"region": "江苏", "count": 184, "pct": 92, "highlight": True},
        {"region": "上海", "count": 171, "pct": 86, "highlight": False},
        {"region": "北京", "count": 128, "pct": 64, "highlight": False},
        {"region": "广东", "count": 110, "pct": 55, "highlight": False},
    ]
    cov_by_region = {"江苏": (31, 43), "上海": (20, 26), "北京": (17, 25), "广东": (14, 22)}
    custom = pool_id == "js_focus_43"
    trends = [
        {"track_id": "glp1", "name": "GLP-1 / 代谢", "new_trials_quarter": 18, "trend_label": "升温", "jiangsu_orgs": 7, "sparkline": [8, 10, 12, 15, 18], "replay_status": "passed"},
        {"track_id": "adc", "name": "ADC 偶联药物", "new_trials_quarter": 24, "trend_label": "领跑", "jiangsu_orgs": 11, "sparkline": [20, 22, 23, 23, 24], "replay_status": "passed"},
        {"track_id": "bsab_sirna", "name": "双抗 / 小核酸", "new_trials_quarter": 15, "trend_label": "升温", "jiangsu_orgs": 9, "sparkline": [6, 8, 10, 13, 15],
         "replay_status": "unreplayed", "alert_level": "worth_watching_hint"},
    ]
    status = "normal"
    reason = None
    coverage_statement = "基于已核属地与首批精核 43 家重点标杆企业集团口径统计；未核属地单列，零黑盒打分。"
    if basis == "plant":
        status = "not_built"
        reason = "产线口径的区域汇总还没建好，暂不给名次，也不给数量。"
        coverage_statement = "按产线所在地统计的区域汇总还没建，下面只列区域名，不显示数量和名次。"
        trends[0]["trend_label"] = "未回放"
        trends[2]["trend_label"] = "样本不足"
    elif basis == "trial_site":
        status = "partial_coverage"
        reason = "试验地口径只覆盖已登记试验地点的项目，覆盖不全，暂不给名次。"
        coverage_statement = "按试验地统计，只覆盖已登记试验地点的项目；覆盖不全，不给名次。"
        trends[2]["trend_label"] = "样本不足"
    items = []
    for i, r in enumerate(bench, 1):
        it = dict(r)
        if basis == "hq":
            it["rank"] = i
        else:
            it["rank"] = None
        if basis == "plant":
            it["count"] = None
            it["pct"] = None
        n, d = cov_by_region[r["region"]]
        it["coverage"] = _coverage(n, d)
        it["dimension_kind"] = "custom_list" if custom else "official_region"
        it["list_name"] = "省重点标杆企" if custom else None
        it["list_version"] = "2026-12" if custom else None
        items.append(it)
    data = {
        "space_code": space,
        "kpis": kpis,
        "regional_benchmark": items,
        "m5_track_trends": trends,
        "top_orgs": [
            {"object_id": "drug:L1:adebrelimab", "name": "江苏恒瑞医药（含盛迪亚）", "tier_tag": "龙头", "events_90d_label": "14 项临床/受理"},
            {"object_id": "org:hkex:01801", "name": "信达生物制药集团", "tier_tag": "重点", "events_90d_label": "9 项临床/中报"},
            {"object_id": "drug:L1:nimodipine", "name": "翰森药业（江苏豪森）", "tier_tag": "龙头", "events_90d_label": "7 项受理/进展"},
            {"object_id": "org:js:frontier", "name": "前沿生物（南京）", "tier_tag": "专精特新", "events_90d_label": "3 项小核酸动态"},
        ],
        "locality_basis": basis,
        "rank_withheld_reason": reason,
    }
    if basis in ("trial_site", "plant"):
        data["guardrail_notice"] = "属地认定覆盖不足，不得据此排名"
    return envelope(data, total=4, status=status, coverage=coverage_statement, cov=_coverage(31, 43))


_NC_NHSA = {"code": "nhsa_price", "name": "医保谈判与集采价格", "note": "这个来源还没接入，暂无此来源"}
_NC_PATENT = {"code": "cn_patent", "name": "中国专利", "note": "这个来源还没接入，暂无此来源"}


def build_ask(body):
    query = body.get("query", "") or ""
    mode = body.get("mode", "structured_ontology")
    conv = body.get("conversation_id") or f"conv_{int(time.time())}"
    not_covered = []
    if "医保" in query:
        not_covered.append(dict(_NC_NHSA))
    if "中国专利" in query:
        not_covered.append(dict(_NC_PATENT))
    if not_covered:
        names = "、".join(n["name"] for n in not_covered)
        data = {
            "conversation_id": conv,
            "routed_engine": "Atlas 本体函数：没有可用来源",
            "verified_source_count": 0,
            "biocheck_status": "not_applicable",
            "facts": [],
            "clues": [],
            "citations": [],
            "followups": ["看看这个主题已有的临床和监管动态", "查看数据说明页，了解哪些来源还没接入"],
            "judgments": [],
            "answer_blocks": [
                {"block_id": "b1", "type": "callout", "tone": "warn",
                 "text": f"以下内容暂无数据来源：{names}。现在不能给出相关数字，也不会用别的来源顶替。"},
                {"block_id": "b2", "type": "coverage_note", "text": "其余已接入的来源（药审中心、临床试验登记、FDA 公告等）可以继续追问。"},
            ],
            "confidence_parts": _cp(original=("missing", "涉及的来源还没接入，没有可点开的原件"),
                                    verification=("missing", "没有可核查的句子")),
            "not_covered": not_covered,
        }
        return envelope(data, total=0, status="slot_empty",
                        coverage="问到的来源还没接入，暂无此来源；不显示数字。")
    if "尼莫" in query or "持有人" in query:
        data = {
            "conversation_id": conv,
            "routed_engine": "Atlas 本体函数：成分.产品列表 + 产品.档案 (L3)",
            "verified_source_count": 4,
            "biocheck_status": "passed",
            "facts": [{"text": "Atlas L3 上市产品层已将 MAH 持有人与实际生产企业严格分栏，尼莫地平片已完成阶段 1 样板核验入库。", "citation_ids": ["c1"]}],
            "clues": [{"text": "可继续调用「产品.同厂产品」排查同厂受托生产的其他批文（线索）。", "citation_ids": ["c1"]}],
            "citations": [{"id": "c1", "label": "CDE 化学药品目录集", "tier": "官方结构化", "version_id": "vid_nimodipine_l3", "media_sha256": None,
                           "support_level": "stated_done", "support_note": None}],
            "followups": ["查看尼莫地平三层档案", "把此查询转为活专题"],
            "judgments": [_judgment_out(JUDGMENT_BY_ID["jdg_20261206_003"])],
            "answer_blocks": [
                {"block_id": "b1", "type": "paragraph", "text": "Atlas L3 上市产品层已将 MAH 持有人与实际生产企业严格分栏，尼莫地平片已完成阶段 1 样板核验入库。",
                 "nature": "fact", "citation_ids": ["c1"]},
                {"block_id": "b2", "type": "paragraph", "text": "可继续排查同厂受托生产的其他批文，这是线索，不是结论。",
                 "nature": "clue", "citation_ids": ["c1"]},
                {"block_id": "b3", "type": "judgment_box", "judgment_id": "jdg_20261206_003"},
            ],
            "confidence_parts": _cp(original=("ok", "1 份目录集原件，可点开"), verification=("ok", "2 句全部有依据"),
                                    graph=("partial", "同厂其他批文还没有逐个核对"),
                                    corroboration=("missing", "只有目录集一处来源")),
            "not_covered": [],
        }
    else:
        data = {
            "conversation_id": conv,
            "routed_engine": "Atlas 34+ 只读函数" if mode == "structured_ontology" else "WeKnora 10意图码 + MechEvidence + BioCheck",
            "verified_source_count": 12,
            "biocheck_status": "passed",
            "facts": [
                {"text": "恒瑞医药（苏州盛迪亚）SHR-8068 联合阿得贝利单抗完成胆道癌 III 期临床登记。", "citation_ids": ["c1"]},
                {"text": "信达生物 2026 中报第 19 页更新多款双抗与 ADC 后期管线，原始管线图已入 MinIO 桶。", "citation_ids": ["c2"]},
            ],
            "clues": [
                {"text": "前沿生物官网披露双靶点小核酸 FB7023 亮相 AHA 2026（官网资讯归为线索，不进硬事实图谱）。", "citation_ids": ["c3"]},
            ],
            "citations": [
                {"id": "c1", "label": "CDE CTR20254313", "tier": "官方登记", "version_id": "vid_ctr20254313", "media_sha256": None,
                 "support_level": "stated_done", "support_note": None},
                {"id": "c2", "label": "信达中报 P19", "tier": "MinIO原图", "version_id": "vid_innovent_p19", "media_sha256": "innovent_2026_p19",
                 "support_level": "stated_done", "support_note": None},
                {"id": "c3", "label": "前沿生物官网", "tier": "企业线索", "version_id": "vid_frontier_fb7023", "media_sha256": "frontier_aha_2026",
                 "support_level": "reported_at_meeting", "support_note": "只是学术年会上的亮相，还没有正式发表或临床登记"},
            ],
            "followups": ["对比全球同靶点临床分期", "把此问题转为长期活专题"],
            "judgments": [_judgment_out(JUDGMENT_BY_ID["jdg_20261203_002"])],
            "answer_blocks": [
                {"block_id": "b1", "type": "paragraph", "text": "恒瑞医药（苏州盛迪亚）SHR-8068 联合阿得贝利单抗完成胆道癌 III 期临床登记。",
                 "nature": "fact", "citation_ids": ["c1"]},
                {"block_id": "b2", "type": "paragraph", "text": "信达生物 2026 中报第 19 页更新多款双抗与 ADC 后期管线。",
                 "nature": "fact", "citation_ids": ["c2"]},
                {"block_id": "b3", "type": "figure", "media_sha256": "innovent_2026_p19", "caption": "信达生物 2026 中报第 19 页研发管线全景图", "citation_id": "c2"},
                {"block_id": "b4", "type": "paragraph", "text": "前沿生物官网披露双靶点小核酸 FB7023 亮相 AHA 2026，官网资讯只作线索。",
                 "nature": "clue", "citation_ids": ["c3"]},
                {"block_id": "b5", "type": "judgment_box", "judgment_id": "jdg_20261203_002"},
            ],
            "confidence_parts": _cp(original=("ok", "3 份原件，均可点开"), verification=("partial", "官网线索一句没有逐句核查到官方登记"),
                                    mechanism=("missing", "这个问题没做机制评价"),
                                    corroboration=("missing", "每条事实只有一处来源")),
            "not_covered": [],
        }
    if any(k in query for k in ("路线", "排第几", "位次")):
        data["guardrail_notice"] = "技术路线的位次依赖覆盖不全的属地认定和文本线索，不得据此排名；下面的回答不含名次"
    return envelope(data, total=len(data["citations"]))


KNOWN_TARGETS = {"GLP1R", "GLP-1R", "GIPR", "CD274", "PD-L1", "BTK", "CLDN18.2"}


def build_mech(body):
    target = body.get("target", "GLP1R")
    disease = body.get("disease", "MASH")
    species = body.get("species", "human")
    known = str(target).upper() in KNOWN_TARGETS
    if not known:
        empty = {"status": "no_research_material", "proposition": f"{target} 与 {disease} 有关", "verdict": "",
                 "support": [], "counter": [], "gaps": []}
        data = {"target": target, "disease": disease, "species": species,
                "evidence_grade": "暂无可评的研究材料", "material_notes": [], "references": [],
                "molecule_level": dict(empty), "route_level": dict(empty, proposition=f"以 {target} 为靶点的技术路线可用于 {disease}")}
        return envelope(data, total=0, status="partial_coverage",
                        coverage="没有找到可评的研究材料，不代表这个机制没有证据。")
    data = {
        "target": target, "disease": disease, "species": species,
        "evidence_grade": "Strong (临床 II/III 期 + 机制一致)",
        "material_notes": ["已剔除 2 篇纯体外低质量文献（丢弃告警须在前端完整透出）"],
        "references": [{"pmid": "39120455", "title": "GLP-1 receptor agonism in metabolic dysfunction-associated steatohepatitis"}],
        "molecule_level": {
            "status": "completed", "proposition": f"{target} 参与 {disease} 的发生发展",
            "verdict": "分子层面证据较强",
            "support": ["GLP-1 受体激动在代谢相关脂肪性肝炎中有临床研究支持（PMID 39120455）"],
            "counter": ["部分获益可能经体重下降间接实现，直接作用于肝脏的证据较少"],
            "gaps": ["不同分子之间缺少头对头比较"],
        },
        "route_level": {
            "status": "completed", "proposition": f"以 {target} 为靶点的技术路线可用于 {disease}",
            "verdict": "技术路线层面证据中等",
            "support": ["同一路线下已有多个分子进入后期临床"],
            "counter": ["路线整体的长期肝脏结局数据还不足"],
            "gaps": ["多靶点组合路线的证据还没有纳入评价"],
        },
    }
    return envelope(data, total=1, coverage="由冻结只读 MechEvidence /v2/evaluate 返回，不替代临床获批判定。")


def build_docx(title, lines):
    """用标准库现场生成最小合法 docx：标题 + 若干段落。"""
    def para(text, bold=False, size=None):
        rpr = ""
        if bold or size:
            rpr = "<w:rPr>" + ("<w:b/>" if bold else "") + (f'<w:sz w:val="{size}"/>' if size else "") + "</w:rPr>"
        return f'<w:p><w:r>{rpr}<w:t xml:space="preserve">{_xml_escape(text)}</w:t></w:r></w:p>'

    body = para(title, bold=True, size=36) + "".join(para(t) for t in lines)
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                f"<w:body>{body}</w:body></w:document>")
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                     "</Types>")
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
    return buf.getvalue()


def _doc_lines(doc):
    lines = [doc["lead"]]
    for b in doc["blocks"]:
        t = b["type"]
        if t in ("heading", "paragraph", "callout", "coverage_note"):
            lines.append(b["text"])
        elif t == "bullet_list":
            lines.extend("· " + i["text"] for i in b["items"])
        elif t == "stat_row":
            lines.append("；".join(f'{i["label"]}：{i["value"]}{i["unit"]}' for i in b["items"]))
        elif t == "table":
            lines.append(" | ".join(b["columns"]))
            lines.extend(" | ".join(r) for r in b["rows"])
    lines.append("（演示数据，来自 BioRadar Mock 服务）")
    return lines


def build_md(doc):
    idx = {c["id"]: n for n, c in enumerate(doc["citations"], 1)}

    def marks(ids):
        return "".join(f"[{idx[i]}]" for i in ids if i in idx)

    out = [f'# {doc["title"]}', "", f'> {doc["lead"]}', ""]
    for b in doc["blocks"]:
        t = b["type"]
        if t == "heading":
            out += ["#" * (b["level"] + 1) + " " + b["text"], ""]
        elif t == "paragraph":
            out += [b["text"] + marks(b["citation_ids"]), ""]
        elif t == "bullet_list":
            out += [f'- {i["text"]}{marks(i["citation_ids"])}' for i in b["items"]] + [""]
        elif t == "stat_row":
            out += ["- " + "；".join(f'{i["label"]}：{i["value"]}{i["unit"]}' for i in b["items"]), ""]
        elif t == "figure":
            out += [f'![{b["caption"]}](/api/v1/mobile/media/{b["media_sha256"]})', ""]
        elif t == "table":
            out += ["| " + " | ".join(b["columns"]) + " |", "|" + "---|" * len(b["columns"])]
            out += ["| " + " | ".join(r) + " |" for r in b["rows"]] + [""]
        elif t in ("callout", "coverage_note"):
            out += ["> " + b["text"], ""]
        elif t == "judgment_box" and doc.get("judgment"):
            j = doc["judgment"]
            out += [f'> 研判（{j["state"]}，{j["review_by"]} 复看）：{j["claim"]}', ""]
    out += ["## 引用", ""]
    out += [f'{n}. {c["label"]}（{c["version_id"]}）' for n, c in enumerate(doc["citations"], 1)]
    out += ["", "演示数据，来自 BioRadar Mock 服务。", ""]
    return "\n".join(out).encode("utf-8")


class MockHandler(BaseHTTPRequestHandler):
    def _cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Client-Version")

    def _send_json(self, payload, status_code=200):
        raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status_code)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, raw, content_type, extra_headers=None, status_code=200):
        self.send_response(status_code)
        self._cors_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _err(self, http_status, message):
        return self._send_json(error_envelope(http_status, message), status_code=http_status)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}

        if path == "/":
            self.send_response(200)
            self._cors_headers()
            self.send_header("Content-Type", "text/html; charset=utf-8")
            page = build_index_html(self.server.server_address[1])
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return

        if path == "/health":
            return self._send_json(envelope({"service": "bioradar-mobile-mock", "uptime": True}))

        # ================= v1.1 新接口（GET） =================
        M = "/api/v1/mobile/"
        # N1 推文流
        if path == M + "feed":
            kind = qs.get("kind", "all")
            topic = qs.get("topic_id")
            since = qs.get("since")
            column = qs.get("column")
            label = qs.get("label")
            arts = sorted(ARTICLES.values(), key=lambda a: a["published_at"], reverse=True)
            items = [_feed_item(a) for a in arts
                     if kind in ("all", "") or a["kind"] == kind
                     if not topic or topic in a["topic_ids"]
                     if not since or a["published_at"] > since
                     if not column or a.get("column_code") == column
                     if not label or label in a["tags"]]
            chunk, nxt = _page(items, qs)
            return self._send_json(envelope({"items": chunk, "unread_notices": unread_notices(), "next_page": nxt},
                                            total=len(items), cov=_coverage(31, 43)))

        # v1.2 N10 标签同类流、N11 标签概况（tag_id 里有冒号，路径里要 URL 编码，这里先解码再用）
        if path.startswith(M + "tags/") and path.endswith("/feed"):
            tag_id = urllib.parse.unquote(path[len(M + "tags/"):-len("/feed")])
            arts = _tag_arts(tag_id, qs.get("column") or None)
            items = [_feed_item(a) for a in arts]
            chunk, nxt = _page(items, qs)
            tag = _tag_obj(tag_id)
            return self._send_json(envelope({"tag": tag, "items": chunk, "total": len(items),
                                             "unread_notices": unread_notices(), "next_page": nxt},
                                            total=len(items), cov=_coverage(31, 43)))

        if path.startswith(M + "tags/") and path.endswith("/summary"):
            tag_id = urllib.parse.unquote(path[len(M + "tags/"):-len("/summary")])
            data, st, cov_text = build_tag_summary(tag_id)
            return self._send_json(envelope(data, status=st, coverage=cov_text))

        # N2 推文详情
        if path.startswith(M + "articles/"):
            doc_id = urllib.parse.unquote(path[len(M + "articles/"):])
            with STATE_LOCK:
                doc = _article_doc(doc_id)
            if doc is None:
                return self._err(404, f"找不到这篇推文：{doc_id}")
            return self._send_json(envelope(doc, total=1))

        # N4 研报导出（要放在 N3 前面）
        if path.startswith(M + "reports/") and path.endswith("/export"):
            report_id = urllib.parse.unquote(path[len(M + "reports/"):-len("/export")])
            with STATE_LOCK:
                doc = _report_doc(report_id)
            if doc is None:
                return self._err(404, f"找不到这篇研报：{report_id}")
            fmt = qs.get("format", "docx")
            fname = f"{report_id}.{fmt}"
            disp = f'attachment; filename="{fname}"; filename*=UTF-8\'\'{urllib.parse.quote(doc["title"][:40])}.{fmt}'
            if fmt == "docx":
                raw = build_docx(doc["title"], _doc_lines(doc))
                return self._send_bytes(raw, "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                        {"Content-Disposition": disp})
            if fmt == "md":
                return self._send_bytes(build_md(doc), "text/markdown; charset=utf-8", {"Content-Disposition": disp})
            return self._err(400, f"Mock 服务只支持导出 docx 和 md，不支持：{fmt}")

        # N3 研报详情
        if path.startswith(M + "reports/"):
            report_id = urllib.parse.unquote(path[len(M + "reports/"):])
            with STATE_LOCK:
                doc = _report_doc(report_id)
            if doc is None:
                return self._err(404, f"找不到这篇研报：{report_id}")
            return self._send_json(envelope(doc, total=1))

        # N5 研判列表
        if path == M + "judgments":
            states = [x for x in qs.get("state", "").split(",") if x]
            topic = qs.get("topic_id")
            items = [_judgment_out(j) for j in JUDGMENTS
                     if (not states or j["state"] in states) and (not topic or topic in j["topic_ids"])]
            return self._send_json(envelope({"items": items}, total=len(items)))

        # N5 研判详情
        if path.startswith(M + "judgments/"):
            jid = urllib.parse.unquote(path[len(M + "judgments/"):])
            j = JUDGMENT_BY_ID.get(jid)
            if j is None:
                return self._err(404, f"找不到这条研判：{jid}")
            out = _judgment_out(j)
            out["related_docs"] = [d for d in _docs_items(j["doc_id"], *j["related_report_ids"]) if d]
            return self._send_json(envelope(out, total=1))

        # N6 通知
        if path == M + "notifications":
            since = qs.get("since")
            only_unread = qs.get("unread_only", "false").lower() == "true"
            with STATE_LOCK:
                items = [dict(n) for n in sorted(NOTICES, key=lambda n: n["created_at"], reverse=True)
                         if (not only_unread or not n["read"]) and (not since or n["created_at"] > since)]
                unread = unread_notices()
            chunk, nxt = _page(items, qs, default_size=20)
            return self._send_json(envelope({"items": chunk, "unread_notices": unread, "next_page": nxt}, total=len(items)))

        # N9 数据说明
        if path == M + "meta":
            return self._send_json(envelope({
                "contract_version": "v1.1",
                "sources": [
                    {"code": "cde", "name": "药审中心", "fresh_to": SOURCES_FRESH_TO["cde"], "state": "active"},
                    {"code": "clinicaltrials", "name": "临床试验登记库", "fresh_to": SOURCES_FRESH_TO["clinicaltrials"], "state": "active"},
                    {"code": "fda_warning_letters", "name": "FDA 警告信", "fresh_to": SOURCES_FRESH_TO["fda_warning_letters"], "state": "active"},
                    {"code": "fda_drug_safety", "name": "FDA 药品安全通讯", "fresh_to": SOURCES_FRESH_TO["fda_drug_safety"], "state": "active"},
                    {"code": "hkex_reports", "name": "港交所披露易", "fresh_to": SOURCES_FRESH_TO["hkex_reports"], "state": "active"},
                    {"code": "company_news", "name": "企业官网资讯（线索）", "fresh_to": SOURCES_FRESH_TO["company_news"], "state": "active"},
                ],
                "not_connected": [
                    {"code": "nhsa_price", "name": "医保谈判与集采价格", "note": "还没接入，相关问题会明确回答“暂无此来源”"},
                    {"code": "cn_patent", "name": "中国专利", "note": "还没接入"},
                    {"code": "production_site", "name": "生产场地", "note": "还没接入，涉及产线口径的汇总会返回 not_built"},
                    {"code": "org_region_attribution", "name": "企业属地", "note": "只认准了一部分，未认准的单列"},
                ],
                "enums": {
                    "status": ["normal", "partial_coverage", "unresolved", "ambiguous", "slot_empty", "not_built", "unreplayable", "pending_review",
                               "channel_not_covered", "pending_quota_exhausted", "history_closed", "summary_unavailable"],
                    "result_nature": ["fact", "clue", "judgment"],
                    "biocheck_status": ["passed", "pending", "flagged", "insufficient", "not_applicable", "verified_template", "pending_quota_exhausted"],
                    "object_layer": ["L1", "L2", "L3", "org", "target", "event", "site", "disease", "modality", "literature", "regulatory_doc"],
                    "doc_kind": ["news", "alert", "judgment", "correction", "brief", "weekly", "special"],
                    "judgment_state": ["open", "tracking", "confirmed", "refuted", "expired", "corrected", "corroborated", "retracted", "closed", "decayed"],
                    "notice_type": ["new_doc", "correction", "withdrawal", "judgment_update", "topic_update", "terminal_closure"],
                    "confidence_state": ["ok", "partial", "missing", "pending", "unreplayed"],
                    "support_level": ["stated_done", "stated_plan", "reported_at_meeting", "inferred"],
                    # v1.2 增补
                    "tag_kind": ["org", "drug", "target", "indication", "modality", "event_type"],
                    "column_code": ["regulatory", "industry", "clinical", "research", "frontline"],
                    "card_kind": ["fact", "judgment", "lead"],
                    "block_type_v12": ["expert_commentary", "lead_notice"],
                    "commentary_platform": ["x", "bluesky"],
                    "commentary_account_tier": ["official_fast", "media", "expert"],
                    "commentary_stance": ["support", "question", "supplement"],
                },
                "addenda": ["v1.2"],
            }))

        # 2. Scope options
        if path == "/api/v1/mobile/scope/options":
            return self._send_json(envelope({
                "default_label": "江苏动态",
                "space_scopes": [
                    {"code": "GLOBAL", "label": "全球视野", "default": False},
                    {"code": "CN", "label": "全国格局", "default": False},
                    {"code": "320000", "label": "江苏动态", "default": True},
                    {"code": "YRD", "label": "长三角对标", "default": False},
                    {"code": "GBA", "label": "粤港澳", "default": False},
                    {"code": "BTH", "label": "京津冀", "default": False},
                ],
                "jiangsu_sub_parks": ["全省", "南京", "苏州 BioBAY", "泰州医药城", "连云港"],
                "monitoring_pools": [
                    {"pool_id": "js_focus_43", "label": "省重点标杆企", "subtitle": "已核 43 家（6龙头+32专精+5重点）", "count": 43, "editable": True},
                    {"pool_id": "listed_600", "label": "上市药企盘", "subtitle": "A/港/美 600 家法定披露", "count": 600, "editable": False},
                    {"pool_id": "univ_coop", "label": "校企合作清单", "subtitle": "自定义追踪 18 家", "count": 18, "editable": True},
                ],
                "group_modes": [
                    {"code": "group", "label": "含集团子公司", "default": True},
                    {"code": "legal_entity", "label": "仅单法人", "default": False},
                ],
            }))

        # 3. Pulse Home
        if path == "/api/v1/mobile/pulse":
            cat = qs.get("category", "all")
            track = qs.get("track", "all")
            items = [
                s for s in SIGNALS
                if (cat == "all" or s["category"] == cat) and (track == "all" or s["track"] == track)
            ]
            return self._send_json(envelope({
                "active_scope": {
                    "space_code": qs.get("space_code", "320000"),
                    "park_name": qs.get("park_name", "全省"),
                    "group_mode": qs.get("group_mode", "group"),
                },
                "pinned_topics": LIVE_TOPICS,
                "telemetry_bar": {"monthly_new_acceptances": 128, "overseas_moves": 14, "regulatory_alerts": 3},
                "important_signals": [_decorate_signal(s) for s in items],
            }, total=len(items)))

        # 4. Topics Workbench
        if path == "/api/v1/mobile/topics":
            tid = qs.get("topic_id", "all")
            reps = REPORTS if tid == "all" else [r for r in REPORTS if r["topic_id"] == tid]
            return self._send_json(envelope({"live_topics": LIVE_TOPICS, "reports": reps}, total=len(reps)))

        # 8. Radar Overview
        if path == "/api/v1/mobile/radar/overview":
            return self._send_json(build_radar(qs))

        # 9. Calendar
        if path == "/api/v1/mobile/calendar":
            ctype = qs.get("type", "all")
            milestones = [
                {"milestone_id": "ms_1", "date": "2026-12-16", "date_precision": "exact", "type": "reg", "is_js": True, "badge_label": "CDE 公示截止", "title": "信达双抗 1 类新药拟纳入突破性治疗品种公示截止", "org_name": "信达生物", "source": "cde_gs", "version_id": "vid_innovent_p19", "is_reminded": False},
                {"milestone_id": "ms_2", "date": "2026-12-18", "date_precision": "exact", "type": "patent", "is_js": False, "badge_label": "美国专利到期", "title": "FDA 橙皮书核心制剂专利 US-9402848 保护期届满", "org_name": "原研参比参照", "source": "fda_orangebook_files", "version_id": "vid_fda_glp1", "is_reminded": False},
                {"milestone_id": "ms_3", "date": "2026-12-22", "date_precision": "estimated_month", "type": "trial", "is_js": True, "badge_label": "临床主完成日", "title": "SHR-8068 胆道癌 III 期预计主要终点完成", "org_name": "苏州盛迪亚（恒瑞）", "source": "cde_ctr", "version_id": "vid_ctr20254313", "is_reminded": True},
                {"milestone_id": "ms_4", "date": "2026-12-28", "date_precision": "exact", "type": "reg", "is_js": False, "badge_label": "附条件期望单", "title": "附条件批准品种确证性试验承诺截止预警（暂未见新登记）", "org_name": "M7 期望单", "source": "cde_ftjpz", "version_id": "vid_btk_term", "is_reminded": False},
                {"milestone_id": "ms_5", "date": "2027-01-05", "date_precision": "exact", "type": "tcm", "is_js": True, "badge_label": "中药品种保护", "title": "二级中药保护品种保护期限届满节点", "org_name": "NMPA 中药保护", "source": "nmpa", "version_id": "vid_nimodipine_l3", "is_reminded": False},
            ]
            if ctype == "js":
                milestones = [m for m in milestones if m["is_js"]]
            elif ctype != "all":
                milestones = [m for m in milestones if m["type"] == ctype]
            return self._send_json(envelope({
                "month": qs.get("month", "2026-12"),
                "event_dates": sorted(list({m["date"] for m in milestones})),
                "milestones": milestones,
            }, total=len(milestones)))

        # 10. Object Search
        if path == "/api/v1/mobile/objects/search":
            q = qs.get("q", "").lower()
            catalog = [
                {"object_id": "drug:L1:adebrelimab", "object_layer": "L1", "name": "阿得贝利单抗", "aliases": ["Adebrelimab", "SHR-1316", "艾瑞利"], "badges": ["生物药·单抗", "PD-L1"], "in_backbone": True},
                {"object_id": "drug:L1:nimodipine", "object_layer": "L1", "name": "尼莫地平", "aliases": ["Nimodipine", "尼莫地平片"], "badges": ["化药", "L3持有人≠生产厂样板"], "in_backbone": True},
                {"object_id": "org:hkex:01801", "object_layer": "org", "name": "信达生物制药集团", "aliases": ["Innovent", "01801.HK"], "badges": ["港股18A", "江苏重点"], "in_backbone": True},
            ]
            if "渠道" in q:
                return self._send_json(envelope({"query": q, "items": []}, total=0, status="channel_not_covered",
                                                coverage="渠道（如药店、医院终端）类对象这个渠道没覆盖到，暂不提供，不显示 0。"))
            catalog = catalog + EXTRA_CATALOG
            hits = [c for c in catalog if not q or q in c["name"].lower() or any(q in a.lower() for a in c["aliases"])]
            status = "normal" if hits else "unresolved"
            return self._send_json(envelope({"query": q, "items": hits}, total=len(hits), status=status))

        # 11. Object 3-Layer Detail
        if path.startswith("/api/v1/mobile/objects/"):
            oid = urllib.parse.unquote(path.split("/api/v1/mobile/objects/", 1)[1])
            obj = OBJECTS_DB.get(oid) or OBJECTS_DB["drug:L1:adebrelimab"]
            return self._send_json(envelope(obj, total=1))

        # 12. Provenance & BioCheck
        if path.startswith("/api/v1/mobile/provenance/"):
            vid = urllib.parse.unquote(path.split("/api/v1/mobile/provenance/", 1)[1])
            prov = PROVENANCE_DB.get(vid) or PROVENANCE_DB["vid_ctr20254313"]
            return self._send_json(envelope(prov, total=1))

        # 13. MinIO Media Preview Stream
        if path.startswith("/api/v1/mobile/media/"):
            sha = path.split("/api/v1/mobile/media/", 1)[1]
            svg = make_svg_chart(
                "信达生物 2026 中报第 19 页研发管线图" if "innovent" in sha else "前沿生物 AHA 2026 小核酸配图",
                f"sha256: {sha}",
            )
            self.send_response(200)
            self._cors_headers()
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(svg)))
            self.end_headers()
            self.wfile.write(svg)
            return

        self._send_json(envelope({"error": f"Unknown GET path: {path}"}, status="unresolved"), status_code=404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")
        body = self._read_json()

        # ================= v1.1 新接口（POST） =================
        M = "/api/v1/mobile/"
        # N6 通知标已读
        if path == M + "notifications/read":
            ids = body.get("notice_ids")
            if not body.get("all") and not isinstance(ids, list):
                return self._err(400, "请传 {\"notice_ids\": [...]} 或 {\"all\": true}")
            with STATE_LOCK:
                marked = 0
                known = {n["notice_id"] for n in NOTICES}
                for n in NOTICES:
                    if (body.get("all") or n["notice_id"] in (ids or [])) and not n["read"]:
                        n["read"] = True
                        marked += 1
                unknown = [i for i in (ids or []) if i not in known] if not body.get("all") else []
                unread = unread_notices()
            return self._send_json(envelope({"marked": marked, "unknown_ids": unknown, "unread_notices": unread}))

        # N7 专题订阅
        if path.startswith(M + "topics/") and path.endswith("/subscribe"):
            tid = urllib.parse.unquote(path[len(M + "topics/"):-len("/subscribe")])
            with STATE_LOCK:
                topic = next((t for t in LIVE_TOPICS if t["topic_id"] == tid), None)
                if topic is None:
                    return self._err(404, f"找不到这个专题：{tid}")
                on = body.get("subscribed", True) is not False
                topic["subscribed"] = on
                TOPIC_PUSH[tid] = bool(body.get("push", False)) if on else False
                out = dict(topic)
                out["push"] = TOPIC_PUSH[tid]
                out["effective_status_after_action"] = (
                    "订阅已存，演示环境不会真的推送" if on and TOPIC_PUSH[tid] else
                    "订阅已存，没有开启推送" if on else "订阅已取消")
            return self._send_json(envelope(out, total=1))

        # N8 文稿反馈
        if path.startswith(M + "docs/") and path.endswith("/feedback"):
            doc_id = urllib.parse.unquote(path[len(M + "docs/"):-len("/feedback")])
            if doc_id not in ARTICLES and not any(r["report_id"] == doc_id for r in REPORTS):
                return self._err(404, f"找不到这篇文稿：{doc_id}")
            if "mark" not in body or body["mark"] not in ("useful", "useless", "known", None):
                return self._err(400, "mark 只能是 useful、useless、known，或 null（取消）")
            with STATE_LOCK:
                if body["mark"] is None:
                    DOC_MARKS.pop(doc_id, None)
                else:
                    DOC_MARKS[doc_id] = body["mark"]
                FEEDBACK_LOG.append({"doc_id": doc_id, "mark": body["mark"], "ts": int(time.time())})
            return self._send_json(envelope({"doc_id": doc_id, "my_mark": body["mark"]}))

        # 1. Auth Login
        if path == "/api/v1/mobile/auth/login":
            user = body.get("username", "leader_demo")
            return self._send_json(envelope({
                "token": f"mock_bioradar_token_{int(time.time())}",
                "user": {"name": user, "display_name": "演示账号", "role": "executive", "default_space": "320000"},
            }))

        # 5. MCP Compile Preview
        if path == "/api/v1/mobile/topics/mcp-compile":
            prompt = body.get("prompt", "小核酸苏沪专题")
            rid = f"rcp_{int(time.time())}"
            tname = "中药保护" if "中药" in prompt else ("出海卡点" if "拒批" in prompt or "CRL" in prompt else "小核酸苏沪")
            recipe = {
                "recipe_id": rid,
                "suggested_topic_name": tname,
                "prompt": prompt,
                "mcp_tools": [
                    {"slot": "本体范围", "tool": "scope.slice", "readable": f"地区.企业态势(江苏, 上海) × {tname}"},
                    {"slot": "动态信号", "tool": "facts.fetch", "readable": "名单.动态 + M1差异 + M8同靶点波及"},
                    {"slot": "语义原图", "tool": "evidence.search", "readable": "WeKnora(quality_gmp_enforce) + MinIO 管线原图"},
                    {"slot": "质量护栏", "tool": "verify.run", "readable": "✓ BioCheck 逐句核验 · 事实/线索硬隔离"},
                ],
                "locked_guardrails": {"biocheck_required": True, "fact_clue_separation": True, "read_only_only": True},
                "dry_run_preview": {"status": "normal", "matched_events_90d": 19, "matched_media_charts": 3, "sample_orgs": ["前沿生物", "瑞博生物"]},
            }
            COMPILED_RECIPES[rid] = recipe
            return self._send_json(envelope(recipe, total=19))

        # 6. MCP Create & Pin Topic (Stateful!)
        if path == "/api/v1/mobile/topics/mcp-create":
            tname = body.get("topic_name", "小核酸苏沪")
            tid = f"topic_mcp_{int(time.time())}"
            new_topic = {"topic_id": tid, "icon": "🧬", "label": tname, "cat": "custom", "is_custom_mcp": True}
            first_report_id = f"rep_{tid}"
            exists = next((t for t in LIVE_TOPICS if t["label"] == tname), None)
            if exists is not None:
                first_report_id = next((r["report_id"] for r in REPORTS if r["topic_id"] == exists["topic_id"]), None)
            if exists is None:
                new_topic["subscribed"] = False
                LIVE_TOPICS.insert(0, new_topic)
                REPORTS.insert(0, {
                    "report_id": f"rep_{tid}",
                    "topic_id": tid,
                    "title": f"【新拉起 · MCP 活专题】{tname} 临床、受理与合规动态",
                    "summary": "由自然语言经 L2 只读 MCP 工具实时编排生成，已强锁 BioCheck 与事实/线索隔离。",
                    "badges": ["MCP活专题", "BioCheck已核"],
                    "biocheck_status": "passed",
                    "citation_count": 9,
                    "published_at": "刚刚生成",
                    "version_id": "vid_frontier_fb7023",
                    "cover_media_sha256": "frontier_aha_2026",
                    "exportable_formats": ["docx", "xlsx"],
                    "doc_type": "report",
                    "kind": "special",
                    "revision": 1,
                    "has_correction": False,
                    "recipe_id": body.get("recipe_id"),
                })
            return self._send_json(envelope({"topic": new_topic, "pinned": bool(body.get("pin_to_home", True)),
                                             "first_report_id": first_report_id,
                                             "effective_status_after_action": "专题定义已存，尚未开启推送"},
                                            total=len(LIVE_TOPICS)))

        # 7. Ask AI
        if path == "/api/v1/mobile/ask":
            return self._send_json(build_ask(body))

        # 14. MechEvidence Evaluate
        if path == "/api/v1/mobile/mech/evaluate":
            return self._send_json(build_mech(body))

        # Card 3-state feedback
        if path.startswith("/api/v1/mobile/cards/") and path.endswith("/feedback"):
            cid = path.split("/api/v1/mobile/cards/", 1)[1].rsplit("/feedback", 1)[0]
            rec = {"card_id": cid, "mark": body.get("mark", "useful"), "note": body.get("note", ""), "ts": int(time.time())}
            FEEDBACK_LOG.append(rec)
            return self._send_json(envelope({"saved": rec, "layer": "atlas_org_judgment_layer"}))

        self._send_json(envelope({"error": f"Unknown POST path: {path}"}, status="unresolved"), status_code=404)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    server = ThreadingHTTPServer((HOST, port), MockHandler)
    print(f"[BioRadar Mock Server v1.1] Running at http://{HOST}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
