# 原生部署与独立配置

已有 `start-linux.sh` 环境需要自动跟随 `dev` 更新时，见 [服务器自动部署](AUTO_DEPLOY.md)：填写一份配置后，由 systemd 托管当前启动脚本并定时检查远程提交和 CI。

适用：Linux + systemd，Python 3.12+，原生或已有 PostgreSQL（项目验证版本 17）。基础模式不依赖 Redis；启用并发调度与缓存时需准备两个独立 Redis 实例，见 [容量配置和运行诊断](CAPACITY.md)。不需要 Docker、Celery、浏览器或本地模型。尚未取得目标服务器配置，因此以下是可审核的起始配置，不是资源容量测试结论。

## MCP 认证默认值

在服务器 `backend/.env` 填写 `BIORADAR_MCP_STUDENT_TOKEN=你的实际口令`，即可自动发送 `Authorization: Bearer ...`。同名进程环境变量优先于 `.env`；非空 token 优先于管理员数据库或 `RADAR_MCP_HEADERS` 中的 Authorization（忽略头名称大小写），其他请求头保持。未配置或为空时沿用原认证头配置。

修改变量后重启 API 和 worker（自动部署托管模式用 `sudo systemctl restart bioradar-dev`；手动模式重启 `start-linux.sh`）。systemd 不会继承终端里临时 export 的变量，建议写入 `.env`。管理员系统配置页会回显当前生效的 MCP 认证头及来源；备用认证头不会覆盖已设置的 token。修改认证后请新建生成任务，旧任务的连接指纹会过期。

首次准备脚本将 `[mcp].token` 写入上述变量；已有 `.env` 不会被覆盖。变量值不写入 Git、任务快照或审计记录。

如果误把完整 `BIORADAR_MCP_STUDENT_TOKEN=...` 或 `Bearer ...` 粘贴进 token 值，后端会提取实际口令并去掉 Markdown 的下划线转义。已有后台 Bearer 头中的同类错误也会在实际使用和回显时纠正。最终请求头始终是 `Authorization: Bearer 实际口令`，不包含变量名或等号赋值前缀。

## 准备已有 PostgreSQL 的后端环境

在包含 `backend/` 的目录复制 `backend/deploy/native/deploy.toml.example` 为 `deploy.toml`，将文件权限设为 `600`，填写已有 PostgreSQL 的库名、账号、密码和连接地址。保持 `database.mode = "existing"`，并填写签名密钥、App 登录和 MCP/模型连接配置。

```sh
bash backend/deploy/native/install.sh --config "$PWD/deploy.toml" --check
bash backend/deploy/native/install.sh --config "$PWD/deploy.toml"
```

默认入口用当前账号在源码目录准备 `backend/.venv` 和 `backend/.env`。已有 `.env` 会保留，后续配置变更直接编辑该文件。数据库迁移和 API/worker 启动由运维单独执行。Python 从 PATH 或 `/opt/bioradar-python` 查找，也可通过 `BIORADAR_PYTHON` 显式指定解释器。

Redis 和并发参数填写在 `deploy.toml` 的 `[redis]`、`[capacity]` 中，新建环境时自动写入 `.env`。旧 TOML 没有这两个分组仍可用于基础模式。已有环境仅更新这两组参数可执行 `backend/.venv/bin/python backend/deploy/native/install.py --config "$PWD/deploy.toml" --update-capacity`，会备份 `.env` 并保留其他配置，详见 [容量接入步骤](CAPACITY.md)。`--check` 仅校验格式；实际 Redis 连接、认证与协调状态由启动入口的 `capacity check` 检查。脚本不自动安装 Redis 或重置其状态。

Redis 有密码时，在 `[redis]` 的 `cache_password`、`coordination_password` 填原文（包含 `@` 也无需编码），URL 仅填地址；ACL 用户名可填 `cache_username`、`coordination_username`。安装器自动编码认证信息，诊断会区分密码错误与连接失败。

