# BioRadar 药研雷达 — 移动 APP 接口契约文档（v1.0 冻结版）

> **文档状态**：`v1.0-frozen`（2026-12-04 冻结，作为前端初版开发与后端阶段 2 BFF 适配的唯一共同契约）  
> **适用对象**：APP 前端开发同学（先连本地 Mock Server 跑通全流程）、后端与产品团队（阶段 2 按本契约出薄适配层，零耦合前端 UI）  
> **联调策略**：**契约先行、Mock 先行**。前端全部接口按本契约编码，开发期指向本地 `http://127.0.0.1:8787`（附带零依赖 `mock_server.py`），后续切真实服务器**只需改 1 行 `BASE_URL`**。

---

## 一、全局约定（前后端共同铁律）

### 1.1 环境地址与切换方式
- **开发期 Mock 地址**：`http://127.0.0.1:8787`（运行随包 `启动Mock服务.bat` 或 `python mock_server.py`）
- **内网联调地址（后续提供）**：`http://<校内网BioRadar网关>/`（前端只维护一个全局环境变量 `VITE_API_BASE_URL` / `API_BASE_URL`）
- **请求头约定**：
  - `Content-Type: application/json`
  - `Authorization: Bearer <token>`（初版登录接口返回，Mock 模式不校验可直通）
  - `X-Client-Version: bioradar-mobile/1.0`

### 1.2 统一公共查询参数（严格对齐《09-本体函数》6 入参）
所有列表/态势/对象只读接口均支持以下可选公共入参（前端传空时后端按默认值算）：

| 参数名 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `space_code` | string | `320000` | 空间视域：`GLOBAL`(全球) / `CN`(全国) / `320000`(江苏动态) / `YRD`(长三角) / `GBA`(粤港澳) / `BTH`(京津冀) |
| `park_name` | string | `全省` | 江苏下钻园区：`全省` / `南京` / `苏州 BioBAY` / `泰州医药城` / `连云港` |
| `pool_id` | string | `js_focus_43` | 监测对象池：`js_focus_43`(省重点标杆企) / `listed_600`(上市药企盘) / `univ_coop`(校企合作盘) |
| `group_mode` | string | `group` | 企业归并口径：`group`(含集团子公司) / `legal_entity`(仅单法人) |
| `business_date` | string | 今日 | 业务日 `YYYY-MM-DD`（阶段 1 留位，传历史日返回 `history_not_open` 提示） |
| `as_of_date` | string | 今日 | 所知日 `YYYY-MM-DD`（防穿越回放口径，默认今日） |

### 1.3 统一响应信封（严格对齐《09》5 样固定输出与四态防假零）
所有 JSON 接口**一律返回**如下外层结构：

```json
{
  "code": 0,
  "status": "normal",
  "message": "ok",
  "contract_version": "v1.0",
  "coverage_statement": "按已核江苏省重点标杆企集团口径及官方结构化源统计；未核属地单列。",
  "total": 5,
  "data": {}
}
```

- **`status` 四态防假零枚举（前端必须显式处理，严禁把缺源当 0 显示！）**：
  - `normal`：数据完整正常，此时 `items=[]` 才允许显示“暂无数据 / 0”
  - `partial_coverage`：部分源断采或回填中，前端须用浅灰/琥珀小条透出 `coverage_statement`
  - `unresolved`：对象未认准（例如查不到对应成分/企业），提示“暂未在本体库认准该对象”
  - `ambiguous`：撞到多个重名候选，前端弹出候选列表让用户点选
- **每条事实/证据固定枚举**：
  - `result_nature`：**仅二选一** — `fact`（确定事实，翠绿标）或 `clue`（可能相关·待核线索，琥珀虚线标，**严禁计入确定受影响数**）
  - `source_tier`（五档来路）：`human_verified`(①人核过) / `licensed_db`(②授权数据) / `official_structured`(③官方栏目原样) / `public_kg`(④公开底图如 OptimusKG 3.2) / `model_or_media_clue`(⑤模型/官网媒体线索)
  - `biocheck_status`：`passed`(BioCheck 逐句核验通过) / `pending`(待核) / `flagged`(存在差异提醒)
  - `evidence_kind`：`text` / `table` / `image`（并预留 `related_media: []` 数组）

---

## 二、14 个核心接口全清单总览（现货 vs 期货一目了然）

> **说明**：`🟢 现货已有底层路由` 表示服务器 `/data/projects/{BioRadar,atlas,fabric,BioCheck,MechEvidence}` 中已经实查到真实运行的底层接口，后端只需极薄一层字段映射即可切真；`🟡 期货聚合接口` 表示后端阶段 2 正在补齐，前端开发期直接连本包 `mock_server.py`。

