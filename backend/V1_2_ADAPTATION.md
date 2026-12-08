# v1.1(1) 更新包适配记录

2026-12-08，Android 1.2.0 / versionCode 9。依据更新包内的 v1.2 增补、OpenAPI、Mock 和 MCP v4.1 说明；接口信封仍保持 contract_version=v1.1，meta.addenda 增加 v1.2。

## 已实现

- 保存上游 entity_tags 原始身份，支持冒号、空格和其他符号；不根据名称拼造标签。未认准名称只显示文本。
- 生成稿件保存引用卡的栏目、文字标签、对象标签、评议和线索提示；PostgreSQL JSONB GIN 索引支持筛选，查询先做可见性限制再计数分页。
- 首页监管、产业、临床、科研、药学与质量及一线线索筛选。药学走 label=药学与质量；未知栏目返回空列表。
- N10 标签同类流，包含用户可访问的已发布及历史撤回快讯，按发布时间倒序。未知标签返回空列表；不会泄漏其他用户的私有稿件或未发布草稿。
- N11 标签概况：企业、药品、靶点展示程序计算的本地文章概况；其他类型或未知标签返回 summary_unavailable。明确限定可见缓存范围，不宣称企业全量管线或全行业数量。当前实时计数，未做每日预计算。
- expert_commentary 与 lead_notice 块，原帖链接、北京时间、观点/线索提示、图片未读取提醒、替代解释、证实/证伪条件及已证实状态。导语仍为字符串。
- 新增评议数按用户最后阅读时间与帖子时间计算；首次阅读之前不标“新增”。折叠评议统计不影响事实把握度。评议从写作材料中隔离，只在独立区块展示。
- 同步接受 lead_card。仅评议/标签等注释变化保留正文并创建新修订；原引用快照不变。事实、原件或线索证实材料改变仍撤回旧稿，等待重新整理，不自动篡改已有文章。
- 接受 retired_sources 独立退役来源信息；不把退役源计为仍在正常采集。
- 保持旧游标分页与新页码分页兼容；修复首屏与续页排序策略不一致造成的重复页。

## 升级

在 backend 目录执行：

```powershell
.\.venv\Scripts\python.exe -m radar_backend.cli migrate
.\.venv\Scripts\python.exe -X utf8 scripts/backfill-reader-metadata.py
.\scripts\stop-local.ps1
.\scripts\start-local.ps1 -SkipDocker
```

迁移 b12ac781ee20 增加 document_json 的 GIN 索引。补录脚本幂等地从保存的引用快照建立新字段，不调用上游、不重生成文章。本机已补录 15 个已有修订；缺少上游标签的旧稿不会被凭空补造标签。

新版 OpenAPI 中 Doc.column_code 未标 nullable，但增补正文写可空；无明确单一栏目时省略该可选字段，同时兼容二者。多栏目文章保存全部栏目用于检索，不随意选定一个主栏目。

## 验证

- 后端全量回归 90 项通过；最终新增游标回归及更新后的 OpenAPI 字段校验，相关 12 项通过（与全量测试重叠，不能相加）。
- 新 Mock 自测 2057 项通过；其 v1.0 原件比较因包内默认路径不存在而跳过。
- Playwright 验证 14 篇文稿、11 种块、标签点击、栏目筛选、未知标签、暂无概况、通知、反馈和 DOCX 导出，无 JavaScript 错误。
- Android Debug 构建成功；已安装模拟器。真实后端登录、快讯/专题、来源阅读、通知、原生 DOCX 下载、新标签路由和栏目筛选验收通过。
- 数据库迁移检查无遗漏；复审发现的同步误撤回与分页重复两项问题均有回归用例。

浏览器产物：artifacts/v11-browser.json、artifacts/v12-commentary.png；原生验收：artifacts/android-v11-acceptance.json、artifacts/android-v12-acceptance.json。APK：仓库 dist/BioRadar-Android-1.2.0.apk。

## 上游可用性与范围

更新包说明按栏目/文字标签取卡预计 12 月 11 日开放，当前使用本地缓存筛选，未向上游强塞未声明参数。frontline 在上游默认关闭；APP 有展示能力不等于现在已有真实线索供给。社媒评议与线索样例只用于 Mock 验收，不导入正式文章池。

04 文件中的 news_home / multi_target 与未来 ontology.topics 自动发现是上游取卡说明。本次没有把上游专题编号直接当作本地专题 UUID，也没有实现自动创建/运行全部上游专题；已有平台预置与自定义专题编排保留。

直接数据上游始终只有用户配置的 MCP，未调用 BioCheck 或 verify_run。本次验证接口与阅读展示，不将样稿表现当作自动写作质量已稳定的证据。