请用运行后端的账号执行默认准备命令。如果此前用 `sudo` 准备过，先用 `ls -ld backend/.venv backend/.env` 核对现有环境的所有者。

如果业务库还不存在，保留 `database.mode = "existing"`，填入现有账号和密码（无最小长度要求），然后执行：

```sh
bash backend/deploy/native/install.sh --config "$PWD/deploy.toml" --create-database
```

此选项用配置中的账号连接 `postgres` 维护库，创建缺失的业务库，并以当前数据库账号为所有者。账号需要能连接维护库，创建时需要 `CREATEDB` 权限。已有业务库会直接跳过；账号和密码由现有 PostgreSQL 管理。

环境准备好后，从仓库根目录启动后端：

```sh
bash backend/scripts/start-linux.sh
```

启动脚本读取 `.env` 的数据库连接，按需创建业务库并迁移到最新版本，之后才启动 API 和 worker。账号只有在需要创建库时才需要 `CREATEDB` 权限。前台按 `Ctrl+C` 会停止两个进程。在另一个终端执行 `curl -fsS http://127.0.0.1:18765/health/ready` 检查就绪状态。预置可按需执行 `cd backend && .venv/bin/python -m radar_backend.cli import-presets` 导入。

## 完整系统服务部署

你只填写一份 `deploy.toml`，脚本负责安装和启动。自动安装系统依赖支持 **Ubuntu 24.04 + systemd + 系统 Python 3.12**；其他 Linux 需先准备 Python 3.12+、venv/pip、systemd、runuser 及已有 PostgreSQL，并设 `install_packages=false`、`database.mode="existing"`。脚本不安装 Docker，也不部署远端 MCP 或模型。

将代码仓库或 `BioRadar-backend-native.zip` 放到服务器并解压，在包含 `backend/` 的目录操作：

```sh
cp backend/deploy/native/deploy.toml.example deploy.toml
chmod 600 deploy.toml
nano deploy.toml
```

填写数据库密码、App 内测账号、管理员账号、签名密钥和 MCP 口令；检查模型地址及资源额度。密码直接填写原值，不需要 URL 编码。模板中的 `CHANGE_` 占位值必须替换。私网 MCP 和模型地址需要服务器已有网络连通条件。

填好后，一条命令完成部署：

```sh
sudo bash backend/deploy/native/install.sh --config "$PWD/deploy.toml" --deploy
```

脚本优先使用 PATH 中的 `python3.12`，也会查找由 uv 安装到 `/opt/bioradar-python` 的 Python 3.12。自定义安装位置可通过 `sudo BIORADAR_PYTHON=/绝对路径/python3.12` 传入。服务账号需要能访问并执行该解释器，以便创建和运行后端虚拟环境。

脚本依次检查配置和运行环境、检查上游 TCP 连通、安装运行依赖、建立服务账号和 Python 虚拟环境、准备 PostgreSQL、迁移表、初始化管理员及平台研究配置，然后启动 API（含管理页面）、worker 和开机自启动，最后检查 API、数据库与 worker 就绪状态。不会自动生成文章；首次进入后台后配置并运行快讯/专题任务。TCP 检查不代表已验证 MCP 口令、模型请求或文章质量。

也可以先只检查配置格式，不安装、不连接上游、不修改系统：

```sh
bash backend/deploy/native/install.sh --config "$PWD/deploy.toml" --deploy --check
```

| 配置分组 | 你决定的内容 |
| --- | --- |
| deployment | 安装路径、服务账号、是否安装系统依赖、是否检查上游网络 |
| database | `local` 自动准备本机库；`existing` 连接已有库，不创建账号、不改数据库密码 |
| app / login / admin | 运行环境、监听地址、稳定的签名密钥、内测 App 账号和初始管理员 |
| mcp / llm | 上游地址、口令、模型与 token 预算 |
| resources | API 并发、连接池、API/worker 的可选内存和 CPU 上限 |
| https | 可选 Nginx HTTPS 入口，使用你提供的域名及已存在的证书文件 |