| # | 接口名称 | Method & Path | 对应 APP 屏 | 状态 | 后端对应真实底层路由（已实查服务器源码） |
|---|---|---|---|---|---|
| 1 | 登录与会话 | `POST /api/v1/mobile/auth/login` | 全局登录 | 🟢 现货可映射 | BioRadar `POST /api/session` |
| 2 | 战略视域配置 | `GET /api/v1/mobile/scope/options` | 01B 视域展开 | 🟡 期货先Mock | BioRadar `/api/options` + Atlas `/api/regions/sponsor` |
| 3 | 快讯脉冲首页 | `GET /api/v1/mobile/pulse` | 01 快讯首页 | 🟡 期货先Mock | BioRadar `/api/cards` + `interface_b.v1.2` + M1/M8 |
| 4 | 专题工作台与内参 | `GET /api/v1/mobile/topics` | 02 专题工作台 | 🟡 期货先Mock | BioRadar `/api/topics` + `/api/brief` + MinIO |
| 5 | MCP 低代码编译预览 | `POST /api/v1/mobile/topics/mcp-compile` | 02B 定制专题 | 🟡 期货先Mock | Qwen4 + L2 只读 MCP 编排（阶段 2） |
| 6 | 保存并置顶活专题 | `POST /api/v1/mobile/topics/mcp-create` | 02B 定制专题 | 🟡 期货先Mock | BioRadar 活专题配置表（阶段 2） |
| 7 | 问雷达（AI 问答） | `POST /api/v1/mobile/ask` | 03 问雷达 | 🟡 期货先Mock | BioRadar `/api/analyses` + `/api/search/route` + BioCheck |
| 8 | 态势总览与区域位次 | `GET /api/v1/mobile/radar/overview` | 04 态势总览 | 🟡 期货先Mock | Atlas `/api/tracks/{id}/series` + `/api/objects/applications/quarterly` |
| 9 | 关键节点与专利日历 | `GET /api/v1/mobile/calendar` | 05 关键日历 | 🟢 现货可映射 | BioRadar `/api/overdue` + Atlas `/api/due` + FDA OrangeBook |
| 10 | 全局对象秒查 | `GET /api/v1/mobile/objects/search` | 全局搜索框 | 🟢 现货可映射 | BioRadar `/api/object-page/search`（现货在跑） |
| 11 | 对象三层档案与1跳图 | `GET /api/v1/mobile/objects/{object_id}` | 06 三层档案页 | 🟢 现货可映射 | BioRadar `/api/object-page/page` + Atlas `/api/graph/drugs/{ref}/peers` & `/timeline` |
| 12 | 原件溯源与 BioCheck | `GET /api/v1/mobile/provenance/{version_id}` | 06 原件抽屉 | 🟢 现货可映射 | Fabric `/api/fabric/versions/{version_id}` & `/original` + BioCheck `/v2/verify` |
| 13 | MinIO 管线原图代理 | `GET /api/v1/mobile/media/{sha256}` | 02/03/06 配图 | 🟢 现货可映射 | BioRadar `/api/object-page/media/{sha256}` / Fabric `/api/fabric/media/{sha256}` |
| 14 | 靶点机制证据评估 | `POST /api/v1/mobile/mech/evaluate` | 03/06 机制核证 | 🟢 现货可映射 | MechEvidence `POST /v2/evaluate`（现货在跑） |

*(注：附带 `POST /api/v1/mobile/cards/{card_id}/feedback` 支持专家三态反馈「有用/没用/早就知道」，直接映射 BioRadar 现有 `POST /api/cards/{card_id}/mark`)*

---

## 三、核心接口逐一详解（含真实结构示例）

### 接口 1：用户登录 `POST /api/v1/mobile/auth/login` 🟢
- **请求 Body**：`{ "username": "demo", "password": "******" }`
- **响应 `data`**：`{ "token": "mock_jwt_...", "user": { "name": "校领导演示账号", "role": "executive", "default_space": "320000" } }`

### 接口 2：战略视域配置 `GET /api/v1/mobile/scope/options` 🟡
- **用途**：渲染 **Screen 1B**（点击左上角 `江苏动态 ▾` 展开的四层切换面板）。
- **响应 `data` 核心字段**：
  - `space_scopes[]`: `[{ code, label, default }]`（全球视野/全国格局/江苏动态/长三角对标/粤港澳/京津冀）
  - `jiangsu_sub_parks[]`: `["全省", "南京", "苏州 BioBAY", "泰州医药城", "连云港"]`
  - `monitoring_pools[]`: `[{ pool_id, label, subtitle, count, editable }]`（省重点标杆企已核 43 家等）
  - `group_modes[]`: `[{ code: "group", label: "含集团子公司" }, { code: "legal_entity", label: "仅单法人" }]`

