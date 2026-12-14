# BioRadar App 独立后端

定制快讯与主题推荐：见 [数据库和接口设计](docs/定制快讯与主题复用设计.md)。本次迁移为 `f41d56a81370`；`start-linux.sh` 自动执行迁移和 `import-presets`，将已有平台快讯规则同步为推荐主题。直接使用 Alembic 升级后也需运行 `python -m radar_backend.cli import-presets`。管理员通过“推荐主题库”预览用户稿件、收录公共副本，再到内容审核发布；不会自动公开用户内容。新版客户端为 1.4.0。

一期实现快讯和专题。业务事实来自 MCP，PostgreSQL 同时保存读缓存、任务、研究配置、生成稿件和引用快照。数据库初始为空，导入平台配置不会插入业务事实。

默认配置文件仍保留 fixture 以支持离线测试。上游增量接口目前返回预览卡，禁止用于正式发布；历史本地演示数据仍保留标识。真实协议及边界见 UPSTREAM_CONTRACT.md。

## 启动

快讯日期范围：后台“快讯与专题 → 生成一篇”和 App“生成快讯”支持今天、近 7 天、近 30 天、自定义日期。选择的是北京时间的事件日期，首尾日期均包含；后台默认今天，App 默认近 7 天。接口可传 `date_range: {"start":"2026-12-01","end":"2026-12-09"}`，后端转换为半开 `window` 存入任务，重试保留原范围。旧客户端不传日期仍沿用旧行为。监管每日快讯先筛选范围内已同步的合格事实卡，本地为空或不足时按原范围实时查询 MCP，不依赖增量同步已启用。补查绕过旧的工具响应缓存，但新结果仍按配置的 TTL 写入缓存；已有部分材料与新材料按卡号合并，新版本优先。实时查询仍不足时才提示材料不足，连接失败另报连接错误。修改范围需新建任务，自动调度规则不随单次选择改变。

并发研究与缓存已提供可选接入：按用户公平领取任务、快讯/专题分别调度、模型初始 20 路最高 32 路、Redis 热点缓存与轻量进度。启用步骤见 [容量配置说明](deploy/native/CAPACITY.md)，独立参数见 [capacity.env.example](deploy/native/capacity.env.example)。未配置协调 Redis 时保持单消费者；实际容量仍需模型压力测试确认。

服务器使用已有的 PostgreSQL。复制并填写 [deploy.toml.example](deploy/native/deploy.toml.example)，在仓库根目录执行 `bash backend/deploy/native/install.sh --config "$PWD/deploy.toml"`，生成 `backend/.env` 并准备 Python 运行环境。启动步骤见 [原生部署](deploy/native/README.md)。下列 Docker 启动方式仅为现有本机开发环境保留。

从仓库根目录执行 `bash backend/scripts/start-linux.sh`。脚本使用 `.env` 连接已有 PostgreSQL，按需创建目标业务库并执行迁移，然后在同一个终端启动 API 和 worker。

Python 3.12+，PostgreSQL 17。项目有独立 Python 环境，不修改 Anaconda base 环境。以下命令在 backend 目录执行。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m radar_backend.cli init-local
.\scripts\start-local.ps1
~~~

init-local 生成随机会话密钥和本地测试账号。账号密码在 .local-access.txt，仅保存在本机，不加入版本管理。已有 .env 不会被覆盖。

start-local.ps1 启动专属 PostgreSQL 容器、执行 Alembic 迁移、导入专题定义，并分别启动 API 和 worker 监督进程。监督进程会在 worker 异常退出后重启子进程；stop-local.ps1 会终止整个本项目进程树。数据库绑定 127.0.0.1:55438，与其他项目数据库隔离。API 默认绑定 127.0.0.1:18765。

- API 文档 http://127.0.0.1:18765/docs
- 管理员工作台 http://127.0.0.1:18765/admin/
- Android 页面预览 http://127.0.0.1:18765/app/
- 就绪检查 http://127.0.0.1:18765/health/ready
- 日志与 PID 文件在 artifacts/
- 停止 API/worker 执行 scripts/stop-local.ps1，保留数据库与数据卷

也可分别运行，适合 Linux、容器或进程管理器。

~~~sh
python -m radar_backend.cli migrate
python -m radar_backend.cli import-presets
python -m radar_backend.cli serve --host 127.0.0.1 --port 18765
# 另一个进程
python -m radar_backend.cli supervise-worker --schedule
~~~

管理员工作台保存的业务配置无需重启，对后续任务生效。数据库连接、签名密钥、运行环境等部署配置仍通过 .env 管理，修改后重启 API/worker。已经提交的任务使用提交时的 Skill、预算和模型配置快照。

worker 遇到临时数据库错误会按 1–30 秒退避重试，生成过程中的数据库故障保留租约以便安全重领。每 10 秒写入一次存活心跳；45 秒内没有有效心跳时 /health/ready 返回 503，/health/live 仅表示 API 进程存活。管理员概览显示 worker 状态。心跳不能替代单个任务的进展或 SLA 监测。

