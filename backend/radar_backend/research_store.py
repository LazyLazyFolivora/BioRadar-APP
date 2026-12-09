"""Private, durable task files. File names are hashes, never caller-supplied paths."""
import hashlib
import json
import os
from collections.abc import MutableMapping
from contextvars import ContextVar
from pathlib import Path
from uuid import uuid4

research_store = ContextVar("research_store", default=None)


def atomic_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            if os.name != "nt":
                os.chmod(temporary, 0o600)
            json.dump(value, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class TaskStore:
    def __init__(self, root, job_id, payload):
        identity = hashlib.sha256(json.dumps([job_id, payload], sort_keys=True, default=str).encode()).hexdigest()
        self.path = Path(root) / identity
        self.path.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(self.path, 0o700)

    def read(self, stage):
        path = self.path / (hashlib.sha256(stage.encode()).hexdigest() + ".json")
        if not path.exists():
            return None
        return json.loads(path.read_text("utf-8"))

    def write(self, stage, value):
        path = self.path / (hashlib.sha256(stage.encode()).hexdigest() + ".json")
        atomic_write(path, value)

    def materials(self):
        return FileMaterials(self.path / ("materials-" + uuid4().hex))


class FileMaterials(MutableMapping):
    def __init__(self, path):
        self.path = path
        self.index = {}

    def file(self, key):
        return self.path / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def __getitem__(self, key):
        if key not in self.index:
            raise KeyError(key)
        return json.loads(self.file(key).read_text("utf-8"))

    def __setitem__(self, key, value):
        atomic_write(self.file(key), value)
        self.index[key] = (value[0], len(value[1]))
        atomic_write(self.path / "index.json", self.index)

    def __delitem__(self, key):
        del self.index[key]
        self.file(key).unlink()

    def __iter__(self):
        return iter(self.index)

    def __len__(self):
        return len(self.index)

    def catalog(self):
        return [{"result_id": key, "label": label, "total_chars": length}
                for key, (label, length) in self.index.items()]
