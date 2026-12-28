# BioRadar 管理员工作台

日期：2026-12-07。范围：平台快讯、专题及其研究配置。后台位于 /admin/，API 前缀为 /api/v1/admin；与 Android 共用本后端和 PostgreSQL。

## 操作流程

1. 运维执行 create-admin 创建独立管理员账号，凭据保存在本机 .local-admin-access.txt。
2. 登录工作台，在“系统配置”中配置 MCP、模型连接、token 预算、查询预算、缓存与推荐权重。未取得真实 MCP 地址时保持演示模式。
3. 在“编排 Skills”维护研究方法：必答问题、证据要求、补查方向、正文结构、发布规则及最低引用卡片数。修改已有方法时更新版本号。
4. 在“快讯与专题”新建平台规则，指定研究问题、范围、Skill、更新频率及发布方式。默认手动触发、人工审核。自动更新与自动发布是两个独立开关。
5. 点击“生成一篇”，打开任务详情查看当前阶段、阶段耗时、最近进展和当前调用。运行中详情自动刷新，也可以手动刷新。成功后预览正文和证据，确认覆盖缺口及自动核验结果，然后发布。
6. 发布的快讯进入 App 平台 feed；专题报告进入对应专题。退回或下架的内容不可被 App 列表和详情读取。
7. 失败任务可按当前配置创建重试任务；原失败记录保留，重试稿件一律重新走人工审核。操作记录保留配置修改、生成、重试、审核和认证事件。

本期内容审核支持预览、发布、退回、下架、复核后重新发布，不包含正文在线编辑。内容有问题时调整规则/Skill 后重新生成，保留原稿及证据链。

## 手动发布图文快讯

1. 登录运营后台，打开「内容审核 → 手动发布快讯」。在「导入 Word」选择未加密的 .docx（不超过 10 MB）。请将图片嵌入文档，先把表格、文本框转换成普通段落或图片。
2. 填写原文 HTTPS 链接、原作者和所属栏目。核对标题和摘要。首个加粗短段落或标题样式会作为标题，摘要默认取正文开头。导入不会自动翻译或润色。
3. 选中文字可加粗或插入网页链接。把光标放到正文中点「插入图片」，也可以在缩略图下点「移到光标」或「移除」。正文中的图片标记在预览时替换为图片，第一张同时用作列表封面。每篇最多 20 张，支持 JPG、PNG、WebP。
4. 点「预览快讯」检查图文顺序、署名、转载权限和置顶选项。可「返回编辑」继续调整，只有「确认发布」会公开快讯。
5. 修改已发布的手动快讯时，进入「内容审核 → 查看与审核 → 编辑快讯」，预览后点「确认更新」。原文链接、快讯 ID 和发布时间保持不变。如果提示内容已变更，请另存本次修改并重新打开最新稿件。

## 页面与接口

所有业务响应沿用 Envelope：code、status、message、data。分页列表返回 data.items、data.total，采用 limit（1–100，默认 20）与 offset。UUID 路径参数由服务端校验。详细输入结构见 openapi.json 或 /docs。

| 方法 | 路径（省略 /api/v1/admin） | 用途 |
|---|---|---|
| POST | /auth/login | 管理员账号密码登录 |
| GET | /auth/me | 当前管理员 |
| POST | /auth/logout | 使当前账号已签发的全部会话失效 |
| POST | /auth/password | 校验旧密码后修改，撤销已有会话 |
| GET | /overview | 平台内容、任务、规则统计及实际运行模式 |
| GET / PUT | /configuration | 读取/保存版本化配置；管理员可查看生效的 MCP 认证头，模型密钥仅返回是否已设置 |
| POST | /presets/{key}/runs | 按平台规则创建快讯/专题报告任务 |
| GET | /contents | 平台内容列表；status、kind、q 筛选 |
| GET | /contents/{id} | 正文、引用快照、自动审核、生成任务关联 |
| POST | /contents/{id}/moderation | publish / reject / withdraw |
| GET | /jobs | 平台任务列表，支持按 `status` 和完整 `job_id` 筛选 |
| GET | /jobs/{id} | 实时进度、近期调用、输入快照、查询过程、覆盖缺口、输出与错误 |
| POST | /jobs/{id}/retry | 为失败任务创建新任务，保留 retry_of |