默认使用 `development` 支持当前内测 App 密码登录，但连接真实 MCP 和模型；`production` 需要身份网关，详见下方登录说明。默认仅监听本机地址，安卓远程访问需要 HTTPS：可复用已有代理，或启用 `[https]` 并填写证书路径。脚本不申请证书、不配置 DNS。已有代理保持 `https.enabled=false`。

修改部署配置后，执行同一条命令重新应用。脚本保留数据库、已有管理员密码及已有研究 policy/skills/presets；会备份旧 `.env`，同步文件中的 MCP/LLM 配置到后台数据库，避免旧的后台连接配置使文件修改失效。已有数据库用户的密码不会被重置，因此文件必须填写该用户当前密码。内测 App 登录配置会按文件更新；`auth_secret` 必须保持原值，脚本拒绝直接覆盖旧密钥。

更新前备份数据库、密钥和当前代码。重新部署会短暂停止两个服务，失败时不会自动回滚数据库或恢复旧代码；修正报错后可再次运行。查看服务日志：

```sh
sudo systemctl status bioradar-api bioradar-worker
sudo journalctl -u bioradar-api -u bioradar-worker -n 80 --no-pager
```

以下为手动部署的备用方式。一键脚本会生成 `.env` 和服务文件，无须再手动填写这些模板。

## 手动部署的配置文件

| 文件 | 用途 |
| --- | --- |
| server.env.example | 数据库、MCP、模型、鉴权、API 并发和数据库连接池；检查后复制为 backend/.env |
| config/policy.toml | 单任务检索次数、耗时、材料数、缓存期限、重试、轮询间隔；配置包内附一份 |
| config/skills.json、config/presets.json | 写作/研究规则与平台预置任务；配置包内附一份 |
| resources.conf.example | API/worker 各自的可选 CPU、内存上限；默认不启用硬限制 |
| bioradar-api.service、bioradar-worker.service | 服务账户、工作目录、进程启动与重启 |

默认一个 API 进程、一个 worker 进程；worker 串行处理生成任务。API 并发上限 32，超限返回 503。数据库每进程最多 2+1 个连接，两服务最多 6 个，运维和迁移另外预留。调整 worker 数需要新增服务实例，并重新计算数据库连接预算；没有虚假的 worker_concurrency 配置项。

远程 Qwen 模型上下文默认 131072，工作预算 0 表示使用完整上下文；初始输出 16384，遇到输出长度限制自动扩容至模型剩余容量。查询次数、材料数、查询及总任务时长默认不限。长材料和历史通过完整存档、分页回读与笔记整理继续处理，详见 [复杂研报预算说明](RESEARCH_BUDGETS.md)。这些是远端推理配置，不是后端服务器的模型显存分配。内存限制示例仅供你决定，PostgreSQL、操作系统和反向代理的资源需单独预留。

配置优先级：进程环境变量 > backend/.env > 程序默认值。若数据库中已保存管理员配置，MCP/LLM、policy、skills、presets 会以该数据库版本为准；手动修改 .env 不会覆盖它。一键脚本会额外同步 MCP/LLM 连接配置到数据库。API/数据库连接池这些进程配置不受后台业务配置覆盖，修改后重启两服务。全新数据库使用文件中的初始业务配置。

## 手动首次部署

1. 在服务器准备 Python 3.12+、venv/pip 和 PostgreSQL。可直接连接现有数据库实例；不要额外启动容器。新建专属数据库用户与空业务库，例如在已安装 PostgreSQL 的服务器执行：

   ```sh
   sudo -u postgres createuser --pwprompt radar_app
   sudo -u postgres createdb --owner=radar_app radar_app
   ```

   如果已存在就跳过；不要导入本机带演示数据的库来代替空库。数据库密码填入主配置，含特殊字符时需按 URL 编码。