### 接口 3：快讯脉冲首页 `GET /api/v1/mobile/pulse` 🟡
- **Query 参数**：公共 6 参数 + `category`（`all | industry | reg | rd | pharm`）+ `track`（`all | GLP-1 | ADC | 风险预警`）+ `page` / `page_size`
- **响应 `data` 核心字段**：
  - `telemetry_bar`: `{ monthly_new_acceptances: 128, overseas_moves: 14, regulatory_alerts: 3 }`（**严禁返回股价或黑盒分**）
  - `pinned_topics[]`: 首页顶部 4+ 个可定制活专题入口 `[{ topic_id, icon, label, cat }]`
  - `important_signals[]`: 今日重要事件列表（完全兼容 `interface_b.v1.2`）：
    - `rank`, `event_id`, `object_id`, `object_layer`, `company_group`, `title`, `source`, `source_tier`, `result_nature` (`fact|clue`), `biocheck_status`, `version_id`, `disclosed_date_cst`, `late_arrival_note`, `evidence_kind`, `related_media[]`, `guardrail_note`, `cross_domain_clues[]`（顺图 M8 查出的同靶点波及线索，前端必须用琥珀虚线框单列！）

### 接口 4：专题工作台与内参列表 `GET /api/v1/mobile/topics` 🟡
- **Query 参数**：公共参数 + `topic_id`（可选，按活专题筛选）
- **响应 `data`**：
  - `live_topics[]`: 我的活专题图标栏（含 `is_custom_mcp: true/false`，前端在最后固定追加 `+ 新建专题` 虚线图标）
  - `reports[]`: 专家内参/活专题报告列表 `[{ report_id, title, summary, badges[], biocheck_status, citation_count, published_at, version_id, cover_media_sha256, exportable_formats: ["docx","xlsx"] }]`

### 接口 5 & 6：LLM ＋ MCP 低代码自然语言定制专题 🟡
- **Step A 编译预览**：`POST /api/v1/mobile/topics/mcp-compile`
  - **请求 Body**：`{ "prompt": "帮我拉一个专题：盯住江苏和上海在做小核酸的企业，每周汇总 CDE 受理、III 期进展、FDA 警告信，并附管线原图。" }`
  - **响应 `data`**：
    - `suggested_topic_name`: `"小核酸苏沪"`
    - `recipe_id`: `"rcp_..."`
    - `mcp_tools[]`: `[{ slot: "本体范围", tool: "atlas.region_org_posture", readable: "地区.企业态势(江苏, 上海) × 小核酸" }, ...]`
    - `locked_guardrails`: `{ biocheck_required: true, fact_clue_separation: true, read_only_only: true }`
    - `dry_run_preview`: `{ status: "normal", matched_events_90d: 19, matched_media_charts: 3, sample_orgs: ["前沿生物", "瑞博生物"] }`
- **Step B 确认生成并置顶**：`POST /api/v1/mobile/topics/mcp-create`
  - **请求 Body**：`{ "recipe_id": "rcp_...", "topic_name": "小核酸苏沪", "pin_to_home": true }`
  - **响应 `data`**：返回新建好的 `topic` 对象与首篇实时生成的专题简报卡片；随后重刷接口 3 和接口 4 即可看到新专题已置顶！

### 接口 7：问雷达（豆包极简 AI 问答） `POST /api/v1/mobile/ask` 🟡
- **请求 Body**：
  ```json
  {
    "query": "江苏在 ADC 与小核酸赛道和上海、北京相比位次如何？",
    "mode": "structured_ontology",
    "conversation_id": null,
    "space_code": "320000"
  }
  ```
  - `mode`：`structured_ontology`（查数问图，走 Atlas 34+ 函数）或 `deep_synthesis`（深度研判，走 WeKnora 10 意图码 + MechEvidence + BioCheck）
- **响应 `data`**：
  - `conversation_id`, `routed_engine`, `verified_source_count`, `biocheck_status`
  - `facts[]`: `[{ text, citation_ids: ["c1"] }]`（确定事实段落）
  - `clues[]`: `[{ text, citation_ids: ["c3"] }]`（可能相关·线索段落，必须与 facts 分开渲染）
  - `citations[]`: `[{ id: "c1", label: "CDE CTR20254313", tier: "官方登记", version_id: "...", media_sha256: null }]`
  - `followups[]`: `["对比全球同靶点临床分期", "把此问题转为长期活专题"]`