在 Linux 上按任务 ID 查询完整进程日志，例如：

```sh
sudo journalctl -u bioradar-dev.service -u bioradar-worker.service --grep 'job_id=完整任务ID' --no-pager
```

日志关联任务、尝试次数、阶段和调用编号，记录 MCP 方法、模型调用类型、耗时、结果和错误类型。调用参数、提示词、回包和凭据不写入这些日志。后台详情保留本次尝试最近的 24 条进展事件。
| GET | /audit | 分页操作记录，包含配置变更前后数据 |

创建任务与重试必须带 Idempotency-Key。同一作用域内相同键、相同请求返回原任务；相同键配不同请求返回 409。

审核请求示例：

~~~json
{"action":"publish","expected_revision":1,"reason":"已核对原件及结论"}
~~~

退回和下架必须说明原因。审核通过行锁与 moderation_revision 防止并发覆盖。发布时重新检查稿件引用、事实性质、上游明确限制和来源快照；自动审查未通过、缺少引用、私有用户内容及生产环境中的演示稿不能发布。

配置保存请求：

~~~json
{
  "expected_revision": 3,
  "document": {
    "policy": {"说明": "完整 Policy 对象，见 OpenAPI"},
    "skills": [],
    "presets": [],
    "connections": {"说明": "完整连接配置，见 GET /configuration"}
  },
  "secrets": {"llm_api_key": "新密钥"}
}
~~~

上例只说明外层协议，内部对象须使用 GET 返回的完整结构。未提供的 secrets 字段保持原值；空字符串清除模型密钥，空对象清除备用 MCP 认证头。配置不支持任意服务端文件路径、数据库地址或鉴权签名密钥写入。Skill 编号唯一，保留 basic；预置引用的 Skill 必须存在；已有预置不得更改 brief/topic 类型。

MCP 的 Authorization 默认优先使用服务器 `BIORADAR_MCP_STUDENT_TOKEN`（进程环境优先于 backend/.env），自动添加 `Bearer `。未设置或为空时使用旧认证头；其他请求头照常保留。`credentials.mcp_headers` 返回实际生效的头，`mcp_student_token_set` 表示是否由此变量提供 Authorization。管理员页面只读回显这份配置，备用输入框仅修改数据库备用头。清空备用头不会清除服务器变量；修改变量后重启 API/worker 并重新提交任务。认证接口继续要求管理员身份并设置 `Cache-Control: no-store`；token 不进入任务快照或审计记录。

## 数据表和状态

| 表 / 字段 | 含义 |
|---|---|
| administrators | 管理员 UUID、唯一用户名、PBKDF2 密码摘要、启用状态、token_version |
| admin_configuration | 单例配置；revision、data JSONB、encrypted_secrets、updated_at |
| admin_audit | 操作者、动作、对象、details JSONB、时间 |
| contents.moderation_revision | 审核操作的乐观锁版本，初始为 1 |
| contents.published_at | 草稿允许为空；首次发布/重新发布时写入时间 |
| contents.status | draft、published、rejected、withdrawn |
| generation_jobs.input_json | 新增 publication_mode、retry_of、连接认证指纹；保留完整研究配置快照 |

迁移 0002 增加管理表与审核字段，不改变已有已发布内容。存在未发布稿件时拒绝降级到旧版，避免旧版误把草稿当成公开内容。

草稿可发布或退回；已发布内容可下架；已退回/下架内容经复核可以重新发布。操作记录保存每次状态变化和理由。

用户自定义内容继续归属于用户，管理员内容和任务接口不返回这些私有资源，也没有将私有内容转换为平台内容的接口。

## 配置生效与任务一致性

