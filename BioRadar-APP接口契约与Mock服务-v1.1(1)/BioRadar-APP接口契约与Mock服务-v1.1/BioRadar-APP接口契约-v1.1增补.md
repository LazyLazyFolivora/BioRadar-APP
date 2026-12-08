# BioRadar 移动 APP 接口契约 v1.1 增补（在 v1.0 上只加不改）

- 状态：v1.1 送审稿，2026-12-06。2 号产品起草，待 1 号产品核对“每个字段能不能从上游的工具和卡片里取到”、GPT 挑刺后定稿。
- **这份契约管的是 APP 前端和 APP 自己的后端之间的接口。** 上游（BioRadar 雷达底座）不提供这些接口，上游只提供给大模型调用的工具、卡片和核查服务；APP 后端怎么接上游，见同目录《01-上游对接说明》。
- 和 v1.0 的关系：**v1.0 的 14 个接口、路径、字段一个不删、一个不改名。** v1.1 只做三件事：加 9 个新接口；给老接口加可选字段；把几个枚举改成“开放枚举”。照 v1.0 写好的前端代码不用返工。
- 配套：同目录 `mock_server.py`（v1.1，零依赖，仍是 `http://127.0.0.1:8787`）、`openapi.yaml`（v1.1）。

---

## 一、为什么要有 v1.1：用户看到的是推文和研报，不是卡片

v1.0 的首页列表是一条条“事件卡”。领导和非研发用户不看卡片，他们看的是**推文、研报、APP 本身**。所以 v1.1 把内容分成三层，前端只和最上面一层打交道：

| 层 | 是什么 | 谁生产 | 前端怎么用 |
|---|---|---|---|
| 成品 | 推文（快讯、预警、研判提示）、研报（专题内参、周报） | **APP 自己的后端**：拿下面的半成品，交给大模型润色后发出，稿子带着用到的卡片 | **首页、专题页、通知里展示的就是它** |
| 半成品 | 事实卡、研判卡、专题配方跑出的结构化结果 | 上游（BioRadar 雷达底座），不归 APP 这边开发 | 不单独成页；只出现在成品的“依据”里 |
| 原件 | 官方登记、公告、说明书、年报页图 | 采集 | 点引用角标弹出的溯源抽屉（v1.0 接口 12、13，不变） |

一句话：**成品给人看，半成品和原件给人查。** 每篇成品的每一句都能点回半成品和原件，这是这个产品和普通资讯 APP 的区别，也是前端最要做好的一个交互。

---

## 二、全局约定的变化（3 条）

### 2.1 所有枚举都是“开放枚举”

后端以后可能加新值。前端遇到不认识的枚举值**不许报错、不许白屏**，按下面的兜底显示：

| 字段 | v1.0 的值 | v1.1 新加的值 | 遇到不认识的值怎么办 |
|---|---|---|---|
| 信封 `status` | `normal` `partial_coverage` `unresolved` `ambiguous` | `slot_empty`（这个来源还没接，如医保价、中国专利）、`not_built`（这类汇总还没建）、`unreplayable`（这段历史回放不了）、`pending_review`（等人工核对） | 当 `partial_coverage` 处理：琥珀小条显示 `coverage_statement`，**不显示 0** |
| `result_nature` | `fact` `clue` | `judgment`（研判，见第四节） | 当 `clue` 处理（琥珀虚线） |
| `biocheck_status` | `passed` `pending` `flagged` | `insufficient`（依据不够，没法判）、`not_applicable` | 当 `pending` 处理 |
| `object_layer` | `L1` `L2` `L3` `org` `target` | `event`（事件）、`site`（生产场地）、`disease`（疾病）、`modality`（技术路线）、`literature`（文献）、`regulatory_doc`（法规文件） | 用通用详情页（见 6.1） |
| `source_tier` | 五档 | 不加 | 显示原字符串 |

### 2.2 信封加三个可选字段

