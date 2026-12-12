"""Offline regression tests: no SSH, systemd or live upstream calls."""

import importlib.util
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "auto_deploy", Path(__file__).resolve().parents[1] / "deploy/native/auto-deploy.py"
)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
OLD, NEW = "a" * 40, "b" * 40


def config():
    return {
        "repo_dir": "/srv/BioRadar-APP",
        "service_user": "radar",
        "branch": "dev",
        "poll_seconds": 60,
        "api_port": 18765,
        "health_timeout_seconds": 120,
        "github_repo": "LazyLazyFolivora/BioRadar-APP",
        "require_ci": True,
        "ci_workflow": "ci.yml",
        "github_token_file": "",
    }


class FakeUpdater(module.Updater):
    def __init__(self):
        super().__init__(config())
        self.calls = []
        self.saved = {"deployed_sha": OLD, "attempt_sha": OLD, "status": "success"}
        self.head, self.remote = OLD, NEW
        self.fail_dependency = False
        self.fail_health = False
        self.diverged = False
        self.changes = "backend/radar_backend/api.py\n"

    def preflight(self):
        pass

    def state(self):
        return deepcopy(self.saved)

    def save(self, state):
        self.saved = deepcopy(state)

    def health(self):
        self.calls.append(("health",))
        if self.fail_health:
            raise module.UpdateError("not ready")

    def run(self, args, **kwargs):
        args = [str(arg) for arg in args]
        self.calls.append(tuple(args))
        if "pip" in args and self.fail_dependency:
            raise module.UpdateError("pip failed")
        return subprocess.CompletedProcess(args, 0, "", "")

    def git(self, *args, check=True):
        self.calls.append(("git", *args))
        if args == ("rev-parse", "HEAD"):
            return subprocess.CompletedProcess(args, 0, self.head, "")
        if args == ("rev-parse", "refs/remotes/origin/dev"):
            return subprocess.CompletedProcess(args, 0, self.remote, "")
        if args[0] == "merge-base":
            return subprocess.CompletedProcess(args, int(self.diverged), "", "")
        if args[0] == "diff":
            return subprocess.CompletedProcess(args, 0, self.changes, "")
        if "merge" in args:
            self.head = args[-1]
        return subprocess.CompletedProcess(args, 0, "", "")


