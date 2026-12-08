# BioRadar 移动 APP 接口契约 v1.2 增补：卡片标签与社媒评议（在 v1.0、v1.1 上只加不改）

- 状态：v1.2 增补，2026-12-07。2 号线起草。字段名如果上游落地时有出入，会在第十节更新。
- **这次加了什么：** 卡片上多了可点击的对象标签（企业、药品、靶点、适应症、技术路线、事件类型）；一张卡可以挂“专家评议”；多了一种“线索卡”（社媒独有、还没有官方来源证实的消息）；推文流多了栏目和文字标签两个筛选参数；多了两个新接口：标签同类流（N10）和标签概况卡（N11）。
- **已经照 v1.0、v1.1 写好的代码不用改。** v1.0 的 14 个接口、v1.1 的 9 个接口，路径、字段名、结构一个都没动。v1.2 只做三件事：加可选字段；给开放枚举加新值；加两个新接口。
- 这份契约有两部分：**A 部分**说上游卡片多了哪些字段（APP 后端要读）；**B 部分**说 APP 前端和 APP 后端之间的接口多了什么（前后端都要看）。三方关系和 v1.1 一样：APP 前端 ←（`/api/v1/mobile/*`）→ APP 后端 ←（调 MCP 工具，拿上游卡片）→ 上游 BioRadar。
- 配套：同目录 `mock_server.py`、`openapi.yaml`、`selftest.py` 已同步支持 v1.2，地址仍是 `http://127.0.0.1:8787`。

---

## 一、这次的内容一眼看完

| 位置 | 加了什么 | 对老代码的影响 |
|---|---|---|
| A 上游卡片 | `entity_tags`、`unlinked_mentions`、`commentary`、`commentary_stats`、`lead_card` 和它的 `lead` 对象；`column_code` 的取值 | 无。都是可选字段和开放枚举的新值 |
| B1 推文流 `feed` | 列表项加 `entity_tags`、`column_code`、`commentary_count`、`has_new_commentary`、`card_kind`；查询参数加 `column`、`label` | 无。不传新参数，返回的条目和以前一样（多了新字段，另有 2 条线索卡） |
| B2 文章详情 | 正文块加 `expert_commentary`、`lead_notice` 两种类型；文章对象加 `entity_tags`、`unlinked_mentions`、`commentary_stats` | 无。v1.1 本来就要求遇到不认识的块类型直接跳过 |
| B3 N10 | `GET /api/v1/mobile/tags/{tag_id}/feed` 标签同类流 | 新接口 |
| B4 N11 | `GET /api/v1/mobile/tags/{tag_id}/summary` 标签概况卡 | 新接口 |
| 信封 `status` | 新值 `summary_unavailable` | 不认识就按“覆盖不全”处理，v1.1 已有这条规矩 |

---

## 二、全局约定

### 2.1 新增的开放枚举值

和 v1.1 一样，所有枚举都是开放枚举。前端遇到不认识的值不许报错、不许白屏，按下表兜底。

| 字段 | 已知的值 | 不认识的值怎么办 |
|---|---|---|
| 标签 `kind` | `org` 企业、`drug` 药品、`target` 靶点、`indication` 适应症、`modality` 技术路线、`event_type` 事件类型 | 当普通标签显示，仍然可点，走 N10 |
| `column_code` | `regulatory` 监管、`industry` 产业、`clinical` 临床、`research` 科研、`frontline` 一线 | 不显示栏目小标签，但这条仍显示在“全部”里 |
| `card_kind` | `fact` 事实、`judgment` 研判、`lead` 线索 | 当 `fact` 处理 |
| 评议 `platform` | `x`、`bluesky` | 显示平台原字符串 |
| 评议 `account_tier` | `official_fast` 官方快讯、`media` 媒体、`expert` 专家 | 显示原字符串，当“专家”样式 |
| 评议 `stance` | `support` 支持、`question` 质疑、`supplement` 补充 | 当“补充”处理 |
| 正文块 `type` | 新增 `expert_commentary`、`lead_notice` | 直接跳过（v1.1 的老规矩） |
| 信封 `status` | 新增 `summary_unavailable`（这个标签暂时没有概况卡） | 当 `partial_coverage` 处理：琥珀小条显示 `coverage_statement` |

### 2.2 信封的 `contract_version` 不变

信封里的 `contract_version` 仍写 `v1.1`，免得已经写了“必须等于 v1.1”这类判断的代码出问题。想知道服务支不支持 v1.2，看 N9 数据说明 `GET /api/v1/mobile/meta` 里新增的 `addenda`（Mock 返回 `["v1.2"]`），`enums` 里也多了 `tag_kind`、`column_code`、`card_kind` 等几项。

### 2.3 时间、`mock` 标记

照旧：时间一律北京时间字符串；`mock=true` 时页面角落显示“演示数据”。

---

## 三、A 部分：上游卡片新增的可选字段

这一部分写的是上游卡片（事实卡、线索卡）上多了什么。APP 后端拉到卡以后，按需要搬进自己的推文和接口里。**全部是可选字段，老卡没有这些字段，读的时候按“没有”处理。**

### A1 `entity_tags`：可点击的对象标签

数组，每项一个标签：

| 字段 | 类型 | 可空 | 说明 | 示例 |
|---|---|---|---|---|
| `tag_id` | 字符串 | 否 | 标签编号。当不透明字符串用，只做相等比较和建索引 | `target:ERBB2` |
| `kind` | 字符串 | 否 | 六类之一，开放枚举（见 2.1） | `target` |
| `label` | 字符串 | 否 | 显示名 | `HER2` |

`tag_id` 的写法，按类别不同：