2. 建立服务账号，将后端包解压为 /opt/bioradar/backend。目录不同则改两个 service 文件的 WorkingDirectory 和 ExecStart。

   ```sh
   sudo useradd --system --user-group --home-dir /opt/bioradar --create-home --shell /usr/sbin/nologin bioradar
   # 将代码包中的 backend 目录放到 /opt/bioradar/backend 后：
   sudo chown -R bioradar:bioradar /opt/bioradar/backend
   sudo -u bioradar python3.12 -m venv /opt/bioradar/backend/.venv
   cd /opt/bioradar/backend
   sudo -u bioradar .venv/bin/python -m pip install -r requirements.runtime.lock
   sudo -u bioradar .venv/bin/python -m pip install --no-deps -e .
   ```

   运行依赖锁文件排除了 Playwright、pytest、ruff 等测试工具；无须安装 Chromium 或 Android SDK。私网地址须从服务器可达，MCP/LLM 不可达时不会退回演示数据。

3. 检查 server.env.example，填入数据库密码、MCP Bearer、随机签名密钥，按需填写 LLM 密钥与域名。保存为 /opt/bioradar/backend/.env；不要执行 source .env，不要上传本机已有凭据文件。签名密钥也用于后台连接凭据加密，需要备份并保持稳定。

   ```sh
   sudo chown bioradar:bioradar /opt/bioradar/backend/.env
   sudo chmod 600 /opt/bioradar/backend/.env
   sudo -u bioradar .venv/bin/python -m radar_backend.cli migrate
   sudo -u bioradar .venv/bin/python -m radar_backend.cli import-presets
   sudo -u bioradar sh -c 'umask 077; .venv/bin/python -m radar_backend.cli create-admin --username admin'
   ```

   初始管理员密码只写入 backend/.local-admin-access.txt，可从服务器读取后登录后台修改。预置任务默认状态以 presets 配置为准，导入仅建立专题定义，不会伪造文章或自动运行禁用任务。

4. 安装进程服务。应用自行读取 .env，服务文件不内嵌凭据。

   ```sh
   sudo cp deploy/native/bioradar-api.service deploy/native/bioradar-worker.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now bioradar-api bioradar-worker
   curl --fail http://127.0.0.1:18765/health/ready
   sudo journalctl -u bioradar-api -u bioradar-worker -n 80 --no-pager
   ```

   PostgreSQL 应先启动并具备自启动能力。服务只在进程异常退出时重启，不会自行安装或更改 PostgreSQL。若启动时数据库未就绪，查看日志和服务重试状态。

5. 默认 API 仅监听 127.0.0.1，复用现有反向代理向外提供 HTTPS，代理到配置的端口；管理员页面在 /admin/。Android 正式远程连接要求 HTTPS，不能将服务器任意 HTTP 地址当作正式客户端入口。生产模式不提供 /app/ 网页预览。

## 现有登录边界

RADAR_ENVIRONMENT=production 会关闭 App 开发账号登录；生产 App 会话必须由身份网关签发（HS256，iss=bioradar-mobile，aud=bioradar-app，sub/iat/exp 必填）。本项目当前没有完整公开用户账号服务；管理员账号是独立的，不可用来登录 App。部署这两个进程本身不等于完成正式 App 身份接入。

如果当前只是受控内测、仍需使用现有 App 用户名密码界面，可以明确将环境设为 development 并配置 RADAR_AUTH_USERS。MCP/LLM 仍保留 http/openai，不要改回 fixture。生成密码哈希可在服务器运行下面命令，输入不会回显；将输出作为 .env 中 RADAR_AUTH_USERS 的 JSON 值（外层使用单引号）。

```sh
.venv/bin/python -c 'import getpass,json; from radar_backend.auth import password_hash; print(json.dumps({"tester":{"user_id":"tester","password_hash":password_hash(getpass.getpass("Password: "))}}))'
```

## 可选资源上限

API 和生成 worker 独立配置数据库连接池。设置 `RADAR_API_DB_*` 和 `RADAR_WORKER_DB_*` 可分别覆盖对应的通用 `RADAR_DB_*` 值。旧配置仍可使用通用值。新模板的单机起点是 API 8 条池内连接和 4 条溢出连接、每个 worker 2 条池内连接和 1 条溢出连接，两者的池等待时间都是 5 秒。API 连接池等待超限时返回 HTTP 503。journal 中可按 `database_pool_timeout` 找到连接池超限，按 `slow_request` 找到耗时至少一秒的请求。

