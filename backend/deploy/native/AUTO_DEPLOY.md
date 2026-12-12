# dev 自动更新（已有 start-linux.sh 环境）

流程：服务器每分钟通过 SSH fetch `origin/dev` → 检查该 SHA 的 GitHub CI → 快进到同一个提交 → 更新 Python 依赖 → 重新运行 `start-linux.sh`（迁移数据库、启动 API/worker）→ 检查 `/health/ready`。部署期间会短暂停机。

无需给服务器开放 webhook 端口，不使用 Docker，不在服务器编译 Android。APK 仍需由客户端构建流程分发。此模式专门接管原先手动运行 `start-linux.sh` 的源码目录；不要与 `bioradar-api` / `bioradar-worker` 两服务模式同时运行。

## 一次性准备

服务器需有 systemd、Git、SSH、系统 `/usr/bin/python3` 3.10+，并已用普通 Linux 账号准备好后端 `.venv`（Python 3.12+）和 `.env`。自动更新继续使用该账号及其 SSH 配置，不创建账号、不修改业务连接配置。若目前是 root 手动运行，请先迁移至普通应用账号并验证 `start-linux.sh` 能正常启动。

Python 3.11+ 自带 TOML 解析器；系统 Python 为 3.10 时，首次 setup 需要安装兼容模块：

```sh
/usr/bin/python3 --version
sudo apt-get update
sudo apt-get install -y python3-tomli
```

激活后端 `.venv` 不会改变明确指定的 `/usr/bin/python3`。无需更换系统 Python；安装后的定时更新只读 JSON，不依赖 TOML 模块。旧版本脚本若只显示 `ModuleNotFoundError`，请先 `git pull --ff-only origin dev` 获取兼容修复，再安装上述模块并重试 setup。

在服务器用应用账号进入仓库，先停止原终端的 `start-linux.sh`（Ctrl+C），然后：

```sh
git remote -v
# origin 应为 git@github.com:LazyLazyFolivora/BioRadar-APP.git
git fetch origin
git switch dev
git pull --ff-only origin dev
git status --short
```

服务器需已有该账号的 SSH 拉取权限、已核验并保存 GitHub 主机密钥，且无需交互输入密码。可使用 GitHub 仓库 Settings → Deploy keys 中的只读密钥。脚本不会关闭 SSH 主机校验，也不会覆盖未提交修改。`.env`、`.venv`、`deploy.toml`、`auto-deploy.toml` 应被 Git 忽略；研究规则等已跟踪文件不要直接在服务器修改，可在管理后台配置或提交到仓库。

GitHub 上先按 CI 配置说明创建 `.github/workflows/ci.yml`，至少监听 `push.branches: [dev]`。默认只接受该 SHA 最新一次 **push** 工作流的 `completed/success`；PR 检查、其他提交成功、取消/跳过/失败都不算通过。没有工作流或 API 不可达时，服务器继续运行当前版本。公共仓库可匿名查询；私有仓库另需 `Actions: read` 的 GitHub token 文件，其路径填入配置。token 不写进仓库，文件应仅 root 可读。可明确设置 `require_ci=false` 跳过 CI 门槛。

## 填一份配置并启用

在仓库根目录：

```sh
cp backend/deploy/native/auto-deploy.toml.example auto-deploy.toml
chmod 600 auto-deploy.toml
nano auto-deploy.toml
# 修改 repo_dir、service_user，确认 api_port 与 backend/.env 一致。
sudo /usr/bin/python3 backend/deploy/native/auto-deploy.py setup --config "$PWD/auto-deploy.toml"
```

首次 setup 接管当前已准备好的本地 `dev`，启动并检查就绪后，将当前提交记为初始部署版本；此初始化步骤不会 fetch 或检查 CI。之后每次自动更新都会检查 CI。setup 不读取 deploy.toml，不重写 `.env`，不创建管理员、不导入演示内容。

安装结果：

