"""Poll dev and redeploy a source checkout previously started with start-linux.sh.

The installed controller is root-owned; all repository code runs as service_user.
No deployment credentials are read from or written into the Git repository.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

APP = "bioradar-dev"
UPDATE = "bioradar-dev-update"
CONTROL = Path("/usr/local/lib/bioradar-dev-update")
CONFIG = Path("/etc/bioradar-dev-update.json")
STATE = Path("/var/lib/bioradar-dev-update")
UNITS = Path("/etc/systemd/system")
MARKER = "# Managed by BioRadar dev auto-deploy"


class UpdateError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise UpdateError(message)


def load_setup_config(path):
    """Only setup needs TOML; the installed updater reads standard-library JSON."""
    try:
        parser = importlib.import_module("tomllib")
    except ModuleNotFoundError as exc:
        if exc.name != "tomllib":
            raise
        try:
            parser = importlib.import_module("tomli")
        except ModuleNotFoundError as exc:
            if exc.name != "tomli":
                raise
            raise UpdateError(
                "系统 Python 缺少 TOML 解析模块：Python 3.10 请执行 "
                "sudo apt-get update && sudo apt-get install -y python3-tomli，"
                "然后重试 setup。Python 3.11+ 自带 tomllib；激活 .venv 不会改变 /usr/bin/python3。"
            ) from None
    try:
        return validate(parser.loads(path.read_text("utf-8-sig")))
    except parser.TOMLDecodeError:
        raise UpdateError("auto-deploy.toml 格式错误，请检查引号、字段和 TOML 语法") from None


def validate(config):
    keys = {
        "repo_dir",
        "service_user",
        "branch",
        "poll_seconds",
        "api_port",
        "health_timeout_seconds",
        "github_repo",
        "require_ci",
        "ci_workflow",
        "github_token_file",
    }
    require(isinstance(config, dict) and keys <= set(config) <= keys | {"publish_web"},
            "配置字段缺失或未知，请对照模板")
    require(type(config.get("publish_web", False)) is bool, "publish_web 必须是布尔值")
    for key in ("repo_dir", "service_user", "branch", "github_repo", "ci_workflow", "github_token_file"):
        require(isinstance(config[key], str), f"{key} 必须是字符串")
    for key in ("repo_dir", "github_token_file"):
        value = config[key]
        if key == "github_token_file" and not value:
            continue
        require(
            re.fullmatch(r"/[A-Za-z0-9_./-]+", value) and ".." not in Path(value).parts and value != "/",
            f"{key} 必须是无空格的绝对路径",
        )
    require(re.fullmatch(r"[a-z_][a-z0-9_-]{0,30}", config["service_user"]), "请填写 service_user")
    require(config["service_user"] not in {"root", "postgres"}, "请使用普通应用账号")
    require(config["branch"] == "dev", "此服务只跟踪 dev 分支")
    require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", config["github_repo"]), "github_repo 无效")
    require(re.fullmatch(r"[A-Za-z0-9_.-]+\.ya?ml", config["ci_workflow"]), "ci_workflow 必须是工作流文件名")
    require(type(config["require_ci"]) is bool, "require_ci 必须是布尔值")
    for key, lower, upper in (
        ("poll_seconds", 30, 86400),
        ("api_port", 1, 65535),
        ("health_timeout_seconds", 10, 600),
    ):
        require(type(config[key]) is int and lower <= config[key] <= upper, f"{key} 超出范围")
    return config


def write_private(path, text):
    require(not path.is_symlink(), "管理文件不能是符号链接")
    temporary = path.with_suffix(path.suffix + ".tmp")
    require(not temporary.exists() and not temporary.is_symlink(), "存在未完成的管理文件，请先检查 .tmp")
    with temporary.open("x", encoding="utf-8") as stream:
        stream.write(text)
    temporary.chmod(0o600)
    temporary.replace(path)


def ci_passed(config, sha, fetch=None):
    if not config["require_ci"]:
        return True
    query = urlencode({"branch": "dev", "event": "push", "head_sha": sha, "per_page": 100})
    address = f"https://api.github.com/repos/{config['github_repo']}/actions/workflows/{config['ci_workflow']}/runs?{query}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "BioRadar-dev-updater"}
    if config["github_token_file"]:
        token = Path(config["github_token_file"]).read_text().strip()
        require(bool(token) and "\n" not in token and "\r" not in token, "GitHub token 文件无效")
        headers["Authorization"] = "Bearer " + token
    try:
        if fetch is None:
            with build_opener().open(Request(address, headers=headers), timeout=20) as response:
                result = json.load(response)
        else:
            result = fetch(address, headers)
        runs = [
            run
            for run in result["workflow_runs"]
            if run.get("head_sha") == sha and run.get("head_branch") == "dev" and run.get("event") == "push"
        ]
        if not runs:
            print("等待 CI：目标提交还没有对应的 push 工作流。", flush=True)
            return False
        latest = max(runs, key=lambda run: (run["id"], run.get("run_attempt", 1)))
        passed = latest.get("status") == "completed" and latest.get("conclusion") == "success"
        if not passed:
            print("等待 CI：目标提交最新一次运行尚未成功。", flush=True)
        return passed
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise UpdateError(f"无法确认 GitHub CI，保留当前服务（{type(exc).__name__}）") from None


class Updater:
    def __init__(self, config):
        self.c = validate(config)
        self.repo = Path(config["repo_dir"])
        self.python = self.repo / "backend/.venv/bin/python"

    def run(self, args, *, app_user=False, timeout=600, check=True):
        # Do not let a caller's Python/Git/RADAR environment change deployed behavior.
        env = {
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "LANG": "C.UTF-8",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=15",
        }
        command = [str(arg) for arg in args]
        if app_user:
            command = ["runuser", "-u", self.c["service_user"], "--", *command]
        try:
            result = subprocess.run(
                command, cwd="/", env=env, text=True, capture_output=True, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            raise UpdateError("命令超时；请检查服务日志和网络") from None
        require(
            not check or result.returncode == 0,
            f"命令失败：{Path(str(args[0])).name}（退出码 {result.returncode}），输出未回显以免泄露连接凭据",
        )
        return result

    def git(self, *args, check=True):
        return self.run(["git", "-C", self.repo, *args], app_user=True, timeout=120, check=check)

    def preflight(self):
        import pwd

        require(pwd.getpwnam(self.c["service_user"]).pw_uid != 0, "应用账号不能具有 root UID")
        require(self.repo.is_dir() and self.repo.resolve() == self.repo, "仓库必须是已存在的真实目录")
        require(
            self.python.is_file() and (self.repo / "backend/.env").is_file(), "请先准备已有 .venv 和 .env"
        )
        require(
            self.git("rev-parse", "--show-toplevel").stdout.strip() == str(self.repo),
            "repo_dir 必须是仓库根目录",
        )
        require(self.git("branch", "--show-current").stdout.strip() == "dev", "服务器仓库必须切到 dev 分支")
        require(
            not self.git("status", "--porcelain", "--untracked-files=normal").stdout.strip(),
            "仓库存在未提交修改或未忽略的新文件；自动部署不会覆盖，请先处理",
        )
        expected = "git@github.com:" + self.c["github_repo"]
        require(
            self.git("remote", "get-url", "origin").stdout.strip().removesuffix(".git") == expected,
            "origin 必须是配置仓库的 SSH 地址",
        )
        require(
            not self.git(
                "ls-files", "--", "backend/.env", "backend/.venv", "deploy.toml", "auto-deploy.toml"
            ).stdout.strip(),
            "运行配置或虚拟环境不能被 Git 跟踪",
        )
        # Fail before stopping anything if the service account cannot read its environment.
        self.run(
            [
                self.python,
                "-c",
                "from pathlib import Path; Path(__import__('sys').argv[1]).read_bytes()",
                self.repo / "backend/.env",
            ],
            app_user=True,
        )

    def health(self):
        deadline = time.monotonic() + self.c["health_timeout_seconds"]
        opener = build_opener(ProxyHandler({}))
        while time.monotonic() < deadline:
            active = self.run(["systemctl", "is-active", "--quiet", APP], check=False).returncode == 0
            try:
                if active:
                    with opener.open(
                        f"http://127.0.0.1:{self.c['api_port']}/health/ready", timeout=3
                    ) as response:
                        if json.load(response).get("status") == "ok":
                            return
            except (OSError, ValueError):
                pass
            time.sleep(2)
        raise UpdateError("API/数据库/worker 未就绪，请查看 journalctl -u bioradar-dev")

    def state(self):
        path = STATE / "state.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def save(self, state):
        write_private(STATE / "state.json", json.dumps(state, indent=2) + "\n")

    def update(self, retry=False):
        self.preflight()
        self.git("fetch", "--no-tags", "origin", "+refs/heads/dev:refs/remotes/origin/dev")
        sha = self.git("rev-parse", "refs/remotes/origin/dev").stdout.strip()
        require(re.fullmatch(r"[0-9a-f]{40,64}", sha), "远程提交标识无效")
        state = self.state()
        head = self.git("rev-parse", "HEAD").stdout.strip()
        publish_web = self.c.get("publish_web", False)
        if sha == state.get("deployed_sha") and head == sha and (not publish_web or state.get("web_sha")):
            print("dev 没有新版本。", flush=True)
            return
        if sha == state.get("attempt_sha") and state.get("status") != "success" and not retry:
            print("该提交上次部署失败或被中断，已暂停重试；修复后执行 update --retry。", flush=True)
            return
        require(
            self.git("merge-base", "--is-ancestor", "HEAD", sha, check=False).returncode == 0,
            "本地与远程发生分叉或远程被强推，拒绝自动覆盖",
        )
        previous = state.get("deployed_sha") or "HEAD"
        changed = self.git("diff", "--name-only", previous, sha).stdout.splitlines()
        require(
            not any(
                path in {"backend/.env", "deploy.toml", "auto-deploy.toml"}
                or path.startswith("backend/.venv/")
                or (path.startswith("backend/.env.") and path != "backend/.env.example")
                for path in changed
            ),
            "新提交包含服务器配置/虚拟环境路径，拒绝覆盖",
        )
        if not ci_passed(self.c, sha):
            return
        web_changed = publish_web and (not state.get("web_sha") or any(
            path.startswith("frontend/web/") or path == "backend/deploy/native/publish-web.py" for path in changed
        ))
        only_web = publish_web and bool(changed) and all(path.startswith("frontend/web/") for path in changed)
        backend_pending = state.get("backend_pending", state.get("status") in {"deploying", "failed"})
        deployed_backend = state.get("backend_sha", state.get("deployed_sha"))
        deploy_backend = backend_pending or (sha != deployed_backend and sha != state.get("deployed_sha") and not only_web)
        print(f"部署 dev {sha[:12]}，上次成功 {state.get('deployed_sha', '未知')[:12]}", flush=True)
        state.update(attempt_sha=sha, status="deploying", backend_pending=deploy_backend)
        self.save(state)
        try:
            if deploy_backend:
                # Do not boot a partially updated checkout after an interrupted backend deployment.
                self.run(["systemctl", "disable", APP])
                self.run(["systemctl", "stop", APP])
            # Merge the exact fetched and CI-checked SHA, without a second fetch/pull race.
            self.git("-c", "core.hooksPath=/dev/null", "merge", "--ff-only", sha)
            if deploy_backend:
                self.restart_backend()
            self.health()
            if deploy_backend:
                self.run(["systemctl", "enable", APP])
                state["backend_pending"] = False
                state["backend_sha"] = sha
                self.save(state)
            if web_changed:
                print(f"发布同提交的网页 {sha[:12]}。", flush=True)
                self.run([self.python, self.repo / "backend/deploy/native/publish-web.py", self.repo, sha], app_user=True)
                state["web_sha"] = sha
        except Exception:
            if state["backend_pending"]:
                self.run(["systemctl", "stop", APP], check=False)
            state["status"] = "failed"
            self.save(state)
            raise
        state.update(deployed_sha=sha, status="success")
        self.save(state)
        print(f"部署成功：{sha[:12]}，API/数据库/worker 就绪。", flush=True)

    def restart_backend(self):
        print("更新 Python 运行依赖。", flush=True)
        self.run(
            [self.python, "-m", "pip", "install", "-r", self.repo / "backend/requirements.runtime.lock"],
            app_user=True,
        )
        self.run([self.python, "-m", "pip", "install", "--no-deps", "-e", self.repo / "backend"], app_user=True)
        self.run([self.python, "-m", "pip", "check"], app_user=True)
        print("启动数据库迁移、API 和 worker，等待就绪。", flush=True)
        self.run(["systemctl", "reset-failed", APP], check=False)
        self.run(["systemctl", "start", APP])


def units(config):
    # Paths and identifiers were restricted by validate(), preventing unit injection.
    return {
        APP + ".service": f"""{MARKER}
