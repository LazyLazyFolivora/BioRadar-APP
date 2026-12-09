# Redis 缓存与公平调度接入

本轮提供代码与配置，不会自动改写服务器 `.env` 或启动服务器 Redis。现有配置未填写 Redis URL 时保持单消费者；配置协调 Redis 并初始化后，才启用并发消费者。模型默认 20 路、最高 32 路。

## 一次性配置

1. 准备两个独立 Redis 实例（无需 Docker，可由系统服务运行维护中的 Redis 版本）：
   - 缓存实例：绑定本机或受控内网，配置认证、`maxmemory` 和 `allkeys-lru` 等淘汰策略。
   - 协调实例：独立端口、数据目录，`maxmemory-policy noeviction`，启用 AOF 持久化。配置合适容量；额度不能按普通缓存淘汰。
   - 逻辑 DB 0/1 或不同 key 前缀不等于两个独立实例。地址可以使用 `rediss://`；口令写 URL 时需编码。不要公开 Redis 端口。
2. 用后端运行账号更新依赖和迁移：

   ```bash
   cd /home/ubuntu/zk_projects/BioRadar-APP/backend
   .venv/bin/python -m pip install -r requirements.runtime.lock
   .venv/bin/python -m radar_backend.cli migrate
   ```

3. 在 `deploy.toml` 中填写 `[redis]` 与 `[capacity]`，自行确定两实例地址和资源配置。新安装会自动生成对应 `.env` 字段；已有环境请用运行账号从仓库根目录执行（无需 sudo）：

   ```bash
   backend/.venv/bin/python backend/deploy/native/install.py --config "$PWD/deploy.toml" --update-capacity --check
   backend/.venv/bin/python backend/deploy/native/install.py --config "$PWD/deploy.toml" --update-capacity
   ```

   第一个命令仅检查格式，不联网；第二个命令私有备份原 `.env`，只替换 Redis/容量字段，保留数据库、MCP、模型和自定义字段，不重启服务。需显式提供两个分组，组内省略的字段使用模板默认值；留空 Redis 地址表示关闭对应功能。该更新选项也接受只包含这两个分组的 TOML，无需重新填写其他凭据。原有默认安装命令仍保留已有 `.env`，不会隐式覆盖它。也可以参考 `capacity.env.example` 手工修改。
4. 停止所有生成消费者，确认模型端没有遗留请求后初始化：

   ```bash
   .venv/bin/python -m radar_backend.capacity init --upstream-idle
   .venv/bin/python -m radar_backend.capacity check
   ```

5. 按现有启动方式重启 API 和 worker。配置生效范围为运行进程；所有 worker 使用一致的模型地址、并发参数和 Redis 命名空间。

初始化会检查缓存和协调实例没有使用同一个 Redis 进程，协调实例为 `noeviction`。运行时不会自动创建丢失的协调状态，避免 Redis 清空后重复发放仍被远端请求占用的额度。

## 运行诊断

### Redis 设置了密码时

建议在 TOML 分开填写地址和原始密码。两实例密码分别配置；Redis `requirepass` 模式不填用户名，ACL 模式再填写 `cache_username` / `coordination_username`。

```toml
[redis]
cache_url = "redis://127.0.0.1:6379/0"
cache_password = "填写缓存实例的实际密码"
coordination_url = "redis://127.0.0.1:6380/0"
coordination_password = "填写协调实例的实际密码"

[capacity]
model_concurrency_initial = 20
model_concurrency_max = 32
```

密码中的 `@`、`#`、`%` 等按原文填写，安装脚本自动编码到 `.env` 的连接 URL；不要在密码字段先手工编码。继续使用旧的带认证 URL 也可以，此时独立用户名/密码字段留空，避免混填。修改 TOML 后需执行上文的 `--update-capacity`，仅 `git pull` 不会替换服务器已有 `.env`。

如果直接改 `.env`，`requirepass` 的 URL 格式为 `redis://:URL编码后的密码@主机:端口/0`，注意密码前有冒号；`@` 编码为 `%40`。用户名不是密码的一部分。认证配置错误通常表示后端无法连接 Redis，不能据此判断 Redis 服务进程没有启动；Redis 服务本身启动失败还需查看其服务日志。