class AutoDeployTests(unittest.TestCase):
    def test_setup_config_uses_builtin_tomllib_or_python310_tomli(self):
        import tomllib

        example = Path(module.__file__).with_name("auto-deploy.toml.example")
        source = example.read_text("utf-8").replace("CHANGE_LINUX_USER", "ubuntu")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "auto-deploy.toml"
            path.write_text(source, encoding="utf-8-sig")
            for fallback in (False, True):
                with self.subTest(fallback=fallback):

                    def import_parser(name):
                        if fallback and name == "tomllib":
                            raise ModuleNotFoundError("No module named tomllib", name="tomllib")
                        return tomllib

                    with patch.object(module.importlib, "import_module", side_effect=import_parser) as loader:
                        result = module.load_setup_config(path)
                    self.assertEqual(result["service_user"], "ubuntu")
                    self.assertEqual(
                        [c.args[0] for c in loader.call_args_list],
                        ["tomllib", "tomli"] if fallback else ["tomllib"],
                    )

    def test_setup_missing_parser_explains_system_dependency(self):
        def missing(name):
            raise ModuleNotFoundError("missing", name=name)

        with patch.object(module.importlib, "import_module", side_effect=missing):
            with self.assertRaisesRegex(module.UpdateError, "python3-tomli"):
                module.load_setup_config(Path("unused.toml"))

    def test_setup_bad_toml_does_not_expose_its_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "auto-deploy.toml"
            path.write_text('token = "private-value" trailing', encoding="utf-8")
            with self.assertRaises(module.UpdateError) as error:
                module.load_setup_config(path)
            self.assertIn("格式错误", str(error.exception))
            self.assertNotIn("private-value", str(error.exception))

    def test_config_rejects_injection_root_and_invalid_fields(self):
        for key, value in (
            ("repo_dir", "/srv/x\nExecStart=bad"),
            ("repo_dir", "/srv/../etc"),
            ("service_user", "root"),
            ("branch", "release"),
            ("require_ci", "true"),
            ("poll_seconds", 1),
            ("ci_workflow", "../ci.yml"),
        ):
            with self.subTest(key=key, value=value):
                data = config()
                data[key] = value
                with self.assertRaises(module.UpdateError):
                    module.validate(data)

    def test_ci_requires_matching_sha_branch_and_push_event(self):
        valid = {
            "id": 1,
            "head_sha": NEW,
            "head_branch": "dev",
            "event": "push",
            "status": "completed",
            "conclusion": "success",
        }
        for changes in (
            {"head_sha": OLD},
            {"head_branch": "release"},
            {"event": "pull_request"},
            {"status": "in_progress"},
            {"conclusion": "failure"},
        ):
            with self.subTest(changes=changes):
                self.assertFalse(
                    module.ci_passed(config(), NEW, lambda *args: {"workflow_runs": [valid | changes]})
                )
        self.assertTrue(module.ci_passed(config(), NEW, lambda *args: {"workflow_runs": [valid]}))

    def test_newer_failed_or_running_ci_does_not_reuse_older_success(self):
        old = {
            "id": 1,
            "head_sha": NEW,
            "head_branch": "dev",
            "event": "push",
            "status": "completed",
            "conclusion": "success",
        }
        for latest in (
            old | {"id": 2, "conclusion": "failure"},
            old | {"run_attempt": 2, "status": "queued", "conclusion": None},
        ):
            self.assertFalse(module.ci_passed(config(), NEW, lambda *args: {"workflow_runs": [old, latest]}))

    def test_ci_error_does_not_expose_token_or_deploy(self):
        def fail(*args):
            raise OSError("secret-token")

        with self.assertRaises(module.UpdateError) as result:
            module.ci_passed(config(), NEW, fail)
        self.assertNotIn("secret-token", str(result.exception))

    def test_ci_pending_keeps_existing_service_and_checkout(self):
        task = FakeUpdater()
        with patch.object(module, "ci_passed", return_value=False):
            task.update()
        self.assertEqual(task.head, OLD)
        self.assertFalse(any(call[0] == "systemctl" for call in task.calls))

    def test_success_uses_exact_sha_and_records_only_after_health(self):
        task = FakeUpdater()
        with patch.object(module, "ci_passed", return_value=True) as gate:
            task.update()
        gate.assert_called_once_with(task.c, NEW)
        self.assertIn(("git", "-c", "core.hooksPath=/dev/null", "merge", "--ff-only", NEW), task.calls)
        self.assertLess(
            task.calls.index(("systemctl", "stop", module.APP)),
            task.calls.index(("git", "-c", "core.hooksPath=/dev/null", "merge", "--ff-only", NEW)),
        )
        self.assertLess(task.calls.index(("health",)), task.calls.index(("systemctl", "enable", module.APP)))
        self.assertEqual(task.saved["deployed_sha"], NEW)
        self.assertEqual(task.saved["status"], "success")

    def test_failed_dependency_pauses_same_sha_and_explicit_retry_recovers(self):
        task = FakeUpdater()
        task.fail_dependency = True
        with patch.object(module, "ci_passed", return_value=True):
            with self.assertRaises(module.UpdateError):
                task.update()
            self.assertEqual(task.saved["deployed_sha"], OLD)
            self.assertEqual(task.saved["status"], "failed")
            self.assertNotIn(("systemctl", "enable", module.APP), task.calls)
            task.calls.clear()
            task.update()
            self.assertFalse(any(call[0] == "systemctl" for call in task.calls))
            task.fail_dependency = False
            task.update(retry=True)
            self.assertEqual(task.saved["deployed_sha"], NEW)

    def test_web_only_change_publishes_the_checked_commit_without_restarting_backend(self):
        task = FakeUpdater()
        task.c["publish_web"] = True
        task.changes = "frontend/web/app.mjs\n"
        with patch.object(module, "ci_passed", return_value=True):
            task.update()
        self.assertFalse(any(call[0] == "systemctl" for call in task.calls))
        publication = (str(task.python), str(task.repo / "backend/deploy/native/publish-web.py"), str(task.repo), NEW)
        self.assertLess(task.calls.index(("health",)), task.calls.index(publication))
        self.assertEqual(task.saved["web_sha"], NEW)

    def test_enabling_web_on_already_deployed_sha_publishes_without_a_new_push(self):
        task = FakeUpdater()
        task.c["publish_web"] = True
        task.remote = OLD
        task.changes = ""
        with patch.object(module, "ci_passed", return_value=True):
            task.update()
        self.assertFalse(any(call[0] == "systemctl" for call in task.calls))
        self.assertEqual(task.saved["web_sha"], OLD)

    def test_web_publish_failure_leaves_a_healthy_backend_running_and_retry_does_not_restart_it(self):
        task = FakeUpdater()
        task.c["publish_web"] = True
        task.changes = "backend/radar_backend/api.py\nfrontend/web/app.mjs\n"
        original = task.run

        def fail_web(args, **kwargs):
            if any(str(arg).endswith("publish-web.py") for arg in args):
                raise module.UpdateError("web failed")
            return original(args, **kwargs)

        with patch.object(module, "ci_passed", return_value=True):
            with patch.object(task, "run", side_effect=fail_web), self.assertRaisesRegex(module.UpdateError, "web failed"):
                task.update()
            self.assertEqual(task.calls.count(("systemctl", "stop", module.APP)), 1)
            self.assertEqual(task.saved["backend_sha"], NEW)
            task.calls.clear()
            task.update(retry=True)
        self.assertFalse(any(call[0] == "systemctl" for call in task.calls))
        self.assertEqual(task.saved["web_sha"], NEW)

    def test_failed_health_stops_service_and_keeps_previous_success(self):
        task = FakeUpdater()
        task.fail_health = True
        with patch.object(module, "ci_passed", return_value=True):
            with self.assertRaises(module.UpdateError):
                task.update()
        self.assertEqual(task.calls[-1], ("systemctl", "stop", module.APP))
        self.assertEqual(task.saved["deployed_sha"], OLD)

    def test_divergence_and_remote_secret_paths_fail_before_stopping(self):
        for divergent, changes in ((True, ""), (False, "backend/.env"), (False, "backend/.venv/bin/python")):
            task = FakeUpdater()
            task.diverged, task.changes = divergent, changes
            with self.assertRaises(module.UpdateError):
                task.update()
            self.assertFalse(any(call[0] == "systemctl" for call in task.calls))

    def test_same_successful_sha_does_not_redeploy(self):
        task = FakeUpdater()
        task.remote = OLD
        task.update()
        self.assertFalse(any(call[0] == "systemctl" for call in task.calls))

    def test_env_example_changes_are_allowed(self):
        task = FakeUpdater()
        task.changes = "backend/.env.example\n"
        with patch.object(module, "ci_passed", return_value=True):
            task.update()
        self.assertEqual(task.saved["deployed_sha"], NEW)

    def test_repository_commands_drop_privileges_and_hide_output(self):
        task = module.Updater(config())
        with patch.object(
            module.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "secret")
        ) as run:
            with self.assertRaises(module.UpdateError) as result:
                task.git("fetch", "origin")
        args, kwargs = run.call_args
        self.assertEqual(args[0][:4], ["runuser", "-u", "radar", "--"])
        self.assertNotIn("shell", kwargs)
        self.assertNotIn("secret", str(result.exception))

    def test_units_keep_app_unprivileged_and_controller_outside_checkout(self):
        rendered = module.units(config())
        self.assertIn("User=radar", rendered["bioradar-dev.service"])
        self.assertIn("start-linux.sh", rendered["bioradar-dev.service"])
        self.assertIn("/usr/local/lib/bioradar-dev-update", rendered["bioradar-dev-update.service"])
        self.assertIn("OnUnitInactiveSec=60", rendered["bioradar-dev-update.timer"])

    def test_real_git_fast_forward_preserves_untracked_environment(self):
        self.exercise_real_git(diverge=False)

    def test_real_git_divergence_keeps_existing_checkout(self):
        self.exercise_real_git(diverge=True)

    def exercise_real_git(self, diverge):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, work, remote = (root / name for name in ("source", "work", "remote.git"))

            def git(path, *args):
                return subprocess.run(
                    ["git", "-C", str(path), *args], check=True, text=True, capture_output=True
                )

            source.mkdir()
            remote.mkdir()
            git(remote, "init", "--bare")
            git(source, "init", "--initial-branch=dev")
            git(source, "config", "user.name", "test")
            git(source, "config", "user.email", "test@example.invalid")
            (source / ".gitignore").write_text("backend/.env\n", "utf-8")
            (source / "file.txt").write_text("first", "utf-8")
            git(source, "add", ".")
            git(source, "commit", "-m", "initial")
            git(source, "remote", "add", "origin", str(remote))
            git(source, "push", "origin", "dev")
            git(root, "clone", "--branch", "dev", str(remote), str(work))
            (work / "backend").mkdir()
            env = work / "backend/.env"
            env.write_text("SERVER_ONLY=test-value", "utf-8")
            previous = git(work, "rev-parse", "HEAD").stdout.strip()
            (source / "file.txt").write_text("second", "utf-8")
            git(source, "commit", "-am", "update")
            git(source, "push", "origin", "dev")
            latest = git(source, "rev-parse", "HEAD").stdout.strip()
            if diverge:
                git(work, "config", "user.name", "test")
                git(work, "config", "user.email", "test@example.invalid")
                (work / "local.txt").write_text("local change", "utf-8")
                git(work, "add", "local.txt")
                git(work, "commit", "-m", "local commit")
                previous = git(work, "rev-parse", "HEAD").stdout.strip()
            task = FakeUpdater()
            task.saved["deployed_sha"] = previous

            def actual_git(*args, check=True):
                return subprocess.run(
                    ["git", "-C", str(work), *args], check=check, text=True, capture_output=True
                )

            task.git = actual_git
            with patch.object(module, "ci_passed", return_value=True):
                if diverge:
                    with self.assertRaises(module.UpdateError):
                        task.update()
                    self.assertEqual(git(work, "rev-parse", "HEAD").stdout.strip(), previous)
                    self.assertFalse(any(call[0] == "systemctl" for call in task.calls))
                else:
                    task.update()
                    self.assertEqual(git(work, "rev-parse", "HEAD").stdout.strip(), latest)
                    self.assertEqual(task.saved["deployed_sha"], latest)
            self.assertEqual(env.read_text("utf-8"), "SERVER_ONLY=test-value")


if __name__ == "__main__":
    unittest.main()