## 管理员工作台

首次创建管理员（迁移完成后执行）：

~~~powershell
.\.venv\Scripts\python.exe -m radar_backend.cli create-admin --username admin
~~~

随机密码保存到 .local-admin-access.txt，已有同名账号不会被覆盖。管理员与 App 用户使用独立账号和会话，支持在工作台修改密码、退出全部会话。

后台包含工作概览、内容审核、快讯与专题规则、生成任务、编排 Skills、系统配置、操作记录。使用步骤、接口和数据结构见 [ADMIN_CONSOLE.md](ADMIN_CONSOLE.md)。

## 准备平台内容

config/presets.json 的两个样例默认停用，防止未接真实数据时持续调用模型。用户提交的任务正常执行。显式做一轮平台验收可运行以下命令。相同预置、配置版本和时间窗口只提交一次。

~~~sh
python -m radar_backend.cli enqueue-presets --include-disabled
~~~

长期运行时在后台启用规则的自动更新，无需重启。平台快讯和专题默认生成待审核草稿，管理员发布后才对 App 可见；可按规则显式启用自动发布。首页只查已有稿件，不触发模型调用。

## Android 使用

使用 1.0.5 或之后版本。在连接设置里填 http://10.0.2.2:18765，或执行 adb -s emulator-5556 reverse tcp:18765 tcp:18765 后填 http://127.0.0.1:18765。账号取自 .local-access.txt。

新客户端按登录返回的 capabilities 识别内容后端。首页有平台快讯、我的快讯、定制快讯、任务记录。专题支持编译预览、保存和手动生成，文章可阅读正文与展开生成时的引用快照。关闭等待页不会取消后台任务，可从任务记录找回结果或继续保存配方。

旧 Mock 和离线演示仍可使用。旧 APK 的专题编译期望同步结果，接此后端须升级到 1.0.5。一期未实现问雷达、态势、日历等业务接口，这些功能仍只在原离线演示中可用。

## 配置

| 文件 | 内容 |
|---|---|
| .env | PostgreSQL、MCP、模型连接、会话密钥、开发账号 |
| config/policy.toml | 查询次数/时间、卡片数、工具回包长度、重试、租约、缓存时效、推荐权重 |
| config/skills.json | 基础、监管、临床、企业披露四种规则及版本 |
| config/presets.json | 平台研究范围、频率、Skill、启停 |

上述文件提供初始配置。后台首次保存配置后，PostgreSQL 中的 admin_configuration 为业务配置的生效来源，启动时导入预置不会覆盖后台修改。连接凭据加密保存，任务快照和操作记录不含凭据明文。数据库地址、运行环境和签名密钥仍由部署环境提供。

复杂研报默认不限制查询次数、材料数、检索及总任务时长。work_tokens=0 使用完整上下文（默认 131072），output_tokens=16384 是初始输出额度，遇到长度限制会自动扩容。长材料完整存档并分页回读，历史接近容量时整理为可回查的笔记。分词接口不可用时使用 token 估算，服务端报告容量不足时整理上下文后继续。JSON Schema 约束默认启用，可用 RADAR_LLM_JSON_MODE=json_object 切换为仅 JSON 格式模式。参数含义与旧配置升级详见 [研究预算说明](deploy/native/RESEARCH_BUDGETS.md)。

RADAR_LLM_MODE=fixture 可做不调用模型的测试。RADAR_MCP_MODE=fixture 的全部业务数据为虚构样例。生产环境禁止 fixture 模式和 App 开发账号登录；独立管理员账号仍可使用。

## 接入 DeepSeek 官方服务

进入后台「系统配置」的「大模型与上下文预算」，将模型模式选为 DeepSeek，选择 Flash 或 V4 Pro，填写专用密钥后保存。新任务会把提示词和引用材料发往官方接口。密钥与 OpenAI 兼容服务分开加密保存，页面只显示是否已配置。切换前请等待进行中的任务完成，连接变更会使旧排队任务需要重新提交。

默认启用非思考模式，使用 JSON Object 和本地 Schema 校验，工具调用继续走现有流程。应用按 1,000,000 Token 上下文、131,072 工作窗口和 16,384 初始输出额度配置。工作窗口设为 0 可使用完整上下文，单次输出最多 384,000 Token。使用本地估算，不访问旧模型的分词服务。Flash 可审核配图，Pro 跳过配图。单价请按账户情况另行设置。

尚未使用数据库配置的部署也可以通过环境变量启用。设置 `RADAR_LLM_MODE=deepseek` 和 `RADAR_DEEPSEEK_API_KEY`，修改旧模板中已有的模型参数如下。

```dotenv
RADAR_LLM_BASE_URL=https://api.deepseek.com
RADAR_LLM_MODEL=deepseek-flash
RADAR_LLM_TOKENIZE_URL=
RADAR_LLM_JSON_MODE=json_object
RADAR_LLM_CONTEXT_WINDOW=1000000
RADAR_LLM_WORK_TOKENS=131072
RADAR_LLM_OUTPUT_TOKENS=16384
```