| `kind` | `tag_id` 怎么来 | 示例 | 备注 |
|---|---|---|---|
| `org` 企业 | 上游库里的规范编号，就是上游工具 `entity_resolve` 返回的那个，原样使用，不要自己拼 | `org:registry_name:karyopharm therapeutics` | 真卡里的编号，里面有空格。Mock 里用的是 Mock 自己对象的编号 |
| `drug` 药品 | 同上 | `drug:name:selinexor`、`drug:dev_code:HSK57194` | 真卡里的编号。有的以药名为准，有的以研发代号为准 |
| `target` 靶点 | `target:` 加标准基因符号 | `target:XPO1` | `label` 可以是常用名，如 `HER2` |
| `indication` 适应症 | `indication:` 加标准疾病编号 | `indication:MONDO_0044903` | 只在上游对得上时才有，覆盖不全 |
| `modality` 技术路线 | 受控短码 | `modality:adc` | 初期很少 |
| `event_type` 事件类型 | `event:` 加事件类型码 | `event:clin_status_change` | 真卡里出现过的事件类型码见下 |

真卡（上游 12-07 晚交的 7 张）里出现过的事件类型码：`reg_class1_ind`、`ind_approval_phase3_nda`、`clin_status_change`、`res_top_journal_linked`、`reg_accelerated`；线索卡样例里还有 `frontline_clue`。完整码表以上游为准，会增加。

**规矩：APP 不自己造标签。** 标签只来自上游卡片。`tag_id` 里有冒号，也可能有别的符号，不要拆开它、解析它，更不要用正则判断格式。

### A2 `unlinked_mentions`：认不上的名字

字符串数组。原文里提到、但上游认不上库里对象的名字，如“某个只有研发代号的候选药”。**只展示，不可点。** 没有就是空数组或不给这个字段。

### A3 `tags`（文字标签）不变

卡上原来就有的 `tags`（字符串数组，如“加快通道”“顶刊”“药学与质量”）保持不变。它是文字标签，和 `entity_tags` 是两回事：文字标签用来分组和筛选，对象标签用来点进去看同类内容。

**首页“药学”页签的变化：** 上游不再有单独的药学栏。APP 首页“药学”页签改为按文字标签 `药学与质量` 筛出来的视图，即 `GET /api/v1/mobile/feed?label=药学与质量`。

### A4 `commentary`：专家评议

数组，挂在一张事实卡或线索卡上。每项：

| 字段 | 类型 | 可空 | 说明 | 示例 |
|---|---|---|---|---|
| `commentary_id` | 字符串 | 否 | 评议编号。上游用确定性编号：X 的帖子是 `x:<帖子编号>`，Bluesky 的是 `bsky:<rkey>`；同一条评议，编号不变 | `x:1999000000000000001`、`bsky:3lbexample00001` |
| `author_name` | 字符串 | 否 | 发帖人显示名 | `示例专家甲` |
| `author_handle` | 字符串 | 否 | 账号名 | `@example_expert_a` |
| `platform` | 字符串 | 否 | `x` 或 `bluesky`，开放枚举 | `x` |
| `account_tier` | 字符串 | 否 | `official_fast` 官方快讯、`media` 媒体、`expert` 专家，开放枚举 | `expert` |
| `posted_at` | 字符串 | 否 | 发帖时间，带时区的时间。北京时间或 ISO-8601 两种写法都可能出现，APP 两种都要能解析 | `2026-12-06 10:05` 或 `2026-12-06T02:05:00Z` |
| `source_url` | 字符串 | 否 | 帖子链接 | `https://example.org/post/1` |
| `quote_original` | 字符串 | 否 | 原帖里的一两句原文 | `（示例原文）……` |
| `points_zh` | 字符串数组 | 否 | 1 到 6 条中文要点，通常 2 到 4 条 | `["认为……", "提醒……"]` |
| `stance` | 字符串 | 否 | `support` 支持、`question` 质疑、`supplement` 补充，开放枚举 | `support` |
| `has_image_unread` | 布尔 | 否 | 帖子带图，但要点没有读图 | `false` |
| `verify_status` | 字符串 | 否 | 固定为 `opinion_extracted_unverified`，意思是“观点摘录，未核实” | `opinion_extracted_unverified` |

`platform`、`account_tier`、`stance` 三项：上游的字段定义里只约束为非空字符串；上表列的是双方约定的取值，APP 遇到没见过的值，按 2.1 的兜底处理。

评议永远是观点，不是事实。`verify_status` 固定，没有“已核实”这个值。

### A5 `commentary_stats`：评议统计

| 字段 | 类型 | 可空 | 说明 | 示例 |
|---|---|---|---|---|
| `primary_source_count` | 整数 | 否 | 原始信源数 | `1` |
| `commentator_count` | 整数 | 否 | 评议人数 | `3` |
| `folded_mention_count` | 整数 | 否 | 被折叠的“另有 N 位提及” | `4` |

**规矩：评议人数多不代表事实更可靠。APP 不要把它算进把握度。** 把握度仍然只看 v1.1 的 `confidence_parts` 那几段。

### A6 新的卡片类型 `lead_card`（线索卡）

上游的 `card_type` 是开放枚举，新增 `lead_card`。它说的是：社媒独有、还没有官方来源证实的消息。它比事实卡多一个 `lead` 对象：

| 字段 | 类型 | 可空 | 说明 | 示例 |
|---|---|---|---|---|
| `claim_zh` | 字符串 | 否 | 说了什么 | `社媒称……已登记` |
| `claimed_by` | 字符串 | 否 | 谁说的 | `示例专家甲（@example_expert_a）` |
| `unverified_note` | 字符串 | 否 | 固定文案类 | `某某的说法，未经官方证实` |
| `alternatives` | 字符串数组 | 否 | 别的解释 | `["可能是记错了"]` |
| `confirm_if` | 字符串 | 否 | 看到什么算证实 | `登记平台出现对应登记号` |
| `refute_if` | 字符串 | 否 | 看到什么算证伪 | `复看日前查不到记录` |
| `promoted_to_card_id` | 字符串 | 是 | 日后被官方证实并入某张事实卡时填那张卡的编号 | `b59bd8…` 或 `null` |
| `lead_days` | 整数 | 是 | 比官方早了几天 | `3` 或 `null` |

