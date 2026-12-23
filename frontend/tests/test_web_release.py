"""Validate the production allowlist against the working tree without a Git commit."""
import re
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "frontend/web"


class WebRelease(unittest.TestCase):
    def test_static_dependency_closure(self):
        assets = runpy.run_path(str(ROOT / "backend/deploy/native/publish-web.py"))["assets"]
        # Supply an in-memory git ls-tree listing, leaving the checkout and index untouched.
        tree = b"".join(
            b"100644 blob " + b"0" * 40 + b"\t" + path.relative_to(ROOT).as_posix().encode() + b"\0"
            for path in WEB.rglob("*") if path.is_file()
        )
        with patch.dict(assets.__globals__, git=Mock(side_effect=[b"commit", tree])):
            release = set(map(str, assets(ROOT, "a" * 40)))
        self.assertTrue({"framework.mjs", "vue-shell.mjs", "situation/view.mjs"} <= release)
        self.assertFalse(release.intersection({"daily-fixture.mjs", "mobile-fixtures.json", "about-flow.mjs"}))
        for name in release:
            if not name.endswith(".mjs"):
                continue
            source = (WEB / name).read_text(encoding="utf8")
            for module in re.findall(r"""(?:from\s+|import\s*\()\s*['"](\./[^'"?]+\.mjs)""", source):
                target = (Path(name).parent / module).as_posix()
                if target not in {"daily-fixture.mjs", "about-flow.mjs"}:
                    self.assertIn(target, release, f"missing import from {name}")
        bundle = (WEB / "framework.mjs").read_text(encoding="utf8")
        for name in ("vue", "pinia", "vue-router"):
            self.assertIn("/*! " + name + "\n", bundle)
