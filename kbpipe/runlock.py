"""One kbpipe run at a time. `<runs_dir>/kbpipe.lock` holds {pid, label, cmd, started}.

Re-entrant for the same process: `kbpipe update` calls `pipeline.run` inside a stage, and both take the lock. A lock whose
process is gone is replaced (a line says so). The control panel reads it with `current()`."""
import json
import os
import time

from . import kb

def path(cfg):
    return os.path.join(cfg["runs_dir"], "kbpipe.lock")


def _read(p):
    try:
        with open(p) as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("pid"), int) else None
    except (OSError, ValueError):
        return None


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _write(p, data):
    tmp = "%s.%d.tmp" % (p, os.getpid())
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, p)


def current(cfg):
    """The lock dict if its process is alive, else None."""
    d = _read(path(cfg))
    return d if d and alive(d["pid"]) else None


def acquire(cfg, label, cmd, echo=None):
    """Take the lock. Returns True if THIS call created it (only then may the caller `release`), False if this process already held it.
    Created atomically: a temp file is hard-linked to the lock path, which fails if the lock exists, so two processes starting
    together cannot both win. A lock left by a dead process is removed and the link retried once."""
    p = path(cfg)
    os.makedirs(cfg["runs_dir"], exist_ok=True)
    mine = {"pid": os.getpid(), "label": label, "cmd": cmd, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    tmp = "%s.%d.new" % (p, os.getpid())
    with open(tmp, "w") as f:
        json.dump(mine, f)
    try:
        for attempt in (1, 2):
            try:
                os.link(tmp, p)
                return True
            except FileExistsError:
                pass
            d = _read(p)
            if d and d["pid"] == os.getpid():
                return False
            if d and alive(d["pid"]):
                raise kb.Stop("another kbpipe run is going: %s (pid %d, since %s)" % (d.get("label"), d["pid"], d.get("started")))
            if attempt == 2:
                raise kb.Stop("could not take the kbpipe lock (%s); try again" % p)
            if echo:
                echo("replacing a stale lock left by %s (pid %s, no longer running)" % ((d or {}).get("label", "unknown"), (d or {}).get("pid", "?")))
            # Move the stale lock aside under a unique name (atomic; only one process can move a given file), then check that
            # what was moved is still the dead lock. If another process took the lock in between, put its live lock back.
            aside = "%s.stale.%d.%d" % (p, os.getpid(), int(time.time() * 1e6))
            try:
                os.rename(p, aside)
            except FileNotFoundError:
                continue
            moved = _read(aside)
            if moved and moved.get("pid") != (d or {}).get("pid") and alive(moved["pid"]):
                try:
                    os.link(aside, p)
                except FileExistsError:
                    pass
                os.remove(aside)
                raise kb.Stop("another kbpipe run is going: %s (pid %d, since %s)" % (moved.get("label"), moved["pid"], moved.get("started")))
            os.remove(aside)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def set_label(cfg, label):
    """Rename our own lock (the update folder's name is known only after the lock is taken)."""
    p = path(cfg)
    d = _read(p)
    if d and d["pid"] == os.getpid() and d.get("label") != label:
        _write(p, dict(d, label=label))


def release(cfg):
    """Remove the lock if it is ours. Call it only when `acquire` returned True (the outermost holder)."""
    p = path(cfg)
    d = _read(p)
    if not d or d["pid"] != os.getpid():
        return
    try:
        os.remove(p)
    except OSError:
        pass
