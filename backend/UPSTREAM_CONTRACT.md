# 上游联调契约

2026-12-07 已通过真实服务实测：MCP Streamable HTTP、Bearer 鉴权、initialize、tools/list，以及本体、实体解析、事实查询、版本原件读取和增量预览卡拉取。服务 tool_schema_version 为 2026.12.06-v3，实时提供 12 个工具。口令通过管理员运行配置加密保存，不进入任务快照或本文档。

## 查询与证据

直接上游仅为 MCP；不调用 BioCheck 或其他外部核验服务。查询 Agent 使用 8 个允许的资料查询工具。参数每次按 tools/list 返回的 JSON Schema 校验；verify_run、action_execute、recipe_run、updates_pull 不开放给模型直接调用；传输层也明确拒绝 verify_run。增量消费由独立同步器负责，避免模型任意推进 ACK。

真实信封位于 ontology_envelope：status、as_of、coverage_ledger、source_three_parts、guardrail_notice 等随材料传递给写作、审核及最终覆盖说明。兼容旧的顶层信封。缺源、断采、历史不可回放不能解释成“没有事件”。原始工具回包在权限隔离缓存中保存。

材料分为两类：

| 材料 | 标识与来源 | 发布条件 |
| --- | --- | --- |
| 上游事件卡 | 真正的 card_id；schema_version=bioradar.upstream_card.v1 | 映射 revision、verify、citations[]、confidence_parts，保留原始字段。预览、dry_run、显式禁止发布、通知卡均不能进入已发布内容 |
| 原件摘录 | evidence_inspect 返回 found=true、parse_gate_blocked=false，并有 source_id/record_id/version_id/excerpt | 后端赋予 evidence: 开头的稳定内部引用 ID，record_kind=evidence_fragment、upstream_card_id=null。不是上游事件卡；读取成功也不等于已核验 |

MCP 是可信数据源。facts_fetch、facts_aggregate、scope_slice、graph_hop、evidence_search 的结构化回包可直接用于写作；后端为回包建立 snapshot: 内部引用，record_kind=mcp_result，保留工具名、查询参数、截止日期、原始回包和已有版本引用。这个标识不是上游事件卡号。evidence_inspect 仅用于按需补充原文，不是成稿前置条件。

上游返回的核验状态作为数据保留，本后端不会主动发起核验，也不会把“已读取原件”改成“已核验通过”。成稿仍执行本地引用校验、已配置的大模型写作复核及管理员审核。不因缺少核验标签或单一原件版本号阻断生成和管理员发布。旧 require_verified_platform 配置仅兼容读取，不再生效或导出。仅保留 MCP 已明确给出的预览、撤回或禁发标识；写作检查关注引用对应、性质保留及句子完整，不重新查证 MCP 事实。

## 增量消费

运行单次有界同步：

~~~powershell
.\.venv\Scripts\python.exe -m radar_backend.cli sync-upstream --consumer-id bioradar_app_backend --limit 20
~~~

该命令使用当前管理员配置，不在命令行传口令。一次处理一页，不自动无限抓取，不自动生成稿件。尚未开启定时增量消费。

新增 PostgreSQL 表：

- upstream_events：按上游连接权限、消费者、预览标识、seq 保存完整卡片快照；重复内容幂等，重复序号内容变化会停止。
- upstream_cursors：分别保存 committed_seq、acked_seq，保证成功落库后才确认；ACK 失败时下次先补确认。
- upstream_card_states：记录正式卡片最新版本及失效状态，阻止旧引用再次发布。

预览页保存到独立的预览记录，正式 committed/acked 不前进，也不发送 ACK。真实回包当前为 is_preview=true、schema_stage=v1-preview、dry_run_unverified、allow_auto_publish=false；不能把它当正式实时推送流。

正式页需符合已声明的 v1 卡片格式、序号递增、next_since_seq 与本页末序号一致。未知格式整页拒绝，不推进水位。事件与引用失效操作、committed 游标在同一事务提交；ACK 在提交后。正式 ACK 回执及更正通知细节尚需正式流实测，目前由本地契约测试验证预期行为。

收到 update_notice_card，必须有 original_card_id。所有通知先使相关旧稿失效、从 App 可见列表撤下，保留原稿与引用快照、管理员审计；不凭未知通知语义直接改写原文。新的卡片版本同样使引用旧版的稿件失效。发布与同步采用共享/独占事务锁，避免生成完成时覆盖已处理的撤回。

## 已知边界

1. 原件摘录没有上游事件卡号，不能仅凭 original_card_id 推断它是否受某次卡片通知影响。全量原件更正传播需要上游提供版本或记录关联事件，当前不宣称已覆盖。
2. 正式 ACK 与修订/撤回/结案各自的真实样例仍需取得；若回包与契约不同，同步会停止并保留已落库记录，不能盲目确认。
3. 预览流切换正式流时，正式游标从 0 开始，预览序号不会跳过正式事件。
4. 卡片同步入库、专题查询与写作是不同过程。目前按用户或平台任务主动查询生成；未启用“每收到一张卡自动成稿”。