```json
{
  "code": 0, "status": "normal", "message": "ok",
  "contract_version": "v1.1",
  "coverage_statement": "……",
  "coverage": { "numerator": 31, "denominator": 43, "unit": "家企业已认准属地", "as_of": "2026-12-06" },
  "sources_fresh_to": { "cde": "2026-12-05", "clinicaltrials": "2026-12-05", "fda_warning_letters": "2026-12-04" },
  "mock": true,
  "total": 5,
  "data": {}
}
```

- `coverage`：覆盖的分子分母。有就显示成“31/43 家已认准属地”，没有就不显示。
- `sources_fresh_to`：各来源采到哪一天。前端只在“数据说明”页或长按时显示，平时不用管。
- `mock`：Mock 服务返回 `true`，真的 APP 后端不返回或返回 `false`。**建议前端在 `mock=true` 时页面角落显示“演示数据”四个字**，防止演示数据被当真。

### 2.3 所有时间一律北京时间字符串

`YYYY-MM-DD` 或 `YYYY-MM-DD HH:mm`，和 v1.0 一样。前端不做时区换算。

---

## 三、通用结构“文稿”：推文和研报共用一套

推文详情和研报详情返回同一种结构，前端写一个渲染器就够。

```json
{
  "doc_id": "art_20261206_001",
  "doc_type": "article",
  "kind": "news",
  "title": "恒瑞 SHR-8068 联合方案胆道癌三期完成登记",
  "lead": "一句话导语，列表页和通知里用。",
  "cover_media_sha256": null,
  "published_at": "2026-12-06 08:30",
  "updated_at": "2026-12-06 08:30",
  "revision": 1,
  "topic_ids": ["topic_frontier"],
  "tags": ["ADC", "三期"],
  "object_refs": [{ "object_id": "drug:L1:adebrelimab", "name": "阿得贝利单抗", "object_layer": "L1" }],
  "nature_label": "fact_report",
  "verify": { "status": "passed", "checked_at": "2026-12-06 08:28", "checked_sentences": 6, "unsupported_sentences": 0 },
  "confidence_parts": [],
  "blocks": [],
  "citations": [],
  "judgment": null,
  "corrections": [],
  "based_on": { "cards": 2, "originals": 3 },
  "exportable_formats": [],
  "my_mark": null
}
```

字段说明：

| 字段 | 取值 | 说明 |
|---|---|---|
| `doc_type` | `article` 推文、`report` 研报 | 决定用推文版式还是研报版式 |
| `kind` | 推文：`news` 快讯、`alert` 预警、`judgment` 研判提示、`correction` 更正说明；研报：`brief` 内参、`weekly` 周报、`special` 专题 | 开放枚举，决定列表上的小标签 |
| `nature_label` | `fact_report` 事实报道、`judgment_note` 研判提示、`mixed` 两者都有 | 列表和标题栏的颜色：事实翠绿、研判琥珀 |
| `revision` | 整数，从 1 起 | 大于 1 说明改过，标题旁显示“已更正” |
| `verify` | 见上 | 标题下那行“已逐句核查 6 句” |
| `based_on` | 两个整数 | 文末“依据：2 张卡、3 份原件”，点开是引用列表 |
| `my_mark` | `useful` `useless` `known` 或 `null` | 当前用户的三态反馈 |

### 3.1 正文块 `blocks[]`

正文是一个数组，按顺序渲染。每块有 `block_id` 和 `type`。**遇到不认识的 `type` 直接跳过**。