在 `backend` 目录使用项目虚拟环境执行：

```bash
.venv/bin/python -m radar_backend.capacity check
```

`status` 与 `check` 均为只读诊断，不会发起模型调用、创建协调状态或清空运行名额。读取后台生效的模型连接配置，输出运行模式、当前并发额度、使用中/等待数量和失联数量，不输出地址、口令、用户或任务标识。

| 结果 | 含义及处理 |
| --- | --- |
| `mode: single_consumer` | 没有配置协调 Redis，仍为单消费者模式 |
| `coordination.status: ok` | 当前检查未发现协调阻断；不代表真实模型吞吐验收通过 |
| `uninitialized` | 当前模型对应的协调状态缺失；确认上游空闲后再初始化 |
| `reserved_stale` | 失联调用继续占用名额，其余名额正常调度；确认上游调用结束后再回收，禁止直接清空状态 |
| `config_mismatch` | 最大并发或类别份额与现有协调状态不一致 |
| `shared_cache_instance` | 缓存与协调实际连到了同一个 Redis 进程，需要独立实例 |
| `unsafe_eviction_policy` | 协调 Redis 不是 `noeviction` |
| `persistence_unavailable` | 生产模式下 AOF 未开启或写入异常 |
| `authentication_failed` | 没有携带密码、密码不匹配或 ACL 用户名不正确；检查 TOML 是否已经更新到 `.env` |
| `permission_denied` | Redis 用户已被识别，但没有所需命令/键权限；检查 ACL 授权 |
| `unavailable` / `invalid_config_or_state` | 检查连接、认证、Redis ACL 权限或损坏的状态 |

`ready: false` 时命令返回退出码 1，便于部署脚本判断；缓存单独不可用只产生警告，保留受控回源。开发/测试模式的 AOF 问题为警告，生产模式视为未就绪。诊断 Redis 账号需要读取 `INFO`、`CONFIG GET`、`GET`、`TIME`；诊断不会修改 Redis 配置。

`start-linux.sh` 会在迁移后、启动进程前自动运行检查；原生完整部署也会检查，生成的 worker systemd 服务每次启动前会检查。失败会明确告警，但不会因缓存/协调器故障直接阻止阅读 API 启动。直接运行 `python -m radar_backend.cli worker` 不经过这些启动入口时，请自行运行检查。由 `auto-deploy.toml` 托管的更新沿用 `start-linux.sh`，无需把 Redis 凭据填入自动部署控制器配置。

安装脚本不安装或修改 Redis 服务本身；请先准备两实例。既有 systemd unit 需要重新生成/更新后才包含启动前检查；使用启动脚本托管的环境更新代码即可获得该检查。脚本从不自动初始化或重置名额。

## 本轮行为

- PostgreSQL 任务表继续保存正式任务；领取阶段有跨进程短事务锁、每用户轮次和运行数量控制。快讯与其他研究任务分别计算占用，空闲容量可借用。
- 模型调用也经过共享协调器，按类别占用及用户运行数、轮次选取，MCP 等待不占模型额度。初期公平性按调用机会计算，不是精确按 token 消耗计费。
- 初始 20、上限 32；健康且等待的调用达到扩容条件时每次增加 2。错误比例或平均调用延迟明显恶化时减少 2，最低 1。观察窗口默认 30 秒；这些参数需要结合真实模型吞吐校准。
- 每进程最多 40 个研究协程；跨进程默认最多 64 个运行任务，每用户最多 32 个，给后来用户保留进入研究的空间。这是驻留任务保护，与模型请求并发不同。
- 每用户待处理数量仍由原管理员 `max_pending_per_user` 决定；若要允许提交 100 个任务，需先将该值设为 100。调度不会绕过提交端配额。
- 定时调度与通知分发从串行消费循环中分离为后台协程，长研究不再拖住调度。现有 systemd 启动方式保持兼容，尚未拆成三个独立系统服务。
- 内容列表、文章详情采用 Redis 旁路缓存。详情每次仍以数据库检查权限、发布状态和当前版本；列表只取摘要列。公共列表不包含已读、收藏等用户状态，API 返回前再按用户补齐。
- 数据库内容/版本/引用/管理配置变更触发缓存版本增加，旧键不会用于新版本读取；版本变更与业务写入在同一事务内。初期为全局内容版本，发布频繁时命中率可能下降，后续再按范围细分。
- 进度写 Redis，数据库进度落盘最多约每 5 秒一次。新增 `GET /api/v1/mobile/jobs/{id}/status` 轻量接口；安卓等待界面使用该接口，完成后再取完整结果。终态仍以 PostgreSQL 为准。
- 通知发布改为事务内写 outbox，后台每批最多 100 个订阅者，保留幂等键和事务重试。
- 完整研究材料保存到受保护的任务目录，内存索引只保留编号、标签和长度。完成检索后的证据与最终生成结果有持久检查点；同一任务重试可复用，改变任务输入则不会误用旧检查点。发布前仍执行现有上游材料有效性检查。