### 接口 8：态势总览与区域位次对标 `GET /api/v1/mobile/radar/overview` 🟡
- **Query 参数**：公共 6 参数（切换 `space_code=320000` 江苏动态 vs `CN` 全国对标）
- **响应 `data`**：
  - `kpis[]`: 顶部 3 张客观指标卡 `[{ label, value, subtext }]`
  - `regional_benchmark[]`: 区域位次横向客观条形图 `[{ region: "江苏", count: 184, pct: 92, highlight: true }, ...]`
  - `m5_track_trends[]`: 热门赛道季度变点 `[{ track_id, name, new_trials_quarter, trend_label: "升温|领跑|回落", jiangsu_orgs, sparkline: [8,10,12,15,18] }]`
  - `top_orgs[]`: 重点药企客观活跃榜 `[{ object_id, name, tier_tag, events_90d_label }]`

### 接口 9：关键节点与美国专利悬崖日历 `GET /api/v1/mobile/calendar` 🟢
- **Query 参数**：`month`（`2026-12`）、`type`（`all | patent | trial | reg | tcm`）、`space_code`
- **响应 `data`**：
  - `event_dates[]`: 本月有事件的日期数组 `["2026-12-16", "2026-12-18", ...]`（供日历条打点）
  - `milestones[]`: `[{ milestone_id, date, date_precision: "exact|estimated_month", type, badge_label, title, org_name, source, version_id, is_reminded }]`

### 接口 10：全局对象秒查 `GET /api/v1/mobile/objects/search` 🟢
- **Query 参数**：`q`（支持药名/代号/公司名/股票代码/NCT/CTR/受理号/国药准字）、`limit`
- **响应 `data`**：`items[]`: `[{ object_id, object_layer: "L1|L2|L3|org|target", name, aliases[], badges[], in_backbone }]`

### 接口 11：对象三层档案与 1 跳图谱 `GET /api/v1/mobile/objects/{object_id}` 🟢
- **响应 `data`**：
  - `header`: `{ object_id, name_cn, name_en, object_layer, modality, in_backbone, backbone_source: "OptimusKG 3.2 (CC BY-NC-SA 4.0)" }`
  - `layer1_ingredient`: 靶点、作用方式（38 种细粒度药理边）、通路、底图收录适应症（**严禁标为“已获批”**）
  - `layer2_pipelines[]`: 在研临床试验与 CDE 受理列表（分期/状态/申办方/母集团/版本差异）
  - `layer3_products[]`: 获批产品列表（**`mah` 持有人与 `manufacturer` 实际生产企业严格分栏**，含 `rld` 参比标记）
  - `one_hop_graph`: `{ center_node, fact_edges[] (实线), clue_edges[] (虚线) }`

### 接口 12：原件溯源与 BioCheck 核验抽屉 `GET /api/v1/mobile/provenance/{version_id}` 🟢
- **响应 `data`**：
  - `version_id`, `sha256`, `biocheck_status`, `biocheck_summary`, `source_tier`, `source_name`, `disclosed_date`, `late_arrival_note`, `quoted_excerpt`, `original_url`（后端脱敏，**零个人联系人信息**）, `related_media[]`

### 接口 13：MinIO 原图受控预览 `GET /api/v1/mobile/media/{sha256}` 🟢
- **返回**：直接输出图片二进制流（`image/png` / `image/jpeg` / `image/svg+xml`），前端 `<img src="${BASE_URL}/api/v1/mobile/media/${sha256}" />` 即可直出信达中报 P19 管线图等真实原图。

### 接口 14：靶点机制证据评估 `POST /api/v1/mobile/mech/evaluate` 🟢
- **请求 Body**：`{ "target": "GLP1R", "disease": "MASH", "species": "human" }`
- **响应 `data`**：透传 `MechEvidence /v2/evaluate` 的证据等级、引文列表与 **`material_notes` 丢弃告警（前端必须完整透出不可隐藏）**。

---

## 四、给前端同学的 30 秒跑通步骤

1. 打开桌面文件夹里的 **`启动Mock服务.bat`**（或在终端执行 `python mock_server.py`），看到 `BioRadar Mock Server running at http://127.0.0.1:8787` 即成功；
2. 浏览器访问 `http://127.0.0.1:8787` 可直接点击测试全部接口，或把本目录的 **`openapi.yaml`** 直接导入 **Apifox / Postman** 自动生成前端 TypeScript 类型与接口封装；
3. 前端项目里统一定义一个常量 `const API_BASE = "http://127.0.0.1:8787"`，联调真实服务器时仅修改这一行即可无缝上线。