| `type` | 字段 | 怎么画 |
|---|---|---|
| `heading` | `level`（1–3）、`text` | 小标题；研报的目录由 `level=1` 的块生成 |
| `paragraph` | `text`、`nature`、`citation_ids[]` | 段落。`nature=fact` 正常显示；`clue` 或 `judgment` 左侧加琥珀竖线。段尾按 `citation_ids` 画角标 `[1][2]`，点了弹溯源抽屉 |
| `bullet_list` | `items[]`：每项 `text`、`nature`、`citation_ids[]` | 列表 |
| `stat_row` | `items[]`：每项 `label`、`value`、`unit`、`subtext`、`citation_ids[]` | 一行两到三个数字块。**数字原样显示，前端不许自己算、不许四舍五入** |
| `figure` | `media_sha256`、`caption`、`citation_id` | 图。地址是 v1.0 接口 13 |
| `table` | `columns[]`、`rows[][]`、`caption`、`citation_ids[]` | 表格，横向可滑 |
| `callout` | `tone`（`info` `warn`）、`text` | 提示条 |
| `coverage_note` | `text` | 灰色小字的口径说明，如“只统计已认准属地的 31 家” |
| `judgment_box` | `judgment_id` | 研判框，内容取文稿顶层的 `judgment`（见第四节） |

### 3.2 引用 `citations[]`

```json
{ "id": "c1", "label": "CDE CTR20254313", "tier": "官方登记", "source_tier": "official_structured",
  "version_id": "vid_ctr20254313", "media_sha256": null, "card_id": "b59bd8…",
  "support_level": "stated_done", "support_note": null }
```

- `version_id` 有值：点角标调 v1.0 接口 12 弹溯源抽屉。
- `support_level`：原文到底支撑到哪一步。`stated_done` 原文说已经发生；`stated_plan` 原文只说了打算（如“拟启动三期”）；`reported_at_meeting` 会议上报告的、还没正式发表；`inferred` 推出来的。**不是 `stated_done` 的，角标旁显示 `support_note` 那句话**（如“公告只说拟启动，是否启动要看登记”）。

### 3.3 把握分段 `confidence_parts[]`

不打总分。把握是几段各说各的，哪段没有就写没有。

```json
[
  { "part": "original",      "label": "原件",     "state": "ok",      "text": "3 份官方原件，均可点开" },
  { "part": "verification",  "label": "逐句核查", "state": "ok",      "text": "6 句全部有依据" },
  { "part": "mechanism",     "label": "机制评价", "state": "missing", "text": "这条不涉及机制" },
  { "part": "graph",         "label": "关联覆盖", "state": "partial", "text": "同靶点药 156 个，其中 41 个已人工核对" },
  { "part": "corroboration", "label": "旁证",     "state": "ok",      "text": "登记库和公司公告两处一致" },
  { "part": "replay",        "label": "历史回放", "state": "missing", "text": "这类提示还没做过历史回放" }
]
```

- `state`：`ok` `partial` `missing` `pending`，开放枚举。画成一排小标签，`ok` 绿、`partial` 和 `pending` 琥珀、`missing` 灰。点开看 `text`。
- **前端不许把它合成一个分数、一个星级或一个百分比。**

### 3.4 更正记录 `corrections[]`

```json
[{ "revision": 2, "at": "2026-12-07 09:10", "type": "correction",
   "summary": "试验状态由“招募中”更正为“已撤回”",
   "before": "累计推迟 608 天，仍在招募", "after": "试验已于 2026-06 撤回", "reason": "登记库出了新版本" }]
```

- `type`：`correction` 更正、`withdrawal` 撤回。
- 有更正的文稿：标题旁显示“已更正”；正文最上面固定一个提示条显示最近一条的 `summary`，点开看前后对比。
- `type=withdrawal` 的文稿：正文整体置灰，顶部红条“本文已撤回”加 `reason`。**不要从列表里删掉它**，读过的人要能看到它被撤回了。

---

## 四、研判：除了事实和线索之外的第三种东西

研判是“值得盯、但还没坐实”的判断，比如“这家厂收到警告信，同厂另外三个品种可能受影响”。它和事实的区别是：**它可能错，所以必须带着“别的解释”和“什么情况下算它错”一起出现，而且有生命周期。**

