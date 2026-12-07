# 代码审查记录：App 后端与管理员工作台

审查日期：2026-12-07。使用 code-reviewer 独立审查代理，并由主代理进行针对性复现。审查范围为 BioRadar-APP/backend 的当前实现，重点覆盖管理员接口、配置热更新、任务调度/执行、MCP 缓存和专题运行。

首次审查仅验证问题，复现使用测试夹具自动创建的随机 PostgreSQL schema，完成后删除，不调用真实模型。下文问题描述保留首次发现时的行为；四项现已修复，状态见下表。

## 修复完成情况

| 问题 | 修复 | 验证 |
|---|---|---|
| worker 因数据库短暂异常停止 | 主循环按 1–30 秒退避恢复；执行/提交时数据库故障保留租约；本机启动脚本使用监督父进程；增加 worker 心跳 | 调度、领取、空闲配置读取故障后继续生成；提交失败后重领仅生成一份；监督进程异常退出重启 |
| TTL 修改不影响旧缓存 | TTL=0 跳过读写；读取时同时检查旧 expires_at 和 fetched_at + 当前 TTL | 禁用、缩短和正常缓存命中均通过 |
| App 忽略显式 Skill | 提交任务时传入专题指定的方法；已移除的方法返回 409 | 自定义方法保留，移除后不静默替换 |
| 新旧配置混用 | 配置、Topic 与任务提交共用事务及共享配置锁；配置保存与导入使用对应独占锁 | scheduler、管理员生成、App 运行三个入口的真实 PostgreSQL 并发锁竞争测试通过 |

新增迁移 0003 保存 worker 心跳。每 10 秒刷新，45 秒内无有效心跳时 /health/ready 返回 503，后台概览显示进程不可用；这表示进程存活状态，不表示单个任务持续取得研究进展。

验证结果：43 项后端测试通过，其中修复专项 14 项；Edge 完整流程通过且无 JavaScript 错误；Ruff、格式检查和 Alembic 模型差异检查通过。code-reviewer 复审结论为 APPROVE，未发现新增高置信阻断问题。运行服务已重启，API、数据库与 worker 心跳正常。

## 已确认问题

### 1. P1：数据库短暂故障可能让生成任务进程停止，API 仍显示正常

定位：radar_backend/cli.py:40；radar_backend/jobs.py 的 run_one 在异常保护之前领取任务；scripts/start-local.ps1:26；radar_backend/api.py:128。

触发：调度读取配置、领取任务或循环读取配置时出现数据库断连。

原因：worker 主循环没有包住调度和领取任务的恢复边界。异常会逃逸至 CLI 并结束进程；默认启动方式只有 Start-Process，没有自动重启监督。数据库恢复后，API 的 ready 检查可以返回正常，但它没有检查 worker 存活。

影响：请求仍能入队，所有需要该 worker 处理的生成任务持续等待，直到人工重启；管理员从 API 健康状态看不到这一故障。

验证：向调度器注入一次 OperationalError，worker 协程立即异常结束；恢复依赖后的 API ready 返回 200。没有停止实际业务 worker。

建议：在 worker 循环增加针对临时基础设施错误的退避恢复；增加进程监督及 worker 心跳/队列停滞监测。不可把所有业务异常无限重试，仍需保留任务重试上限与租约。

### 2. P2：缓存 TTL 改为 0 或缩短后，旧缓存仍然生效

定位：radar_backend/upstream.py:267–272。

触发：工具此前以较长 TTL 缓存结果，管理员随后把该工具 TTL 改为 0 或缩短。

原因：读取时只检查旧记录 expires_at，在返回缓存之后才读取本次配置的 TTL。当前配置不能阻止旧缓存命中。

影响：操作者以为已经禁用缓存或提高数据新鲜度，查询仍可能读取旧资料，直到旧有效期结束。

验证：先用 TTL=3600 查询并缓存，再用 TTL=0 的新客户端进行相同查询，cache_hit=true，上游总调用次数仍为 1；把缓存年龄设为 60 秒，新 TTL=1 秒仍命中。

建议：读缓存前获取当前 TTL；TTL=0 时跳过读取和写入；其他情况同时检查原 expires_at 和 fetched_at + 当前 TTL。

### 3. P2：App 手动运行公共专题时，忽略管理员指定的 Skill

定位：radar_backend/services.py:355–363。

触发：管理员为某个公共专题显式指定一个 Skill，用户通过 App 运行该专题。

原因：TopicService.run 传递了 recipe，但没有把 recipe 中的 skill_id 作为 Jobs.submit 的 skill_id 参数。任务会重新按 prompt 关键词选择方法；实际生成使用配置快照中的方法。

影响：平台定时生成与用户手动运行同一专题时，可能采用不同的研究问题、证据要求和正文结构。

验证：将 clinical-weekly 的 Skill 配为 special_method，用户运行后任务 recipe 保留 special_method，但实际 config.skill.id 为 clinical。

建议：明确专题的 Skill 选择策略，把显式指定的 Skill 传入任务快照；历史专题引用的方法已删除时给出可理解的错误，而非静默换方法。

### 4. P2：配置更新与调度并发时，任务会混用新旧专题配置

定位：radar_backend/services.py:378、390–407。

触发：调度先读取配置快照，管理员随后更新专题规则，调度再读取 Topic 行。

原因：配置与 Topic 在不同会话/时点读取，没有一致的事务快照。任务 prompt、scope、Skill 来自旧 preset，而 recipe 和 config_revision 可以来自新 Topic。

影响：同一个任务的研究问题和配方目标不一致；混合配置还会生成一个独立幂等键，下一轮读取完整新配置时，同一周期可能再次生成。

验证：模拟调度暂停于两次读取之间，再保存新 prompt/Skill。任务 config.skill 为 special_method，recipe.skill_id 为 disclosure，prompt 与 recipe.objective 不同；同一窗口再调度得到新的任务。

建议：以一个不可变的规则版本构造全部任务字段，或在同一个一致性事务中读取配置与 Topic；对配置版本变化明确选择重读/重试，并让幂等键绑定完整、一致的版本。

## 验证材料与限制

- 历史复现脚本：artifacts/review_probes.py，断言的是修复前错误行为，不作为修复后的通过标准。
- 历史机器可读结果：artifacts/review-probes.json。五条记录对应上述四类问题，其中缓存有“禁用”和“缩短”两个场景。
- 修复后回归：tests/test_review_fixes.py。完整运行结果位于 artifacts/tests.xml。
- 这些是常规成功流程测试之外的边界场景。已有测试通过，不能证明配置切换、故障恢复和并发场景没有缺陷。
- 本轮不是上游 Fabric、Atlas、BioRadar 全项目审计，也未对真实 MCP 数据执行端到端审查。

上述问题均已转为断言正确行为的回归测试。保留原审查记录便于追溯。