线索卡的栏目是 `frontline`（一线）。

上游对线索卡还有三条约束：

- 上游 `result_nature` 固定为 `lead`。这是该字段的新取值，前端按开放枚举处理（v1.0、v1.1 里这个字段已有 `fact`、`clue` 等值）。
- 上游 `alert_level` 固定为 `worth_watching_hint`。
- `lead_days` 不小于 0。

### A7 `column_code`：栏目

卡上的栏目字段，开放枚举：

| 取值 | 含义 |
|---|---|
| `regulatory` | 监管 |
| `industry` | 产业 |
| `clinical` | 临床 |
| `research` | 科研 |
| `frontline` | 一线（社媒独有的线索卡在这一栏） |

上游目前定义了这五个值；`frontline` 这一栏在上游是默认关闭的，开启前不会收到这一栏的卡。

### A8 卡上另外三个你会看到的字段

7 张真卡上还带着三个字段，下面照上游 v1.2 字段定义文件里的说明转述，含义以上游说明为准。这三个字段 APP 不需要读，也不需要往外传。

| 字段 | 类型 | 上游说明 | 示例（取自 7 张真卡） |
|---|---|---|---|
| `topic_id` | 字符串，1 到 64 个字符 | 可选。专题或关注清单的编号 | `news_home` |
| `summary_zh` | 字符串 | 可选。给专题卡用的一句话中文摘要，不是摘要原文 | `2026年12月4日，CDE药品审评受理公示显示，海思科医药集团股份有限公司的化药HSK57194片（受理号CXHL2601519）获受理。` |
| `topic_fields` | 对象 | 可选。专题卡的结构化固定字段。定义里只列了几个字段名作例子，没有写死结构，各字段的含义以上游说明为准 | `{"company": "海思科医药集团股份有限公司", "source_id": "cde_xxgk", "column_code": "regulatory", "published_at": "2026-12-04", "linked_objects": [...]}`（节选） |

---

## 四、B 部分：APP 前端和 APP 后端之间新增的

### B1 推文流 `GET /api/v1/mobile/feed`：加字段、加参数

**列表项加 6 个可选字段：**

| 字段 | 类型 | 可空 | 说明 | 示例 |
|---|---|---|---|---|
| `entity_tags` | 数组 | 否（可为空数组） | 同 A1 的结构 | 见下 |
| `column_code` | 字符串 | 是 | 栏目，取值同 A7 | `clinical` |
| `commentary_count` | 整数 | 否 | 评议条数 | `3` |
| `has_new_commentary` | 布尔 | 否 | 有新增评议 | `true` |
| `new_commentary_count` | 整数 | 是 | 用户上次看这张卡之后新增的评议条数，由 APP 后端自己算（上游只给评议列表和每条的 `posted_at`）。`has_new_commentary=false` 时为 0 或不出现 | `2` |
| `card_kind` | 字符串 | 否 | `fact`、`judgment`、`lead`，开放枚举 | `fact` |

**查询参数加 2 个可选的：**

| 参数 | 说明 | 示例 |
|---|---|---|
| `column` | 按栏目筛，取值同 `column_code`。不认识的值返回空列表，不报错 | `column=frontline` |
| `label` | 按文字标签筛（A3 说的那种）。值要 URL 编码 | `label=%E8%8D%AF%E5%AD%A6%E4%B8%8E%E8%B4%A8%E9%87%8F`（即“药学与质量”） |

原有参数（`kind`、`topic_id`、`since`、`page`、`page_size` 和公共 6 个）和返回的其他部分都不动。新参数可以和老参数叠加。

请求示例：

```
GET /api/v1/mobile/feed?column=frontline
GET /api/v1/mobile/feed?label=药学与质量&page_size=20
```

返回里的一个列表项（普通事实卡，节选自 Mock）：

```json
{
  "doc_id": "art_20261206_001",
  "doc_type": "article",
  "kind": "news",
  "title": "恒瑞 SHR-8068 联合阿得贝利单抗胆道癌三期已在药审中心登记",
  "lead": "苏州盛迪亚登记的 SHR-8068 联合阿得贝利单抗晚期胆道癌一线三期试验，登记状态为进行中。",
  "cover_media_sha256": null,
  "published_at": "2026-12-06 08:30",
  "revision": 1,
  "has_correction": false,
  "withdrawn": false,
  "nature_label": "mixed",
  "verify_status": "passed",
  "tags": [
    "ADC",
    "三期"
  ],
  "topic_ids": [
    "topic_frontier"
  ],
  "object_refs": [
    {
      "object_id": "drug:L1:adebrelimab",
      "name": "阿得贝利单抗",
      "object_layer": "L1"
    }
  ],
  "judgment_state": "corroborated",
  "entity_tags": [
    {
      "tag_id": "org:js:hengrui",
      "kind": "org",
      "label": "江苏恒瑞医药"
    },
    {
      "tag_id": "drug:L1:adebrelimab",
      "kind": "drug",
      "label": "阿得贝利单抗"
    },
    {
      "tag_id": "target:CD274",
      "kind": "target",
      "label": "PD-L1"
    },
    {
      "tag_id": "event:trial_registered",
      "kind": "event_type",
      "label": "试验登记"
    }
  ],
  "column_code": "clinical",
  "commentary_count": 3,
  "has_new_commentary": true,
  "new_commentary_count": 2,
  "card_kind": "fact"
}
```