```json
{
  "judgment_id": "jdg_20261206_003",
  "claim": "某受托生产厂收到警告信，同厂 3 个品种存在断供风险",
  "why_flagged": "警告信点名无菌保证缺陷；3 个品种的在产厂家只有这一家",
  "alternatives": ["企业可能已备有第二供应场地但未公开", "缺陷可能只涉及其他产线"],
  "falsifiers": ["30 天内企业公告已整改并通过复查", "目录集出现新的生产企业"],
  "review_by": "2027-01-05",
  "state": "tracking",
  "state_history": [
    { "state": "open",     "at": "2026-12-06 08:30", "note": "立案" },
    { "state": "tracking", "at": "2026-12-06 08:31", "note": "已推送给关注该专题的 2 人" }
  ],
  "priority": "high",
  "evidence_strength": "single_source"
}
```

| 字段 | 说明 |
|---|---|
| `alternatives` | 别的解释。必须显示，标题“也可能是” |
| `falsifiers` | 出现什么情况就说明判断错了。必须显示，标题“出现以下情况则撤回” |
| `review_by` | 哪天回头再看 |
| `state` | `open` 刚立、`tracking` 跟踪中、`confirmed` 已坐实、`refuted` 已证伪、`expired` 到期未见下文、`corrected` 已更正。开放枚举 |
| `priority` | `high` `normal`：提醒的轻重，由“后果多大、等不等得起”决定 |
| `evidence_strength` | `single_source` 孤证、`multi_source` 多处印证、`pattern` 多条记录拼出来的。**轻重和证据强弱是两回事，分开显示，不要合并** |

怎么画：琥珀色边框的框，顶上一行“研判 · 跟踪中 · 2027-01-05 复看”，下面依次是判断、为什么提、也可能是、出现以下情况则撤回、状态时间线。`confirmed` 换成绿色，`refuted` 置灰加删除线。

---

## 五、新增接口（9 个）

公共查询参数和 v1.0 的 6 个一样，都可不传。

### N1 推文流 `GET /api/v1/mobile/feed`

首页列表改用它。v1.0 的 `pulse` 继续提供顶部数字条和置顶专题；`pulse.important_signals` 保留不动，不想改的页面可以继续用。

- 参数：公共 6 个，加 `kind`（`all` `news` `alert` `judgment` `correction`）、`topic_id`、`since`（只要这个时间之后的）、`page`、`page_size`。
- `data`：

```json
{
  "items": [{
    "doc_id": "art_20261206_001", "doc_type": "article", "kind": "news",
    "title": "……", "lead": "……", "cover_media_sha256": null,
    "published_at": "2026-12-06 08:30", "revision": 1, "has_correction": false, "withdrawn": false,
    "nature_label": "fact_report", "verify_status": "passed",
    "tags": ["ADC"], "topic_ids": ["topic_frontier"],
    "object_refs": [{ "object_id": "drug:L1:adebrelimab", "name": "阿得贝利单抗", "object_layer": "L1" }],
    "judgment_state": null
  }],
  "unread_notices": 2,
  "next_page": 2
}
```

### N2 推文详情 `GET /api/v1/mobile/articles/{doc_id}`

返回第三节的完整“文稿”。

### N3 研报详情 `GET /api/v1/mobile/reports/{report_id}`

`report_id` 就是 v1.0 接口 4 里 `reports[].report_id`。返回第三节的“文稿”（`doc_type=report`），另加：

- `toc[]`：`[{ block_id, text }]`，目录。
- `authored_by`：`expert` 专家定稿、`recipe` 活专题自动生成、`mixed`。
- `recipe_id`：是活专题生成的才有。

### N4 研报导出 `GET /api/v1/mobile/reports/{report_id}/export?format=docx`

返回文件流。`format` 取 `exportable_formats` 里有的值。Mock 服务对 `docx` 返回一个很小的示例文件，另支持 `format=md`。