## 故障与边界

- 缓存失败可以受控回源，单进程回源并发默认 8；部署多个 API 进程时需合计该额度。热门键有重建锁，等待重建超时返回可重试 503。
- Redis 不可用或协调状态丢失会阻止新增模型调用，不会自动切到无限并发。模型超时、连接中断或取消时，不能认定远端推理已经结束，因此保留该请求占用的额度；心跳失联超过 120 秒会告警，其余空闲名额继续调度。所有名额被占用时新请求等待，不会绕过上限。
- 处理不确定额度：停止消费者，核对并等待上游请求结束，再执行 `python -m radar_backend.capacity reset --upstream-idle`，然后恢复消费者。不能在仍有远端请求时为了清空队列执行 reset。
- 修改最大并发或类别份额需在停止消费者后重新初始化协调器；同一服务各 worker 参数必须一致。状态命令不输出口令和研究正文。
- 材料与检查点属于敏感持久数据，应与数据库一起考虑访问权限和备份。跨主机必须共享研究目录；不共享时不能保证迁移到另一主机后恢复。
- 本轮不是任意工具调用位置的断点续跑：检索中途失败可能重查；写作中断可能重写。已经完成的检索和最终输出可复用。材料集合和单条原文加载仍占内存，并未实现全文流式处理。
- MCP 查询仍采用原有按权限隔离的 PostgreSQL 缓存，已将同步缓存数据库访问移到线程；暂不跨用户复用 MCP 私有结果，也未增加 MCP 并发限制。
- 临时研究文件与历史 outbox 暂不自动删除，避免误删恢复依据。保留周期、归档与完整压力测试仍需在测试阶段确定。

## 验证

`tests/test_capacity.py` 包含真实 Redis/PostgreSQL 集成测试，使用测试专属命名空间和随机 schema，不使用业务数据：

```bash
export RADAR_TEST_REDIS_URL=redis://127.0.0.1:16379/0
export RADAR_TEST_DATABASE_URL=postgresql+psycopg://test_user:password@127.0.0.1:5432/test_database
.venv/bin/python -m unittest discover -s tests -p 'test_capacity.py' -v
```

覆盖：A 先提交 100 项后 B 得到下一次机会、并发消费者不重复领取、共享模型上限、协调状态丢失不自动放行、获取额度时取消的竞态、动态并发回退、缓存版本失效、热点并发只重建一次、私有内容隔离、撤回检查、通知分批与幂等、材料与阶段结果恢复。2026-12-09 本地全套后端回归 102 项通过（包含隔离 Redis/PostgreSQL 集成测试）；测试通过不等于真实 32 路长研报吞吐已验收。

后续补充了 64 个独立客户端请求同时争用 32 个模型名额的 Redis 集成测试，以及持续积压时 20→32 扩容、诊断故障分支的回归。测试曾复现无退避重试导致的乐观锁冲突耗尽，现已在冲突时加入随机退避。并发测试使用模拟推理等待，不调用真实模型或 MCP。

CI 的隔离 Redis 开启了测试密码；认证测试覆盖 TOML 原始密码 → 编码 URL → `.env` → 缓存/协调器读写，验证错误密码和无认证连接被拒绝。真实部署密码不保存在仓库。