一条线索卡的列表项：

```json
{
  "doc_id": "art_20261203_009",
  "doc_type": "article",
  "kind": "news",
  "title": "社媒线索：恒瑞联合方案胆道癌三期或已登记（12-06 官方登记已证实）",
  "lead": "12 月 3 日有社媒说这项三期已登记，当时没有官方来源；12 月 6 日药审中心登记出现，比官方早 3 天。",
  "cover_media_sha256": null,
  "published_at": "2026-12-03 18:20",
  "revision": 1,
  "has_correction": false,
  "withdrawn": false,
  "nature_label": "judgment_note",
  "verify_status": "pending",
  "tags": [
    "线索",
    "三期"
  ],
  "topic_ids": [
    "topic_frontier"
  ],
  "object_refs": [
    {
      "object_id": "drug:L1:adebrelimab",
      "name": "阿得贝利单抗",
      "object_layer": "L1"
    }
  ],
  "judgment_state": null,
  "entity_tags": [
    {
      "tag_id": "org:js:hengrui",
      "kind": "org",
      "label": "江苏恒瑞医药"
    },
    {
      "tag_id": "drug:L1:adebrelimab",
      "kind": "drug",
      "label": "阿得贝利单抗"
    },
    {
      "tag_id": "target:CD274",
      "kind": "target",
      "label": "PD-L1"
    },
    {
      "tag_id": "event:trial_registered",
      "kind": "event_type",
      "label": "试验登记"
    }
  ],
  "column_code": "frontline",
  "commentary_count": 1,
  "has_new_commentary": false,
  "new_commentary_count": 0,
  "card_kind": "lead"
}
```

### B2 文章详情 `GET /api/v1/mobile/articles/{doc_id}`：新块类型和新对象字段

**文章对象加 5 个可选字段：**

| 字段 | 类型 | 可空 | 说明 |
|---|---|---|---|
| `entity_tags` | 数组 | 否（可为空数组） | 同 A1 |
| `unlinked_mentions` | 字符串数组 | 否（可为空数组） | 同 A2，只展示，不可点 |
| `commentary_stats` | 对象 | 否 | 同 A5 |
| `column_code` | 字符串 | 是 | 同 A7（给详情页画栏目小标签用） |
| `card_kind` | 字符串 | 否 | 同 B1 |

**`blocks` 的块类型（开放枚举）新增两种。** 字段都**平铺在块上**，和 `block_id`、`type` 并列，不再套一层：

| `type` | 字段 | 怎么画 |
|---|---|---|
| `expert_commentary` | 同 A4 的 12 个字段 | 一条评议。琥珀色，带“观点摘录，未核实”。按 `stance` 分“支持、质疑、补充”三种小标签 |
| `lead_notice` | 同 A6 的 8 个字段（`claim_zh`、`claimed_by`、`unverified_note`、`alternatives`、`confirm_if`、`refute_if`、`promoted_to_card_id`、`lead_days`） | 线索卡的提示框。琥珀色，带“未经官方证实” |

注意一个同名的地方：**文章顶层的 `lead` 仍然是 v1.1 的导语字符串，没有变。** 线索卡的 `lead` 对象在 APP 接口里只出现在 `lead_notice` 块里，不会覆盖顶层的 `lead`。

线索卡文章没有官方来源时，`citations` 可以是空数组。已经被官方证实的线索卡，`citations` 里会有官方那一条，`promoted_to_card_id` 对得上其中一条的 `card_id`。

文章详情节选（只列新增和相关的部分，其余字段同 v1.1）：

```json
{
  "doc_id": "art_20261206_001",
  "doc_type": "article",
  "kind": "news",
  "title": "恒瑞 SHR-8068 联合阿得贝利单抗胆道癌三期已在药审中心登记",
  "lead": "苏州盛迪亚登记的 SHR-8068 联合阿得贝利单抗晚期胆道癌一线三期试验，登记状态为进行中。",
  "card_kind": "fact",
  "column_code": "clinical",
  "entity_tags": [
    {
      "tag_id": "org:js:hengrui",
      "kind": "org",
      "label": "江苏恒瑞医药"
    },
    {
      "tag_id": "drug:L1:adebrelimab",
      "kind": "drug",
      "label": "阿得贝利单抗"
    },
    {
      "tag_id": "target:CD274",
      "kind": "target",
      "label": "PD-L1"
    },
    {
      "tag_id": "event:trial_registered",
      "kind": "event_type",
      "label": "试验登记"
    }
  ],
  "unlinked_mentions": [
    "SHR-8068",
    "晚期胆道癌"
  ],
  "commentary_stats": {
    "primary_source_count": 1,
    "commentator_count": 3,
    "folded_mention_count": 0
  },
  "blocks": [
    {
      "block_id": "b1",
      "type": "paragraph",
      "text": "苏州盛迪亚生物医药有限公司（母集团：江苏恒瑞医药股份有限公司）在药审中心登记了 SHR-8068 注射液联合阿得贝利单抗用于晚期胆道癌一线治疗的 III 期试验，登记号 CTR20254313，状态为进行中。",
      "nature": "fact",
      "citation_ids": [
        "c1"
      ]
    },
    {
      "block_id": "b6",
      "type": "expert_commentary",
      "commentary_id": "cmt_001_1",
      "author_name": "示例专家甲",
      "author_handle": "@example_expert_a",
      "platform": "x",
      "account_tier": "expert",
      "posted_at": "2026-12-06 10:05",
      "source_url": "https://example.org/post/1",
      "quote_original": "（示例原文）登记信息和公司此前披露的方向是吻合的。",
      "points_zh": [
        "认为登记内容与此前披露的方向一致",
        "提醒这只是登记，不是结果"
      ],
      "stance": "support",
      "has_image_unread": false,
      "verify_status": "opinion_extracted_unverified"
    },
    {
      "block_id": "b7",
      "type": "expert_commentary",
      "commentary_id": "cmt_001_2",
      "author_name": "示例媒体乙",
      "author_handle": "@example_media_b",
      "platform": "bluesky",
      "account_tier": "media",
      "posted_at": "2026-12-06 11:20",
      "source_url": "https://example.org/post/2",
      "quote_original": "（示例原文）预计完成时间只是计划，后面可能改。",
      "points_zh": [
        "指出预计完成时间只是登记时的计划",
        "建议等登记更新后再判断进度"
      ],
      "stance": "question",
      "has_image_unread": false,
      "verify_status": "opinion_extracted_unverified"
    },
    {
      "block_id": "b8",
      "type": "expert_commentary",
      "commentary_id": "cmt_001_3",
      "author_name": "示例专家丙",
      "author_handle": "@example_expert_c",
      "platform": "x",
      "account_tier": "expert",
      "posted_at": "2026-12-06 13:40",
      "source_url": "https://example.org/post/3",
      "quote_original": "（示例原文）同类联合方案在别的瘤种里也有登记，可以对照。",
      "points_zh": [
        "补充说同类联合方案在其他瘤种也有登记",
        "可作对照，但不能直接外推"
      ],
      "stance": "supplement",
      "has_image_unread": false,
      "verify_status": "opinion_extracted_unverified"
    }
  ]
}
```