- 未保存后台配置时，读取 config 文件与 .env 的初始值；保存后使用数据库配置。
- API、worker、调度器读取同一份数据库配置，无需靠重启同步。服务启动导入预置会尊重数据库配置。
- 已提交任务保留自己的 Skill、预算、模型名称与发布策略。修改研究方法不会改变历史任务。
- MCP/模型服务地址、模式或认证凭据变化后，尚未开始的旧任务以 config_changed 失败，需新建重试；运行中的调用保留启动时设置。防止将新密钥送到旧服务地址。
- 配置保存通过事务锁及 expected_revision 防止覆盖。专题规则同步在同一事务内，删除规则会归档对应平台专题，保留历史稿件。
- 定时任务、后台手动生成和 App 运行专题在共享配置锁下读取配置并提交任务，避免混用新旧版本。App 保留专题显式指定的 Skill；该方法被移除时返回 409，要求更新研究配置。
- 调度器约每 30 秒检查规则。任务按规则、时间窗口和规则版本幂等；刚启用规则会为当前时间窗口提交任务。
- 模型工作预算 0 表示使用完整 context_window；正数需满足 output_tokens < work_tokens <= context_window。输出额度为初始值，长度不足时自动扩容。工具缓存期限允许 0–604800 秒；0 表示不缓存。
- 查询次数、材料数量、连续无新卡片次数、查询时长、总任务时长默认 0（不限）；单次工具字符数 0 表示自动分页，不丢弃剩余正文。编辑轮数默认 6，0 可不限；模型请求等待默认 900 秒，0 可关闭。详见 [预算与旧配置升级](deploy/native/RESEARCH_BUDGETS.md)。
- 新任务的 TTL=0 会跳过已有缓存；缩短 TTL 后同时按缓存原到期时间和当前有效期检查新鲜度。已经开始的任务仍使用其配置快照。
- 推荐权重变化使旧 feed 分页游标失效，客户端重新刷新后使用新排序。

## 账号与部署

管理员 JWT 使用独立的 bioradar-admin audience，每次请求检查数据库账号状态及 token_version。普通 App token 不能调用管理 API，管理员 token 也不能冒用 App 用户。会话最长 8 小时；浏览器存入 sessionStorage，关闭标签页即清除。密码修改或退出使该管理员的所有已签发会话失效。

页面所有模型文本和上游内容使用文本节点呈现；没有远程脚本依赖；CSP 禁止内联脚本与外部嵌入。管理接口不依赖 cookie。管理员密码 PBKDF2 摘要保存；连接凭据用 Fernet 加密，密钥由部署签名密钥派生。签名密钥须稳定保存并备份，轮换时需先处理配置凭据的解密与重新加密。

当前为单一管理员权限等级，CLI 可创建多个账号；未实现细粒度 RBAC、账号管理页面、MFA 或 SSO。登录速率限制为 API 进程内实现，生产多实例部署应在反向代理增加统一限流。正式部署使用 HTTPS，并把管理入口放在受控网络；应用默认仅监听本机。

工作概览显示生成进程状态。worker 每 10 秒刷新 PostgreSQL 心跳，45 秒内没有有效心跳时显示不可用，/health/ready 同时返回 503。本机启动脚本通过监督进程自动重启异常退出的 worker；暂时性数据库错误在 worker 内按 1–30 秒退避恢复。心跳表示进程存活，不等价于任务质量、完成速度或持续进展。

## 验证方法

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/tests.xml
.\.venv\Scripts\python.exe scripts/test-admin-browser.py
.\.venv\Scripts\python.exe -m ruff check radar_backend tests scripts migrations
.\.venv\Scripts\python.exe -m alembic check
~~~

浏览器验收使用已安装的 Edge，无需下载浏览器。脚本使用端口 18766 与随机 PostgreSQL 测试 schema，测试后清理自己的 schema；不会改动运行中的业务库配置。截图与结果保存在 artifacts/admin-*.png 和 admin-browser.json。

scripts/test-live-admin.py 的先前验收使用合成 MCP 与实际 Qwen，结果保存在 artifacts/admin-live.json。12 月 7 日后续已接入真实 MCP，当前接入边界见 UPSTREAM_CONTRACT.md。生成可能耗时数分钟，失败任务及核验意见均可在工作台查询。预览卡片即使人工审核也不能作为正式稿发布。
