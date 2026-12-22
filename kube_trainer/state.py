import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


def atomic_json(path, data):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False,
    ) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(data, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


class Store:
    def __init__(self, root=None):
        self.root = Path(root or os.environ.get("KUBE_TRAINER_HOME") or ".trainer").resolve()
        self.admin = self.root / "admin.kubeconfig"
        self.reader = self.root / "hint.kubeconfig"
        self.path = self.root / "state.json"
        self.lock = self.root / "lock"

    @contextmanager
    def access(self, *, write=False):
        if write:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            lock = self.lock.open("a+" if write else "r")
        except FileNotFoundError:
            if write:
                raise
            yield {"session": None, "history": []}
            return
        with lock:
            fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
            try:
                state = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                state = {"session": None, "history": []}
            yield state

    def save(self, state):
        atomic_json(self.path, state)
