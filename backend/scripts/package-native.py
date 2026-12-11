"""Build native deployment archives from an explicit allowlist, never local secrets."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILES = ("policy.toml", "skills.json", "presets.json", "dashboard.json")
DEPLOY_FILES = (
    "CAPACITY.md",
    "capacity.env.example",
    "auto-deploy.py",
    "auto-deploy.toml.example",
    "AUTO_DEPLOY.md",
    "RESEARCH_BUDGETS.md",
    "deploy.toml.example",
    "install.sh",
    "install.py",
    "server.env.example",
    "resources.conf.example",
    "bioradar-api.service",
    "bioradar-worker.service",
    "README.md",
)


def package(destination=None):
    destination = Path(destination) if destination else ROOT.parent / "dist"
    destination.mkdir(parents=True, exist_ok=True)
    code = destination / "BioRadar-backend-native.zip"
    config = destination / "BioRadar-backend-config.zip"
    with ZipFile(code, "w", ZIP_DEFLATED) as archive:
        for directory, extensions in (
            ("radar_backend", {".py"}),
            ("migrations", {".py"}),
            ("admin", {".html", ".js", ".css", ".svg"}),
        ):
            for path in sorted((ROOT / directory).rglob("*")):
                if path.is_file() and path.suffix in extensions and "__pycache__" not in path.parts:
                    archive.write(path, "backend/" + path.relative_to(ROOT).as_posix())
        for directory, names in (
            ("config", (*CONFIG_FILES, "upstream-card-v1.3.json")), ("deploy/native", DEPLOY_FILES)
        ):
            for name in names:
                archive.write(ROOT / directory / name, "backend/" + directory + "/" + name)
        for name in (
            "radar_backend/data/sensitive-lexicon.zip",
            "pyproject.toml",
            "requirements.runtime.lock",
            "alembic.ini",
            "README.md",
            "scripts/backfill-reader-metadata.py",
            "scripts/start-linux.sh",
        ):
            archive.write(ROOT / name, "backend/" + name)
    with ZipFile(config, "w", ZIP_DEFLATED) as archive:
        for name in DEPLOY_FILES:
            if name in {"install.py", "install.sh", "auto-deploy.py"}:
                continue
            archive.write(ROOT / "deploy/native" / name, name)
        for name in CONFIG_FILES:
            archive.write(ROOT / "config" / name, "config/" + name)
    return code, config


if __name__ == "__main__":
    for path in package():
        print(path)