| 位置/服务 | 作用 |
| --- | --- |
| `bioradar-dev.service` | 以配置的普通账号运行 start-linux.sh，托管 API 和 worker，开机自启 |
| `bioradar-dev-update.timer` | 默认每轮结束后 60 秒检查一次 dev |
| `bioradar-dev-update.service` | 检查版本与 CI，执行部署 |
| `/etc/bioradar-dev-update.json` | 安装后的更新配置，root 管理；之后修改此文件生效，原 TOML 不会被自动重读 |
| `/usr/local/lib/bioradar-dev-update/auto-deploy.py` | root 持有的控制器；Git 和 Python 应用命令全部降权执行 |
| `/var/lib/bioradar-dev-update/state.json` | 上次成功 SHA、本次尝试 SHA 和状态；提交成功只在健康检查通过后记录 |

仓库更新不会自动替换 root 控制器及服务定义；将来升级自动部署工具本身需单独审核安装。修改 JSON 中的 `poll_seconds` 不会重写 timer，周期应通过 `systemctl edit bioradar-dev-update.timer` 设置 `OnUnitInactiveSec` 后 daemon-reload/restart；修改账号或路径也需同步修改 `bioradar-dev.service`，不要仅改 JSON。

## 查看和控制

### 启用同仓网页发布

先按[网页部署说明](README.md#发布同仓网页端)准备静态目录和现有 Nginx HTTPS 站点。已有服务器在没有部署任务运行时，从已验收的仓库提交更新已安装的控制器：

```sh
sudo install -m 0755 backend/deploy/native/auto-deploy.py /usr/local/lib/bioradar-dev-update/auto-deploy.py
sudoedit /etc/bioradar-dev-update.json
sudo systemctl start bioradar-dev-update.service
```

在 JSON 顶层加入 `"publish_web": true`。新安装可在 `auto-deploy.toml` 中设置 `publish_web = true`。只变更 `frontend/web/` 的提交会跳过后端重启；两者一起变化时，后端先通过健康检查，再激活同一个提交的网页。`state.json` 的 `web_sha` 记录当前静态发布所用的提交。若网页发布失败，已就绪的后端继续运行，修复目录或权限后可用 `update --retry` 重试。

### 查看运行状态

```sh
sudo systemctl status bioradar-dev bioradar-dev-update.timer
sudo journalctl -u bioradar-dev-update -n 80 --no-pager
sudo journalctl -u bioradar-dev -n 80 --no-pager
sudo systemctl start bioradar-dev-update.service  # 立即检查一轮
sudo systemctl disable --now bioradar-dev-update.timer  # 暂停自动更新
sudo systemctl enable --now bioradar-dev-update.timer   # 恢复自动更新
```

同一时刻只允许一轮部署。Git 拉取或 CI 检查失败不会停止服务。仓库脏、历史分叉或远程强推会拒绝更新；不会执行 `reset --hard` 或 `git clean`。

## 部署失败与恢复

进入部署后暂停应用开机自启并停止服务，再更新源码与依赖。成功后恢复自启；依赖安装、迁移或健康检查失败时会停止服务，记录失败 SHA，并暂停该 SHA 的自动重试。若进程被强制中断，也不会把该提交当作成功。修复后可主动重试：

```sh
sudo /usr/bin/python3 /usr/local/lib/bioradar-dev-update/auto-deploy.py update --retry
```

即使本地 HEAD 已更新到失败 SHA，重试仍会继续部署；新的后续提交可自动再尝试。失败时不会自动回滚数据库或源码，因此这不是零停机/自动回滚方案。数据库迁移可能已执行，升级前需保留数据库备份；回退代码先判断迁移兼容性。状态文件保留上次成功 SHA 供排查。

## 验证范围

离线回归覆盖 CI 精确提交匹配、失败/等待保持现有服务、只允许快进、保护配置路径、部署顺序、健康检查失败、相同 SHA 重试及降权执行。运行：`python -m unittest discover -s backend/tests -p test_auto_deploy.py -v`。尚未在目标 Linux 服务器执行实际接管与自动部署。