模型名称与能力见 [DeepSeek 官方模型说明](https://api-docs.deepseek.com/quick_start/pricing/)，请求格式见 [Chat Completions 文档](https://api-docs.deepseek.com/api/create-chat-completion)。

## 接真实 MCP

~~~dotenv
RADAR_MCP_MODE=http
RADAR_MCP_URL=http://实际内网地址/mcp
RADAR_MCP_HEADERS='{"实际头名称":"实际鉴权值"}'
~~~

使用官方 Python MCP SDK 的 Streamable HTTP，建立会话时发现工具定义。读取工具按白名单开放，排除 action_execute 和未经审查的 recipe_run，避免间接写操作。专题配方由本地 Agent 按目标、问题和证据规则执行。

如果已经通过管理员后台保存过配置，请在后台“系统配置”修改 MCP 连接；此时数据库业务配置优先于上述 .env 初始值。

upstream.py 与 evidence_adapter.py 适配实际信封、v1 卡片及版本原件。事件卡保留上游 card_id；结构化回包使用 snapshot: 内部引用，原件摘录使用 evidence: 内部引用，两者都保留完整来源快照，不冒充上游事件卡。直接上游仅为 MCP；不调用 BioCheck/verify_run。MCP 内容作为可信输入，缺少核验标签不阻断生成。写作和审核仅检查生成内容与材料的一致性、引用及完整性。

专题确认保存写入本地 PostgreSQL，返回 local_save_status=saved、upstream_save_status=not_requested、push_enabled=false。不会冒充上游已保存或推送已启用。

## 质量和任务语义

- 查询 Agent 自主选工具、根据冲突补查，受调用次数、时间、上下文和无进展次数约束。
- 任务保存配置版本、实际工具参数、缓存命中、来源覆盖、证据缺口和停止原因。
- 每段必须有卡片引用，禁止伪造卡号或把线索升级为事实。平台先过滤不满足发布条件的材料。
- 模型复核标题、摘要和正文的证据支持情况，未通过时有限次修订，仍失败则不发布。模型复核不改变上游材料的核验状态，不会触发外部核验服务。
- 稿件、引用和任务成功状态在同一事务中写入。worker 使用 SKIP LOCKED、租约心跳、重试上限和租约令牌，防止旧 worker 重复发布。
- 用户内容只归本人，不进入公共推荐。用户手动运行公共专题的结果也归该用户。
- 平台推荐按显式兴趣、时效排序，相同引用组合去重。游标签名、筛选绑定和固定评分时点保证分页一致。内容顺序不表示行业排名。
- 专题最新结果按任务提交时间排列，较旧任务晚完成不会替换较新结果。

## 身份与部署边界

运营工作台新增 **安卓版本** 页面：上传 APK 后自动识别版本号，保存发布后 App 检查并提示更新；客户端下载后校验并调用系统安装器。APK 与版本配置保存在 `var/app-updates`，部署时需保留。接口、反向代理上传限制与签名要求见 [安卓应用内更新说明](../docs/安卓应用内更新与版本发布.md)。

开发账号采用 PBKDF2 哈希。JWT 必须含 sub/iat/exp/iss/aud，issuer 为 bioradar-mobile，audience 为 bioradar-app。用户业务 API 验证会话并按所有者过滤。`GET /api/v1/mobile/radar/dashboard` 为公开的运营看板数据，不含用户内容；编辑接口仍要求管理员会话。生产环境由身份网关签发符合此契约的短期会话，使用强随机签名密钥，通过 HTTPS 网关部署。本项目不含公开注册、找回密码或企业 SSO 页面。

态势看板使用 `config/dashboard.json` 初始化，API 启动时预热到缓存 Redis。后台 **态势看板** 页面可查看、修改数据和图表展示属性，发布后同步 Redis；持久化结果保存在 `var/dashboard/published.json`，历史版本在同目录的 `history/`。Redis 被清空时从持久化文件恢复，不读业务数据库。发布目录必须允许服务账号写入，并纳入服务器备份。没有配置 Redis 时仅使用开发单进程内存模式，后台会明确显示。详细说明见 `../docs/态势看板与Excel数据维护.md`。

compose.yaml 的数据库口令仅是本机开发默认值，生产部署应使用独立凭据和数据库。不要复用含测试稿件的库作为正式业务库。

## 验证

~~~sh
python -m radar_backend.cli export-openapi
~~~

单次增量同步入口：python -m radar_backend.cli sync-upstream --consumer-id bioradar_app_backend --limit 20。已实测预览卡落库与幂等；正式 ACK、更正/撤回目前通过本地契约测试，仍待正式流实测。通知推送及独立原件查看页面未实现。更正自动关联仅覆盖真实上游卡号，详见 UPSTREAM_CONTRACT.md。
