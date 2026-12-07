#!/usr/bin/env python3
"""
BioRadar 药研雷达 Mobile APP — 零依赖本地 Mock Server (v1.0)
无需 pip install 任何第三方包，Python 3.8+ 直接运行：
    python mock_server.py
默认监听：http://127.0.0.1:8787  (支持完整 CORS 跨域，方便前端 H5 / uni-app / React / Flutter 联调)
"""

import json
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 8787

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


def envelope(data, total=None, status="normal", coverage="按已核江苏省重点标杆企集团口径及官方结构化源统计；未核属地单列。"):
    body = {
        "code": 0,
        "status": status,
        "message": "ok",
        "contract_version": "v1.0",
        "coverage_statement": coverage,
        "data": data,
    }
    if total is not None:
        body["total"] = total
    return body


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


INDEX_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>BioRadar APP Mock Server v1.0</title>
<style>body{font-family:-apple-system,sans-serif;max-width:860px;margin:32px auto;padding:0 18px;color:#0F172A;background:#F5F7FA}
.card{background:#fff;border:1px solid #E2E8F0;border-radius:14px;padding:18px 22px;margin-bottom:16px}
h1{color:#0F3D6E;margin-top:0} code{background:#EEF2F6;padding:2px 6px;border-radius:5px}
a{color:#0D9488;text-decoration:none;font-weight:600} li{margin:8px 0}</style></head>
<body>
<div class="card"><h1>📡 BioRadar 移动 APP 本地 Mock Server 运行中</h1>
<p>当前地址：<code>http://127.0.0.1:8787</code> ｜ 状态：<strong>🟢 全部 14 个契约接口在线（CORS 全放行）</strong></p>
<p>前端开发期将 <code>BASE_URL</code> 设为本地址即可真实发请求联调；后端阶段 2 就绪后只改 <code>BASE_URL</code> 一行切真库。</p></div>
<div class="card"><h3>一键点击测试 GET 接口</h3><ul>
<li><a href="/api/v1/mobile/scope/options" target="_blank">GET /api/v1/mobile/scope/options</a> — 01B 战略视域展开面板</li>
<li><a href="/api/v1/mobile/pulse?space_code=320000" target="_blank">GET /api/v1/mobile/pulse</a> — 01 快讯脉冲首页</li>
<li><a href="/api/v1/mobile/topics" target="_blank">GET /api/v1/mobile/topics</a> — 02 可编排专题工作台</li>
<li><a href="/api/v1/mobile/radar/overview?space_code=320000" target="_blank">GET /api/v1/mobile/radar/overview</a> — 04 高位态势与区域位次对标</li>
<li><a href="/api/v1/mobile/calendar?month=2026-12" target="_blank">GET /api/v1/mobile/calendar</a> — 05 关键节点与美国专利悬崖</li>
<li><a href="/api/v1/mobile/objects/search?q=阿得贝利" target="_blank">GET /api/v1/mobile/objects/search?q=阿得贝利</a> — 全局对象秒查</li>
<li><a href="/api/v1/mobile/objects/drug:L1:adebrelimab" target="_blank">GET /api/v1/mobile/objects/drug:L1:adebrelimab</a> — 06 三层档案与 1 跳图谱</li>
<li><a href="/api/v1/mobile/provenance/vid_ctr20254313" target="_blank">GET /api/v1/mobile/provenance/vid_ctr20254313</a> — 06 原件溯源与 BioCheck</li>
<li><a href="/api/v1/mobile/media/innovent_2026_p19" target="_blank">GET /api/v1/mobile/media/innovent_2026_p19</a> — MinIO 管线原图预览流</li>
</ul></div></body></html>""".encode("utf-8")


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
            self.send_header("Content-Length", str(len(INDEX_HTML)))
            self.end_headers()
            self.wfile.write(INDEX_HTML)
            return

        if path == "/health":
            return self._send_json(envelope({"service": "bioradar-mobile-mock", "uptime": True}))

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
                "important_signals": items,
            }, total=len(items)))

        # 4. Topics Workbench
        if path == "/api/v1/mobile/topics":
            tid = qs.get("topic_id", "all")
            reps = REPORTS if tid == "all" else [r for r in REPORTS if r["topic_id"] == tid]
            return self._send_json(envelope({"live_topics": LIVE_TOPICS, "reports": reps}, total=len(reps)))

        # 8. Radar Overview
        if path == "/api/v1/mobile/radar/overview":
            is_cn = qs.get("space_code", "320000") == "CN"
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
            return self._send_json(envelope({
                "space_code": qs.get("space_code", "320000"),
                "kpis": kpis,
                "regional_benchmark": [
                    {"region": "江苏", "count": 184, "pct": 92, "highlight": True},
                    {"region": "上海", "count": 171, "pct": 86, "highlight": False},
                    {"region": "北京", "count": 128, "pct": 64, "highlight": False},
                    {"region": "广东", "count": 110, "pct": 55, "highlight": False},
                ],
                "m5_track_trends": [
                    {"track_id": "glp1", "name": "GLP-1 / 代谢", "new_trials_quarter": 18, "trend_label": "升温", "jiangsu_orgs": 7, "sparkline": [8, 10, 12, 15, 18]},
                    {"track_id": "adc", "name": "ADC 偶联药物", "new_trials_quarter": 24, "trend_label": "领跑", "jiangsu_orgs": 11, "sparkline": [20, 22, 23, 23, 24]},
                    {"track_id": "bsab_sirna", "name": "双抗 / 小核酸", "new_trials_quarter": 15, "trend_label": "升温", "jiangsu_orgs": 9, "sparkline": [6, 8, 10, 13, 15]},
                ],
                "top_orgs": [
                    {"object_id": "drug:L1:adebrelimab", "name": "江苏恒瑞医药（含盛迪亚）", "tier_tag": "龙头", "events_90d_label": "14 项临床/受理"},
                    {"object_id": "org:hkex:01801", "name": "信达生物制药集团", "tier_tag": "重点", "events_90d_label": "9 项临床/中报"},
                    {"object_id": "drug:L1:nimodipine", "name": "翰森药业（江苏豪森）", "tier_tag": "龙头", "events_90d_label": "7 项受理/进展"},
                    {"object_id": "org:js:frontier", "name": "前沿生物（南京）", "tier_tag": "专精特新", "events_90d_label": "3 项小核酸动态"},
                ],
            }, total=4, coverage="基于已核属地与首批精核 43 家重点标杆企业集团口径统计；未核属地单列，零黑盒打分。"))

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
                    {"slot": "本体范围", "tool": "atlas.region_org_posture", "readable": f"地区.企业态势(江苏, 上海) × {tname}"},
                    {"slot": "动态信号", "tool": "bioradar.watchlist_feed", "readable": "名单.动态 + M1差异 + M8同靶点波及"},
                    {"slot": "语义原图", "tool": "weknora.semantic_search", "readable": "WeKnora(quality_gmp_enforce) + MinIO 管线原图"},
                    {"slot": "质量护栏", "tool": "biocheck.verify", "readable": "✓ BioCheck 逐句核验 · 事实/线索硬隔离"},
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
            if not any(t["label"] == tname for t in LIVE_TOPICS):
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
                })
            return self._send_json(envelope({"topic": new_topic, "pinned": bool(body.get("pin_to_home", True))}, total=len(LIVE_TOPICS)))

        # 7. Ask AI
        if path == "/api/v1/mobile/ask":
            query = body.get("query", "")
            mode = body.get("mode", "structured_ontology")
            if "尼莫" in query or "持有人" in query:
                data = {
                    "conversation_id": body.get("conversation_id") or f"conv_{int(time.time())}",
                    "routed_engine": "Atlas 本体函数：成分.产品列表 + 产品.档案 (L3)",
                    "verified_source_count": 4,
                    "biocheck_status": "passed",
                    "facts": [{"text": "Atlas L3 上市产品层已将 MAH 持有人与实际生产企业严格分栏，尼莫地平片已完成阶段 1 样板核验入库。", "citation_ids": ["c1"]}],
                    "clues": [{"text": "可继续调用「产品.同厂产品」排查同厂受托生产的其他批文（线索）。", "citation_ids": ["c1"]}],
                    "citations": [{"id": "c1", "label": "CDE 化学药品目录集", "tier": "官方结构化", "version_id": "vid_nimodipine_l3", "media_sha256": None}],
                    "followups": ["查看尼莫地平三层档案", "把此查询转为活专题"],
                }
            else:
                data = {
                    "conversation_id": body.get("conversation_id") or f"conv_{int(time.time())}",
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
                        {"id": "c1", "label": "CDE CTR20254313", "tier": "官方登记", "version_id": "vid_ctr20254313", "media_sha256": None},
                        {"id": "c2", "label": "信达中报 P19", "tier": "MinIO原图", "version_id": "vid_innovent_p19", "media_sha256": "innovent_2026_p19"},
                        {"id": "c3", "label": "前沿生物官网", "tier": "企业线索", "version_id": "vid_frontier_fb7023", "media_sha256": "frontier_aha_2026"},
                    ],
                    "followups": ["对比全球同靶点临床分期", "把此问题转为长期活专题"],
                }
            return self._send_json(envelope(data, total=len(data["citations"])))

        # 14. MechEvidence Evaluate
        if path == "/api/v1/mobile/mech/evaluate":
            return self._send_json(envelope({
                "target": body.get("target", "GLP1R"),
                "disease": body.get("disease", "MASH"),
                "species": body.get("species", "human"),
                "evidence_grade": "Strong (临床 II/III 期 + 机制一致)",
                "material_notes": ["已剔除 2 篇纯体外低质量文献（丢弃告警须在前端完整透出）"],
                "references": [{"pmid": "39120455", "title": "GLP-1 receptor agonism in metabolic dysfunction-associated steatohepatitis"}],
            }, total=1, coverage="由冻结只读 MechEvidence /v2/evaluate 返回，不替代临床获批判定。"))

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
    print(f"[BioRadar Mock Server v1.0] Running at http://{HOST}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
