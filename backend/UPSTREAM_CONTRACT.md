# 上游联调契约

增量消费按生产联调包 v1.3.4 的 Schema 校验 `bioradar.upstream_card.v1.3` 卡，兼容旧 v1 卡。上游口令不进入任务快照或日志。

## v1.3.4 生产联调

- 在 APP 后端配置专用 `BIORADAR_APP_SERVICE_TOKEN`，`RADAR_HOSTED_UPSTREAM_URL` 默认指向 9996。问雷达和托管定制专题按已验权的账号 ID 调用。旧本地专题保留。已有专题的异步结果、触发策略及下次更新时间以托管端为准。
- 拉卡和取图继续使用已有学生口连接与凭据。设置 `RADAR_UPSTREAM_UPDATES_HTTP=true` 可启用 HTTP 拉取与确认，原消费方编号、连接命名空间和水位继续沿用。同步按全流入库，首页栏目、标签和官方专题筛选在 APP 后端已发布内容上执行。
- 媒资兼容 `m-*` 登记路径和历史哈希路径。新稿件在成稿时用现有模型检查原图与引用段落的相关性；模型不支持视觉、拒图、下载失败或超时时只保留正文。可部署后使用联调包的三组图片样本验收。

## 查询与证据

APP 后端的本地写作链路通过 MCP 查询；不调用 BioCheck 或其他外部核验服务。查询 Agent 使用 8 个允许的资料查询工具。参数每次按 tools/list 返回的 JSON Schema 校验；verify_run、action_execute、recipe_run、updates_pull 不开放给模型直接调用；传输层也明确拒绝 verify_run。增量消费由独立同步器负责，避免模型任意推进 ACK。

真实信封位于 ontology_envelope：status、as_of、coverage_ledger、source_three_parts、guardrail_notice 等随材料传递给写作、审核及最终覆盖说明。兼容旧的顶层信封。缺源、断采、历史不可回放不能解释成“没有事件”。原始工具回包在权限隔离缓存中保存。

材料分为两类：

| 材料 | 标识与来源 | 发布条件 |
| --- | --- | --- |
| 上游事件卡 | 真正的 card_id；现行版本 bioradar.upstream_card.v1.3 | 映射 revision、verify、citations[]、confidence_parts，保留原始字段。预览、dry_run、显式禁止发布、通知卡均不能进入已发布内容 |
| 原件摘录 | evidence_inspect 返回 found=true、parse_gate_blocked=false，并有 source_id/record_id/version_id/excerpt | 后端赋予 evidence: 开头的稳定内部引用 ID，record_kind=evidence_fragment、upstream_card_id=null。不是上游事件卡；读取成功也不等于已核验 |

MCP 是可信数据源。facts_fetch、facts_aggregate、scope_slice、graph_hop、evidence_search 的结构化回包可直接用于写作；后端为回包建立 snapshot: 内部引用，record_kind=mcp_result，保留工具名、查询参数、截止日期、原始回包和已有版本引用。这个标识不是上游事件卡号。evidence_inspect 仅用于按需补充原文，不是成稿前置条件。

上游返回的核验状态作为数据保留，本后端不会主动发起核验，也不会把“已读取原件”改成“已核验通过”。成稿仍执行本地引用校验、已配置的大模型写作复核及管理员审核。不因缺少核验标签或单一原件版本号阻断生成和管理员发布。旧 require_verified_platform 配置仅兼容读取，不再生效或导出。仅保留 MCP 已明确给出的预览、撤回或禁发标识；写作检查关注引用对应、性质保留及句子完整，不重新查证 MCP 事实。

## 增量消费

运行单次有界同步：

~~~powershell
.\.venv\Scripts\python.exe -m radar_backend.cli sync-upstream --consumer-id bioradar_app_backend --limit 20
~~~

该命令使用当前管理员配置，一次处理一页。设置 `RADAR_UPSTREAM_CONSUMER_ID` 为上游已登记的消费方编号并重启 worker，可以启用定时同步。默认每 60 秒同步，有续页时继续拉取；可用 `RADAR_UPSTREAM_SYNC_INTERVAL_SECONDS` 调整。首次联调应先确认 v1.3 卡已经入库，再提交快讯。

新增 PostgreSQL 表：

- upstream_events：按上游连接权限、消费者、预览标识、seq 保存完整卡片快照；重复内容幂等，重复序号内容变化会停止。
- upstream_cursors：分别保存 committed_seq、acked_seq，保证成功落库后才确认；ACK 失败时下次先补确认。
- upstream_card_states：记录正式卡片最新版本及失效状态，按栏目和事件时间查询，阻止旧引用再次发布。

预览页保存到独立的预览记录，正式 committed/acked 不前进，也不发送 ACK。

正式主列表需序号递增，next_since_seq 与本页末序号一致。独立 update_notices 与主列表同批落库，按序号幂等处理。主列表负责推进水位，独立通知不推进水位。未知格式整页拒绝。事件、引用失效和 committed 游标在同一事务提交，随后 ACK。

更正、撤回和线索证伪以 original_card_id 关联旧稿，保留原稿、快照和审计，停止继续发布旧结论。结案通知保留正文并提醒已收到稿件的用户。非实质更新和未知类型保存在增量记录中。发布与同步采用共享和独占事务锁，生成完成时会检查引用版本。

## 日常监管快讯

无自定义范围的平台 `regulatory-daily` 在 HTTP 模式下使用已同步的 v1.3 监管事实卡。手动运行使用提交日的北京时间自然日，定时运行使用任务快照内的时间窗口。只有事件时间落在窗口内且满足发布条件的卡片可用于成稿。缺少合格材料时，任务返回 `evidence_insufficient`。

写稿优先读取卡片的 `entities`、`key_facts` 和关键出处，官方摘录按来源白名单限制。读者可在原件抽屉查看对应版本的事实与摘录。标签索引和上游反馈仍使用现有实现。

## 已知边界

1. 原件摘录没有上游事件卡号，不能仅凭 original_card_id 推断它是否受某次卡片通知影响。全量原件更正传播需要上游提供版本或记录关联事件，当前不宣称已覆盖。
2. 正式 ACK 与修订/撤回/结案各自的真实样例仍需取得；若回包与契约不同，同步会停止并保留已落库记录，不能盲目确认。
3. 预览流切换正式流时，正式游标从 0 开始，预览序号不会跳过正式事件。
4. 同步和写稿独立运行，卡片到达不会自动提交一篇文章。平台仍按预置调度或管理员操作生成。

## 问雷达和官方精选

- Android 提交单次问题到 `POST /api/v1/mobile/ask`。后端从登录态取用户编号，消费托管 SSE，收到完整结果后返回回答、出处和覆盖说明。中断时按相同账号和会话停止生成。后台「系统配置」显示专用服务凭据是否已设置，不验证上游授权。服务器修改 `BIORADAR_APP_SERVICE_TOKEN` 后重启 API。普通 MCP 凭据不能用于托管问答。
- 「官方精选」通过 `GET/PUT /api/v1/admin/featured` 读写。随启动导入预设时，首次在 `admin_configuration` 的第 2 行初始化五个入口。之后重启、修改研究规则均不会覆盖精选。提交时附带上次读取的 revision，冲突时刷新重试。
- 可选择已启用的平台专题，或填写上游专题编号。上游入口按已入库文稿及引用的专题、观察列表归属匹配，不触发新报告生成。封面可选 App 内置的五种插图。置顶组在前，组内按列表排序。下架保留关联，删除只移除入口。开启自动推荐时，未配置为入口且有已发布报告的平台专题也可展示。