上线前按各类进程数乘以各自的连接池上限，再加上数据库迁移、运维和其他应用的连接需求。数据库需保留日常运维容量。正式运行使用具有最小业务权限的数据库账号。生产 App 的身份网关、HTTPS 入口和压测容量需要在开放流量前验证。

把 resources.conf.example 分别复制为 /etc/systemd/system/bioradar-api.service.d/resources.conf 和 /etc/systemd/system/bioradar-worker.service.d/resources.conf，按机器实际情况去掉所需行的注释并调整。执行 systemctl daemon-reload 后重启。示例不会默认施加内存硬上限，避免未经容量验证就让运行中任务因额度过低被终止。

## 更新已有服务器

保留服务器 .env 和数据库；先备份数据库、当前代码及密钥，再停止两个服务、上传新代码，按需更新虚拟环境。依次执行 migrate、scripts/backfill-reader-metadata.py、import-presets 后启动服务并检查 /health/ready。普通更新无需反复执行 create-admin。

被中断的生成任务在租约到期后可被重新领取，不保证强制停止时立即完成。回滚前确认数据库结构与旧代码兼容；不要用删库或覆盖密钥作为回滚办法。

## 打包与验证范围

开发机在 backend 目录运行 python scripts/package-native.py，生成 dist/BioRadar-backend-native.zip 和 dist/BioRadar-backend-config.zip。代码包只收录运行所需白名单文件；配置包是上述模板与初始业务配置，未导出数据库里的后台覆盖值和实际凭据。

已在开发机验证配置加载、进程参数与连接池配置传递，并检查压缩包不含本机凭据、数据库、虚拟环境及测试工具。Linux systemd 服务尚未在你的目标服务器运行；服务器系统版本、反向代理与数据库资源由你按实际情况决定。

## 发布同仓网页端

正式网页位于同仓 `frontend/web/`。CI 检查同一提交的后端和网页资源。开启自动网页发布后，服务器从已通过 CI 的同一个 BioRadar-APP 提交发布网页。只有 `frontend/web/` 改动时，部署只更新静态站点。

在服务器上给现有部署账号创建发布目录。发布脚本从指定 Git 提交读取 `frontend/web/` 的静态资源，切换 `current` 前会校验站点入口和同源 API 路径。手工首次发布可用以下命令，从服务器当前已部署的提交取文件。

```bash
sudo install -d -m 0755 -o "$(id -un)" /var/www/bioradar-web /var/www/bioradar-web/releases
python3 backend/deploy/native/publish-web.py "$PWD" "$(git rev-parse HEAD)"
```

首次接入时，将 `bioradar-web.locations.conf` 安装到 `/etc/nginx/snippets/`，在现有 `radar.jsbpia-ss.com` 的 HTTPS `server` 中加入 `include /etc/nginx/snippets/bioradar-web.locations.conf;`。该片段提供首页和静态资源。保留原有 `location /` 后端反向代理，用于 `/api/`、`/admin/`、`/app/`、`/health/ready` 和 `/docs`。如果现有 `server` 已有 `root` 或同名静态 `location`，将相应规则合并后再应用。通过 `sudo nginx -t` 后执行 `sudo systemctl reload nginx`。

已有自动部署使用 root 管理的已安装控制器。首次接入时按[自动部署说明](AUTO_DEPLOY.md)更新控制器，并在服务器更新配置启用 `publish_web`。之后普通发版只需推送 BioRadar-APP 的 `dev`。

检查 `/` 和 `/app.mjs` 返回 `200`，后者的 MIME 为 JavaScript。未登录访问 `/api/v1/mobile/feed` 应返回 JSON `401`，现有 `/admin/` 仍应可访问。回滚时将 `current` 原子切回 `releases` 下的上一版目录，再检查同样的入口。