### N5 研判列表与详情

- `GET /api/v1/mobile/judgments`，参数：公共 6 个，加 `state`（可多个，逗号分隔）、`topic_id`。`data.items[]` 是第四节的结构，另带 `doc_id`（提它的那篇推文）。
- `GET /api/v1/mobile/judgments/{judgment_id}`，返回单个，另带 `related_docs[]`。

入口建议放在“专题”页顶部一个“在跟的研判”横条，不用新开底部标签。

### N6 通知 `GET /api/v1/mobile/notifications`

APP 没有做系统推送之前，用它轮询（建议打开 APP 时和每 5 分钟各拉一次）。

- 参数：`since`、`unread_only`（`true` `false`）、`page`、`page_size`。
- `data.items[]`：

```json
{ "notice_id": "ntc_001", "type": "correction", "title": "一篇你读过的推文已更正",
  "summary": "试验状态由“招募中”更正为“已撤回”",
  "doc_id": "art_20261205_007", "doc_type": "article", "judgment_id": null, "topic_id": null,
  "created_at": "2026-12-07 09:10", "read": false }
```

- `type`：`new_doc` 新推文或新研报、`correction` 更正、`withdrawal` 撤回、`judgment_update` 研判状态变了、`topic_update` 关注的专题有新内容。开放枚举。
- **`correction` 和 `withdrawal` 是这个产品的信用所在**：只发给读过或收到过原文的人，前端在通知列表里要置顶、标红点，不能和普通新消息混在一起被划走。

`POST /api/v1/mobile/notifications/read`，Body：`{ "notice_ids": ["ntc_001"] }` 或 `{ "all": true }`。

### N7 专题订阅 `POST /api/v1/mobile/topics/{topic_id}/subscribe`

Body：`{ "push": true }`。返回该专题对象。v1.0 接口 4 的 `live_topics[]` 每项加 `subscribed`（布尔）。

### N8 文稿反馈 `POST /api/v1/mobile/docs/{doc_id}/feedback`

Body：`{ "mark": "useful" }`，取值 `useful` `useless` `known`，传 `null` 取消。v1.0 的卡片反馈接口保留。

### N9 数据说明 `GET /api/v1/mobile/meta`

给“关于数据”页用，也方便前端启动时自检。

```json
{
  "contract_version": "v1.1",
  "sources": [{ "code": "cde", "name": "药审中心", "fresh_to": "2026-12-05", "state": "active" }],
  "not_connected": [{ "code": "nhsa_price", "name": "医保谈判与集采价格", "note": "还没接入，相关问题会明确回答“暂无此来源”" },
                    { "code": "cn_patent", "name": "中国专利", "note": "还没接入" }],
  "enums": { "status": ["normal", "partial_coverage", "unresolved", "ambiguous", "slot_empty", "not_built", "unreplayable", "pending_review"] }
}
```

---

## 六、老接口加的可选字段