线索卡里的 `lead_notice` 块和它的评议块（节选，这条已被官方证实，`lead_days=3`）：

```json
[
  {
    "block_id": "b4",
    "type": "lead_notice",
    "claim_zh": "社媒称恒瑞 SHR-8068 联合阿得贝利单抗胆道癌三期已在药审中心登记",
    "claimed_by": "示例专家甲（@example_expert_a）",
    "unverified_note": "示例专家甲的说法，发出时未经官方证实",
    "alternatives": [
      "可能是把另一项登记记错了",
      "可能说的是计划，不是已经登记"
    ],
    "confirm_if": "药审中心登记平台出现对应登记号，状态为进行中",
    "refute_if": "复看日前登记平台查不到，且企业没有任何公告",
    "promoted_to_card_id": "b59bd8b453e0d3eac9bd3a9a354e77fbd5c98db4571351b483ae7ba7035f54b9",
    "lead_days": 3
  },
  {
    "block_id": "b5",
    "type": "expert_commentary",
    "commentary_id": "cmt_009_1",
    "author_name": "示例专家甲",
    "author_handle": "@example_expert_a",
    "platform": "x",
    "account_tier": "expert",
    "posted_at": "2026-12-03 18:10",
    "source_url": "https://example.org/post/7",
    "quote_original": "（示例原文）听说这个联合方案的三期已经在药审中心挂出来了。",
    "points_zh": [
      "称这个联合方案的三期已在药审中心挂出",
      "没有给出登记号"
    ],
    "stance": "support",
    "has_image_unread": false,
    "verify_status": "opinion_extracted_unverified"
  }
]
```

### B3 N10 标签同类流 `GET /api/v1/mobile/tags/{tag_id}/feed`

点开一个标签，看同类的推文。

- 参数：`page`、`page_size`、可选 `column`（取值同 `column_code`）。
- **`tag_id` 里有冒号，放进路径时要做 URL 编码。** 冒号编码成 `%3A`。例：
  - `target:ERBB2` 写成 `/api/v1/mobile/tags/target%3AERBB2/feed`
  - `org:hkex:01801` 写成 `/api/v1/mobile/tags/org%3Ahkex%3A01801/feed`
  - `indication:MONDO_0007254` 写成 `/api/v1/mobile/tags/indication%3AMONDO_0007254/feed`
  - JavaScript 里用 `encodeURIComponent(tagId)`，Dart 里用 `Uri.encodeComponent(tagId)`。
- `tag_id` 里可能有冒号和空格（如 `org:registry_name:karyopharm therapeutics`），前端统一用 `encodeURIComponent`（Dart 用 `Uri.encodeComponent`），空格会编成 `%20`。
- 后端也接受没编码的冒号，但前端请统一编码。
- 返回结构与 `feed` 相同（`data.items`、`data.unread_notices`、`data.next_page`，每项字段也一样），另加 `data.tag`（`{tag_id, kind, label}`）和 `data.total`。信封的 `total` 也等于这个数。
- 按发布时间倒序。包含线索卡和已撤回的推文（`withdrawn=true`），和 `feed` 一样不删。
- **未知的 `tag_id` 不报错**，返回空列表和 `total=0`，`data.tag` 里 `label` 为 `null`。

请求示例：

```
GET /api/v1/mobile/tags/target%3ACD274/feed?page=1&page_size=10
```

完整返回示例（Mock 实际返回）：

