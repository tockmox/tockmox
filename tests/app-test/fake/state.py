# SPDX-License-Identifier: Apache-2.0
"""What the stand-in cluster and the stand-in website share: one JSON file, changed under a lock."""
import contextlib
import fcntl
import json
import os


@contextlib.contextmanager
def state():
    folder = os.environ["FAKE_STATE"]
    with open(os.path.join(folder, "lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = os.path.join(folder, "state.json")
        data = {"objects": [], "rows": {}, "store": {}, "users": {}, "let_in": [], "sessions": {}, "lsn": 100}
        if os.path.exists(path):
            with open(path) as fh:
                data = json.load(fh)
        yield data
        with open(path + ".new", "w") as fh:
            json.dump(data, fh)
        os.replace(path + ".new", path)