| v1.0 接口 | 加什么 | 说明 |
|---|---|---|
| 3 `pulse` | `important_signals[]` 每项加 `doc_id`、`headline`、`lead` | 有对应推文时给出，点列表项进 N2 |
| 4 `topics` | `live_topics[]` 每项加 `subscribed`；`reports[]` 每项加 `doc_type`、`kind`、`revision`、`has_correction` | |
| 5 `mcp-compile` | `mcp_tools[].tool` 的取值换成新的 11 个工具名（如 `scope.slice`、`facts.aggregate`、`graph.hop`、`evidence.search`、`verify.run`） | 前端只显示 `slot` 和 `readable`，不要对 `tool` 的值写死判断 |
| 6 `mcp-create` | 返回里加 `first_report_id` | 建完直接进 N3 |
| 7 `ask` | 加 `judgments[]`（和 `facts[]`、`clues[]` 并列，三段分开画）；加 `answer_blocks[]`（和第三节 `blocks` 同结构，前端可直接复用文稿渲染器）；加 `confidence_parts[]`；加 `not_covered[]`（问到了但库里没有的来源，如医保价） | `not_covered` 非空时要明白显示“以下内容暂无数据来源”，不能只是不提 |
| 8 `radar/overview` | 参数加 `locality_basis`（`hq` 总部、`trial_site` 试验地、`plant` 产线，默认 `hq`）；`regional_benchmark[]` 每项加 `rank`（可为 `null`）、`coverage`（分子分母）、`dimension_kind`（`official_region` 行政区、`custom_list` 自定义名单）、`list_name`、`list_version`；`data` 加 `rank_withheld_reason`；`m5_track_trends[].trend_label` 加 `样本不足`、`未回放` | **`rank` 为 `null` 时不画名次、不排高低，按后端给的顺序列出，并显示 `rank_withheld_reason`。** 自定义名单的条要标出名单名，别让人以为是官方统计 |
| 10 `objects/search` | `object_layer` 按 2.1 的开放枚举 | |
| 11 `objects/{id}` | 加 `sections[]`：`[{ section_id, title, kind, items }]`，`kind` 取 `kv` `list` `timeline` `docs` | 见 6.1 |
| 12 `provenance` | 加 `support_level`、`support_note`、`confidence_parts[]` | |
| 14 `mech/evaluate` | 响应加 `molecule_level` 和 `route_level` 两段，各有 `verdict`、`support[]`、`counter[]`、`gaps[]` | **单个分子的证据和整条技术路线的证据分两栏画，不许合成一个结论** |

### 6.1 通用对象页

`object_layer` 是药三层（`L1` `L2` `L3`）时照 v1.0 的三层档案画。其他类型（企业、靶点、事件、场地、疾病、技术路线、文献）一律用 `header` 加 `sections[]` 画：`kv` 画成两列键值，`list` 画成列表，`timeline` 画成时间线，`docs` 画成相关推文和研报列表（点了进 N2、N3）。这样以后后端加新的对象类型，前端不用发版。

---

## 七、前端必须守的 8 条

1. 不认识的枚举值、不认识的块类型，兜底显示或跳过，不报错。
2. 所有数字原样显示。不自己加总、不算百分比、不排名。
3. 事实、线索、研判三种颜色分开，永远不混在一段里。
4. 每个引用角标都能点开到原件。
5. 把握分段显示，不合成总分。
6. 状态不是 `normal` 时不显示 0，显示 `coverage_statement`。
7. 更正和撤回要让读过的人看得见：通知置顶、文稿标记、撤回不删。
8. `mock=true` 时显示“演示数据”。

---

## 八、先做什么

| 优先级 | 做什么 | 对应屏 |
|---|---|---|
| 第一批（领导要看的实物） | N1 推文流、N2 推文详情、N3 研报详情、文稿渲染器（块、角标、溯源抽屉）、N6 通知和“已更正”标记、状态兜底 | 01 首页、02 专题页、06 的溯源抽屉 |
| 第二批 | 研判框和 N5、把握分段、N7 订阅、N8 反馈、问雷达复用文稿渲染器、N4 导出 | 02、03 |
| 第三批 | 态势页的属地口径和名次留空、通用对象页、机制评价两栏、N9 数据说明 | 04、06 |

## 九、以后会不会再变

- 不会变：路径、已有字段名、信封结构、文稿和块的结构。
- 会变的只有三样：枚举值会增加；可选字段会增加；Mock 里的示例内容换成真数据。
- APP 后端就绪后，前端只改一行 `BASE_URL`。届时名次、属地这些字段可能暂时是 `null` 或 `not_built`，这是照实反映数据状况，不是故障，前端按上面的规则显示即可。

---

## 十、按上游实际情况核对后补进来的值和字段（12-06 晚）