```json
{
  "code": 0,
  "status": "normal",
  "message": "ok",
  "contract_version": "v1.1",
  "coverage_statement": "按已核江苏省重点标杆企集团口径及官方结构化源统计；未核属地单列。",
  "coverage": {
    "numerator": 31,
    "denominator": 43,
    "unit": "家企业已认准属地",
    "as_of": "2026-12-06"
  },
  "sources_fresh_to": {
    "cde": "2026-12-05",
    "clinicaltrials": "2026-12-05",
    "fda_warning_letters": "2026-12-04",
    "fda_drug_safety": "2026-12-03",
    "hkex_reports": "2026-12-04",
    "company_news": "2026-12-05"
  },
  "mock": true,
  "total": 2,
  "data": {
    "tag": {
      "tag_id": "target:CD274",
      "kind": "target",
      "label": "PD-L1"
    },
    "items": [
      {
        "doc_id": "art_20261206_001",
        "doc_type": "article",
        "kind": "news",
        "title": "恒瑞 SHR-8068 联合阿得贝利单抗胆道癌三期已在药审中心登记",
        "lead": "苏州盛迪亚登记的 SHR-8068 联合阿得贝利单抗晚期胆道癌一线三期试验，登记状态为进行中。",
        "cover_media_sha256": null,
        "published_at": "2026-12-06 08:30",
        "revision": 1,
        "has_correction": false,
        "withdrawn": false,
        "nature_label": "mixed",
        "verify_status": "passed",
        "tags": [
          "ADC",
          "三期"
        ],
        "topic_ids": [
          "topic_frontier"
        ],
        "object_refs": [
          {
            "object_id": "drug:L1:adebrelimab",
            "name": "阿得贝利单抗",
            "object_layer": "L1"
          }
        ],
        "judgment_state": "corroborated",
        "entity_tags": [
          {
            "tag_id": "org:js:hengrui",
            "kind": "org",
            "label": "江苏恒瑞医药"
          },
          {
            "tag_id": "drug:L1:adebrelimab",
            "kind": "drug",
            "label": "阿得贝利单抗"
          },
          {
            "tag_id": "target:CD274",
            "kind": "target",
            "label": "PD-L1"
          },
          {
            "tag_id": "event:trial_registered",
            "kind": "event_type",
            "label": "试验登记"
          }
        ],
        "column_code": "clinical",
        "commentary_count": 3,
        "has_new_commentary": true,
        "new_commentary_count": 2,
        "card_kind": "fact"
      },
      {
        "doc_id": "art_20261203_009",
        "doc_type": "article",
        "kind": "news",
        "title": "社媒线索：恒瑞联合方案胆道癌三期或已登记（12-06 官方登记已证实）",
        "lead": "12 月 3 日有社媒说这项三期已登记，当时没有官方来源；12 月 6 日药审中心登记出现，比官方早 3 天。",
        "cover_media_sha256": null,
        "published_at": "2026-12-03 18:20",
        "revision": 1,
        "has_correction": false,
        "withdrawn": false,
        "nature_label": "judgment_note",
        "verify_status": "pending",
        "tags": [
          "线索",
          "三期"
        ],
        "topic_ids": [
          "topic_frontier"
        ],
        "object_refs": [
          {
            "object_id": "drug:L1:adebrelimab",
            "name": "阿得贝利单抗",
            "object_layer": "L1"
          }
        ],
        "judgment_state": null,
        "entity_tags": [
          {
            "tag_id": "org:js:hengrui",
            "kind": "org",
            "label": "江苏恒瑞医药"
          },
          {
            "tag_id": "drug:L1:adebrelimab",
            "kind": "drug",
            "label": "阿得贝利单抗"
          },
          {
            "tag_id": "target:CD274",
            "kind": "target",
            "label": "PD-L1"
          },
          {
            "tag_id": "event:trial_registered",
            "kind": "event_type",
            "label": "试验登记"
          }
        ],
        "column_code": "frontline",
        "commentary_count": 1,
        "has_new_commentary": false,
        "new_commentary_count": 0,
        "card_kind": "lead"
      }
    ],
    "total": 2,
    "unread_notices": 6,
    "next_page": null
  }
}
```

未知标签的返回（`data` 部分）：

```json
{
  "tag": {
    "tag_id": "target:NO_SUCH_GENE",
    "kind": "target",
    "label": null
  },
  "items": [],
  "total": 0,
  "unread_notices": 6,
  "next_page": null
}
```

### B4 N11 标签概况 `GET /api/v1/mobile/tags/{tag_id}/summary`

标签页顶上的概况卡。`tag_id` 的 URL 编码规矩同 N10。

| 字段（都在 `data` 里） | 类型 | 可空 | 说明 |
|---|---|---|---|
| `tag` | 对象 | 否 | `{tag_id, kind, label}` |
| `blocks` | 数组 | 否（可为空数组） | 复用文稿块：数字行（`stat_row`）、段落（`paragraph`）、列表（`bullet_list`）等，渲染器和文稿共用 |
| `counts_by_column` | 对象 | 否 | 各栏条数，键是 `column_code`，值是整数。Mock 里五个栏目的键都给 |
| `computed_at` | 字符串 | 否 | 这张概况是哪个时刻算好的 |
| `source` | 字符串 | 否 | 固定 `deterministic`，表示是程序算的，不是大模型写的 |

**两种状态：**

1. **有概况**（企业、药品、靶点）：信封 `status` 是 `normal`，`blocks` 有内容。
2. **没有概况**（适应症、技术路线、事件类型，初期）：信封 `status` 是 `summary_unavailable`，`blocks` 为空数组，信封里带一句 `coverage_statement`。前端按“暂无概况”显示，**不要显示 0、不要显示空白卡**；下面的同类流（N10）照常。`counts_by_column` 仍然给，因为它是本地计数。

请求示例：

```
GET /api/v1/mobile/tags/org%3Ahkex%3A01801/summary
GET /api/v1/mobile/tags/modality%3Aadc/summary
```

有概况的完整返回（Mock 实际返回）：