[Unit]
Description=BioRadar dev API and worker
After=network-online.target postgresql.service
Wants=network-online.target
StartLimitIntervalSec=120
StartLimitBurst=3

[Service]
Type=simple
User={config["service_user"]}
WorkingDirectory={config["repo_dir"]}/backend
ExecStart=/bin/bash {config["repo_dir"]}/backend/scripts/start-linux.sh
Restart=on-failure
RestartSec=10
TimeoutStopSec=45
KillMode=control-group
UMask=0077
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
""",
        UPDATE + ".service": f"""{MARKER}
[Unit]
Description=Check and deploy BioRadar dev
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 {CONTROL.as_posix()}/auto-deploy.py update
TimeoutStartSec=1800
UMask=0077
""",
        UPDATE + ".timer": f"""{MARKER}
[Unit]
Description=Poll BioRadar dev changes

[Timer]
OnBootSec=60
OnUnitInactiveSec={config["poll_seconds"]}
AccuracySec=5
Unit={UPDATE}.service

[Install]
WantedBy=timers.target
""",
    }


def setup(config):
    updater = Updater(config)
    updater.preflight()
    require(
        not (STATE / "state.json").exists(),
        "自动部署已初始化；请修改 /etc/bioradar-dev-update.json 或执行 update，无须重复 setup",
    )
    # The installed update command uses JSON, so it does not need a TOML parser.
    updater.run(["/usr/bin/python3", "-c", "import sys; sys.exit(sys.version_info < (3, 10))"])
    # Do not compete with a manually started process or the other deployment layout.
    for name in ("bioradar-api", "bioradar-worker", APP):
        require(
            updater.run(["systemctl", "is-active", "--quiet", name], check=False).returncode != 0,
            f"请先停止已有 {name} 服务",
        )
    with socket.socket() as probe:
        require(
            probe.connect_ex(("127.0.0.1", config["api_port"])) != 0,
            "API 端口仍被使用；请先在原终端 Ctrl+C 停止 start-linux.sh",
        )
    for name in units(config):
        path = UNITS / name
        require(not path.exists() or MARKER in path.read_text(), f"已有同名服务不属于本工具：{name}")
    for path in (STATE, CONTROL):
        require(not path.is_symlink(), "管理目录不能是符号链接")
        path.mkdir(parents=True, exist_ok=True)
        require(path.stat().st_uid == 0, "管理目录必须由 root 持有")
        path.chmod(0o700)
    write_private(CONFIG, json.dumps(config, indent=2) + "\n")
    write_private(CONTROL / "auto-deploy.py", Path(__file__).read_text("utf-8"))
    for name, content in units(config).items():
        write_private(UNITS / name, content)
        (UNITS / name).chmod(0o644)
    updater.run(["systemctl", "daemon-reload"])
    try:
        updater.run(["systemctl", "start", APP])
        updater.health()
    except Exception:
        updater.run(["systemctl", "stop", APP], check=False)
        raise
    # First setup adopts the already prepared checkout after verifying it starts.
    sha = updater.git("rev-parse", "HEAD").stdout.strip()
    updater.save({"deployed_sha": sha, "attempt_sha": sha, "status": "success"})
    updater.run(["systemctl", "enable", APP])
    updater.run(["systemctl", "enable", "--now", UPDATE + ".timer"])
    print("已托管 start-linux.sh 并启用 dev 定时更新。业务 .env 保持原样。", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "update"))
    parser.add_argument("--config", type=Path, help="setup 使用用户填写的 TOML 配置")
    parser.add_argument("--retry", action="store_true", help="手动重试上次失败的提交")
    args = parser.parse_args()
    require(sys.version_info >= (3, 10), "自动更新控制器需要系统 Python 3.10 或更高版本")
    require(sys.platform == "linux" and os.geteuid() == 0, "请在有 systemd 的 Linux 上通过 sudo 执行")
    require(Path("/run/systemd/system").is_dir(), "当前系统未运行 systemd")
    os.umask(0o077)
    # A root-owned global lock covers setup, the timer and manual retries.
    import fcntl

    with open("/run/lock/bioradar-dev-update.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("已有部署进行中，本轮跳过。")
            return
        if args.action == "setup":
            require(args.config is not None, "setup 必须指定 --config")
            setup(load_setup_config(args.config))
        else:
            require(args.config is None, "update 固定使用 /etc/bioradar-dev-update.json")
            Updater(json.loads(CONFIG.read_text())).update(retry=args.retry)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never print subprocess output, tokens, .env or full parser exceptions.
        print(
            str(exc)
            if isinstance(exc, UpdateError)
            else f"自动部署中断（{type(exc).__name__}），请检查配置和服务日志",
            file=sys.stderr,
        )
        sys.exit(1)