上游（1 号线）拿这份增补稿对了一遍他们的真实代码，下面这些都收进 v1.1。全部是新增的枚举值或可选字段，前面各节的结构不变；前端按 2.1 的兜底规则，本来就不会被新值弄坏。

| 位置 | 新增 | 前端怎么显示 |
|---|---|---|
| 信封 `status` | `channel_not_covered`（这个渠道没覆盖到）、`pending_quota_exhausted`（核查名额用完，还在排队）、`history_closed`（历史只开放到某一天） | 都按“覆盖不全”处理：琥珀小条加 `coverage_statement` |
| `result_nature` | 上游把线索叫 `lead`。APP 后端统一转成 `clue` 再给前端；前端若收到 `lead`，当 `clue` 画 | 琥珀虚线 |
| `biocheck_status` | `verified_template`（按固定模板生成的确定事实，程序自核通过）、`pending_quota_exhausted` | 前者当 `passed`，后者当 `pending` |
| 文稿 `verify` | 可选 `allow_auto_publish`（布尔）、`mode` | 不用显示；`allow_auto_publish=false` 的文稿不应出现在推文流里，若出现按“待核”标 |
| `confidence_parts[].part` | `coverage_and_freshness`（覆盖和新鲜度：这件事涉及的来源采到哪天、覆盖了多少） | 多一个小标签 |
| `confidence_parts[].state` | `unreplayed`（这类提示还没做过历史回放） | 琥珀色，文字显示“未回放”，和灰色的 `missing` 区分开 |
| 研判 `state` | `corroborated`（有了旁证）、`retracted`（已撤回）、`closed`（事情已有结局，结案）、`decayed`（到期没下文，同 `expired`） | `corroborated` 同跟踪中但加“已有旁证”；`retracted` 同 `refuted` 置灰；`closed` 灰色加“已结案” |
| 研判对象 | 可选 `alert_level`：`alert` 预警、`worth_watching_hint` 值得跟；可选 `event_key`。`why_flagged`、`priority`、`evidence_strength` 改为可选（上游暂时不一定给，没有就不画那一行） | `worth_watching_hint` 时研判框标题写“值得跟”，不写“预警” |
| 通知 `type`、更正 `corrections[].type` | `terminal_closure`（事情有了结局，如试验撤回、终止，这条线到此结案） | 和更正一样置顶；文稿顶部提示条写“已结案”加 `summary` |
| 通知单条 | 可选 `event_key`、`field_diffs[]`：`[{ field, label, before, after }]` | 有 `field_diffs` 就逐行画“旧值 → 新值” |
| N7 订阅、v1.0 接口 6 `mcp-create` 的返回 | 可选 `effective_status_after_action`（一句话：这一步之后实际会发生什么，如“定义已存，推送未启用”） | **原样显示这句话。不许自己写“订阅成功，将为您推送”** |
| 信封、`ask`、`objects/{id}`、`radar/overview` 的 `data` | 可选 `guardrail_notice`（上游明说不许据此下某种结论，如“本分组来自文本线索，不得据此排名”） | 有就用琥珀提示条显示在结果上方 |
| `radar/overview` 的 `m5_track_trends[]` | 可选 `replay_status`（`passed` `unreplayed` `failed`）、`alert_level` | `unreplayed` 时趋势标签旁加“未回放” |
| N9 `not_connected[]` | 现阶段还会有 `production_site`（生产场地）、`org_region_attribution`（企业属地） | 照列 |
| 接口 14 的 `molecule_level`、`route_level` | 各加可选 `status`（`completed` `no_research_material` `skipped` `not_configured`）、`proposition`（送去评的那句话） | `status` 不是 `completed` 时这一栏显示“暂无可评的研究材料”，不留白 |

命名以本契约为准，不改：属地口径 `locality_basis` 用 `hq` `trial_site` `plant`；监测池 `js_focus_43`；医保价来源代号 `nhsa_price`。上游内部叫法不同的，由 APP 后端转换，对照表见《01-上游对接说明》。