```json
{
  "code": 0,
  "status": "normal",
  "message": "ok",
  "contract_version": "v1.1",
  "coverage_statement": "概况每天早上预先算好一次，只统计本地已入库的卡。",
  "sources_fresh_to": {
    "cde": "2026-12-05",
    "clinicaltrials": "2026-12-05",
    "fda_warning_letters": "2026-12-04",
    "fda_drug_safety": "2026-12-03",
    "hkex_reports": "2026-12-04",
    "company_news": "2026-12-05"
  },
  "mock": true,
  "data": {
    "tag": {
      "tag_id": "org:hkex:01801",
      "kind": "org",
      "label": "信达生物"
    },
    "blocks": [
      {
        "block_id": "b1",
        "type": "stat_row",
        "items": [
          {
            "label": "相关内容",
            "value": "1",
            "unit": "条",
            "subtext": "本地同类卡",
            "citation_ids": []
          },
          {
            "label": "最近一条",
            "value": "2026-12-06",
            "unit": "",
            "subtext": "发布日期",
            "citation_ids": []
          },
          {
            "label": "涉及栏目",
            "value": "1",
            "unit": "个",
            "subtext": "分布见 counts_by_column",
            "citation_ids": []
          }
        ]
      },
      {
        "block_id": "b2",
        "type": "paragraph",
        "text": "信达生物：本地共有 1 条相关内容。概况取自上游 facts_fetch(mode=profile) 的企业档案（Mock 里用本地示例代替）。",
        "nature": "fact",
        "citation_ids": []
      },
      {
        "block_id": "b3",
        "type": "bullet_list",
        "items": [
          {
            "text": "信达生物 2026 中报更新后期管线，第 19 页有管线全景图",
            "nature": "fact",
            "citation_ids": []
          }
        ]
      },
      {
        "block_id": "b4",
        "type": "coverage_note",
        "text": "概况由程序按定时任务预先算好，不是大模型写的，也不是点开时现算的；数字原样显示。"
      }
    ],
    "counts_by_column": {
      "regulatory": 0,
      "industry": 1,
      "clinical": 0,
      "research": 0,
      "frontline": 0
    },
    "computed_at": "2026-12-07 06:00",
    "source": "deterministic"
  }
}
```

没有概况的完整返回（技术路线 `modality:adc`）：

```json
{
  "code": 0,
  "status": "summary_unavailable",
  "message": "ok",
  "contract_version": "v1.1",
  "coverage_statement": "这类标签暂时没有概况卡，按“暂无概况”显示；下面的同类流照常。",
  "sources_fresh_to": {
    "cde": "2026-12-05",
    "clinicaltrials": "2026-12-05",
    "fda_warning_letters": "2026-12-04",
    "fda_drug_safety": "2026-12-03",
    "hkex_reports": "2026-12-04",
    "company_news": "2026-12-05"
  },
  "mock": true,
  "data": {
    "tag": {
      "tag_id": "modality:adc",
      "kind": "modality",
      "label": "抗体偶联药物"
    },
    "blocks": [],
    "counts_by_column": {
      "regulatory": 0,
      "industry": 1,
      "clinical": 0,
      "research": 0,
      "frontline": 0
    },
    "computed_at": "2026-12-07 06:00",
    "source": "deterministic"
  }
}
```

---

## 五、前端注意

1. **点标签走 N10。** 它是本地索引查出来的，应当很快。不要给它加“正在向上游查询”这类长等待的界面。
2. **概况卡是定时预先算好的，不是点的时候现算的。** 用 `computed_at` 显示“概况更新于某时”，不要写成“实时”。
3. **线索卡和评议要用琥珀色标记。** 线索卡显示“未经官方证实”（用 `unverified_note` 的原文），评议显示“观点摘录，未核实”。这两句不许省，不许改成更肯定的说法。
4. **评议人数只显示数字，不显示成“可信度”。** 不要画星级、进度条、“热度”，也不要把它和 `confidence_parts` 合在一起。`folded_mention_count` 大于 0 时显示“另有 N 位提及”。
5. **新增评议只在列表项上提示，不把卡顶到最前。** `has_new_commentary=true` 时，列表项上显示“新增 N 条评议”，N 取 `new_commentary_count`。列表顺序不变，仍按发布时间。
6. **`unlinked_mentions` 只展示，不可点。** 样式和可点的标签要明显不同。
7. **`has_image_unread=true` 的评议** 要提示“帖子带图，要点未读图”。
8. **线索卡已被并入事实卡时**（`promoted_to_card_id` 非空），显示“后来被官方证实，比官方早 `lead_days` 天”，并给一个跳转到那张事实卡的入口。`promoted_to_card_id` 为空的，继续显示“未经官方证实”和 `confirm_if`、`refute_if`。
9. **`summary_unavailable` 按“暂无概况”显示**，下面的同类流照常。
10. **不认识的标签 `kind`、`column_code`、`card_kind`、块类型** 按 2.1 的兜底办，不报错。
11. **标签的 `tag_id` 只做相等比较和建索引。** 不要拆它、不要自己拼。

---

## 六、后端怎么做

给写 APP 后端的同学。

1. **入库时建索引。** 从上游拉卡入库时，按每张卡的 `entity_tags[].tag_id` 建索引（标签到卡的对应）。N10 直接查本地库，不调上游，也不经大模型。
2. **只搬运标签，不自己造。** `entity_tags`、`unlinked_mentions`、`commentary`、`commentary_stats` 从卡上原样带到推文里：评议变成推文 `blocks` 里的 `expert_commentary` 块，线索卡的 `lead` 对象变成 `lead_notice` 块。
3. **字段对照（建议）。** 上游 `card_type` 为 `lead_card` 的，推文的 `card_kind` 写 `lead`；研判卡写 `judgment`；其余写 `fact`。上游的 `column_code` 原样给推文的 `column_code`。
4. **N11 由后端对热门标签定时调上游工具并缓存，不经大模型。**
   - 企业、药品：`facts_fetch(mode="profile", subject_ids=[tag_id])`
   - 靶点：`scope_slice(entity_type="target", filters={"query": 基因符号})`，基因符号取 `tag_id` 里 `target:` 后面的部分
   - 其余类别（适应症、技术路线、事件类型）：先用本地同类卡计数拼出 `counts_by_column`，`blocks` 为空，信封 `status` 给 `summary_unavailable`
   - 把结果整理成 `blocks`（数字行、段落、列表）加 `counts_by_column`，记下 `computed_at`，`source` 写 `deterministic`
   - 多久刷新一次由后端定（建议热门标签每天一次）；没有预算过的冷门标签，先返回 `summary_unavailable`，不要在请求里现调上游
5. **用户在标签页里追问时才起大模型。** 去调上游工具查，结果按“问雷达”的方式处理。概况卡本身不用大模型。
6. **上游返回里 5 分钟内的相同调用可能来自缓存。** 做对账或排查数据新旧时，要把这点算进去。
7. **评议不进把握度。** 不要因为评议多就改 `confidence_parts` 或 `verify`。评议的 `verify_status` 原样带，不要改成“已核实”。
8. **线索卡被证实后：** 上游会在线索卡上填 `promoted_to_card_id` 和 `lead_days`，怎么送到以上游的增量流为准（见《01-上游对接说明》第六节）。后端据此更新那篇线索卡推文；要不要给读过的人发通知，按 v1.1 通知的规矩办。

---

## 七、v1.0、v1.1 没动的东西

- 全部已有接口的路径、字段名、结构、错误码。
- 信封结构和 `contract_version`（仍是 `v1.1`）。
- 文稿、块、引用、把握分段、研判、更正的结构。
- `feed` 的原有参数和原有字段；列表项里 v1.1 的字段一个不少。
- 原有 8 条 Mock 推文的 `doc_id` 和内容；只是多了新字段，另外新增了 2 条线索卡（所以 Mock 的 `feed` 总条数比以前多 2 条，翻到最后一页的页码相应变了。写前端时请用 `next_page` 判断有没有下一页，不要写死页数）。

---

## 八、先做什么

| 优先级 | 做什么 |
|---|---|
| 第一步 | **标签点击页**：列表项上的标签小标签、N10 同类流、N11 概况卡（含 `summary_unavailable` 的“暂无概况”）、`column` 和 `label` 筛选（首页“药学”页签） |
| 第二步 | **评议和线索卡的展示**：`expert_commentary` 块、`lead_notice` 块、“新增评议”提示、“另有 N 位提及”、线索卡并入后的“比官方早 N 天” |

标签点击页只依赖上游卡片上已有的标签，可以先做。评议和线索卡要等上游有真数据（见第十节），前端先用 Mock 做。

---

## 九、Mock 里有什么（给自测用）

- 8 条原有推文都带了 `entity_tags`，六类标签都出现；其中 3 条带 `unlinked_mentions`。
- 3 条原有推文带评议：`art_20261206_001` 有 3 条不同立场（支持、质疑、补充）；`art_20261204_005` 有一条 `has_image_unread=true`；`art_20261205_003` 的 `folded_mention_count` 是 4。
- 2 条线索卡：`art_20261203_009`（已并入事实卡，`lead_days=3`）和 `art_20261206_010`（未证实）。栏目都是 `frontline`。
- Mock 里的评议编号是占位编号（如 `cmt_001_1`），不是上游真实的 `x:<帖子编号>` 写法；Mock 里的事件类型码（如 `event:trial_registered`）也是演示用的。
- 社媒作者、账号、帖子链接都是明显虚构的占位（如“示例专家甲”、`@example_expert_a`、`https://example.org/post/1`），不是真实的人或帖子。企业、药品沿用 Mock 里已有的示例名字。
- N11：企业、药品、靶点返回概况；其他类别返回 `summary_unavailable`。未知 `tag_id` 的 N10 返回空列表，N11 返回 `summary_unavailable`，都不报错。
- 想看标签点击页的效果，可以试：`target:CD274`（有事实卡和线索卡）、`target:BTK`（两篇）、`org:hkex:01801`、`modality:adc`（没有概况）。

---

## 十、现在的实情

照实写，免得对着原型以为都有：

1. **适应症和技术路线标签初期很少。** 适应症标签只在上游对得上标准疾病编号时才有，覆盖不全；技术路线是受控短码，初期只有很少几个。所以这两类标签的点开页大多没有概况（`summary_unavailable`），同类流可能也很短。前端要把“很少”当常态来设计。
2. **社媒评议和线索卡，上游预计 12-09 到 12-12 陆续有真数据。** 在那之前，用 Mock 开发。
3. **事件类型的码表、技术路线的短码表，以上游落地时为准。** Mock 里的 `event:trial_registered`、`event:safety_communication`、`event:trial_terminated` 只是演示用的写法。
4. **字段名如果上游落地时有出入，会在这里更新。** 更新时仍然只加不改：出入通过后端转换，不会让前端改路径或字段名。
5. 企业、药品的 `tag_id` 在真数据里是上游规范编号；Mock 里是 Mock 自己对象的编号，不要用 Mock 的编号去查真服务。
6. **包里已附上游 12-07 晚交的 v1.2 字段定义和样本。** 文件是《上游-卡片字段定义-v1.2（含标签评议线索）.json》和《上游-真实卡片样本-v1.2（7张真卡加2张样例）.json》。样本里 7 张是真卡，带对象标签（六类标签都出现过）；评议卡和线索卡目前只有 2 张样例（`is_preview=true`，内容是虚构的示例），真数据预计 12-09 到 12-12 陆续有。
7. **线索卡靠 `card_kind=lead` 识别。** v1.0、v1.1 里表示“事实还是线索”的字段（`result_nature` 的 `fact`、`clue`，段落的 `nature`）用在卡和段落上；文稿的 `nature_label` 只有 `fact_report`、`judgment_note`、`mixed` 三个值，没有表示“线索”的。线索卡的 `nature_label` 暂用琥珀色的 `judgment_note`，前端不要靠它判断是不是线索卡，请看 `card_kind`。
