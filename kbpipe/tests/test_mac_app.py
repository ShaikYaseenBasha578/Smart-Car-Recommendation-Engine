"""CarRec Pipeline.app: make_app.sh builds the bundle, launcher.sh opens or starts the panel.
Fake commands and fake servers on free ports only; never port 8765, never a real kbpipe."""
import http.server
import os
import plistlib
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
MAC = REPO / "kbpipe" / "mac"
MARKER = "<title>CarRec data pipeline</title>"

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS app launcher")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Serve:
    """In-process HTTP server answering every GET with a body."""

    def __init__(self, body):
        outer = body

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                data = outer.encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


FAKE_KBPIPE = """#!%(py)s
import http.server, os, sys
open(os.environ["FAKE_PID_FILE"], "w").write(str(os.getpid()))
open(os.environ["FAKE_ARGS_FILE"], "w").write(" ".join(sys.argv[1:]))
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        d = b"<html><head>%(marker)s</head></html>"
        self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
print("kbpipe panel: http://127.0.0.1:%%d/   (Ctrl-C)" %% srv.server_address[1], flush=True)
srv.serve_forever()
"""


@pytest.fixture
def env_(tmp_path):
    root = tmp_path / "repo with space"
    (root / "bin").mkdir(parents=True)
    openf = tmp_path / "open.sh"
    openf.write_text('#!/bin/bash\necho "$@" >> "%s"\n' % (tmp_path / "opened.txt"))
    alertf = tmp_path / "alert.sh"
    alertf.write_text('#!/bin/bash\necho "$@" >> "%s"\n' % (tmp_path / "alerted.txt"))
    for f in (openf, alertf):
        f.chmod(0o755)
    env = dict(os.environ)
    env.update({
        "KBPIPE_APP_TEST": "1", "KBPIPE_DETACH": "nohup", "KBPIPE_ROOT": str(root), "KBPIPE_PORT": str(free_port()),
        "KBPIPE_LOG": str(tmp_path / "logs" / "panel.log"), "KBPIPE_OPEN": str(openf),
        "KBPIPE_ALERT": str(alertf), "KBPIPE_WAIT": "6",
        "FAKE_PID_FILE": str(tmp_path / "fake.pid"), "FAKE_ARGS_FILE": str(tmp_path / "fake.args"),
    })
    return types.SimpleNamespace(root=root, env=env, tmp=tmp_path)


def install_fake_kbpipe(ctx, body=None):
    f = ctx.root / "bin" / "kbpipe"
    f.write_text(body or FAKE_KBPIPE % {"py": sys.executable, "marker": MARKER})
    f.chmod(0o755)


def run_launcher(ctx, timeout=30):
    return subprocess.run(["/bin/bash", str(MAC / "launcher.sh")], env=ctx.env, capture_output=True, text=True, timeout=timeout)


def opened(ctx):
    p = ctx.tmp / "opened.txt"
    return p.read_text().split() if p.exists() else []


def reap(ctx):
    p = ctx.tmp / "fake.pid"
    if p.exists():
        try:
            os.kill(int(p.read_text()), signal.SIGTERM)
        except (ProcessLookupError, ValueError):
            pass


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


# ------------------------------------------------------------------ make_app.sh
def fake_repo(tmp_path, name="my repo"):
    repo = tmp_path / name
    (repo / "kbpipe" / "mac").mkdir(parents=True)
    (repo / "bin").mkdir()
    for n in ("make_app.sh", "launcher.sh"):
        shutil.copy(MAC / n, repo / "kbpipe" / "mac" / n)
    (repo / "kbpipe" / "panel_page").mkdir()
    shutil.copytree(REPO / "kbpipe" / "panel_page" / "icons", repo / "kbpipe" / "panel_page" / "icons")
    for n in ("__init__.py", "config.py", "runlock.py", "kb.py"):
        shutil.copy(REPO / "kbpipe" / n, repo / "kbpipe" / n)
    (repo / "bin" / "kbpipe").write_text("#!/bin/bash\n")
    (repo / "bin" / "kbpipe").chmod(0o755)
    return repo


def baked_root(exe):
    out = subprocess.run(["/bin/bash", "-c", 'eval "$(grep "^KBPIPE_ROOT=" "$1")"; printf %s "$KBPIPE_ROOT"', "x", str(exe)],
                         capture_output=True, text=True)
    return out.stdout


def test_make_app_builds_bundle(tmp_path):
    repo = fake_repo(tmp_path)
    dest = tmp_path / "dest"
    r = subprocess.run([str(repo / "kbpipe/mac/make_app.sh"), "--dest", str(dest), "--agents-dir", str(tmp_path / "agents"), "--no-register"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    app = dest / "CarRec Pipeline.app"
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert info["CFBundleName"] == info["CFBundleDisplayName"] == "CarRec Pipeline"
    assert info["CFBundleIdentifier"] == "com.carrec.kbpipe-panel"
    assert info["CFBundleExecutable"] == "CarRec Pipeline"
    assert info["CFBundleIconFile"] == "AppIcon"
    assert info["CFBundlePackageType"] == "APPL"
    assert info["LSMinimumSystemVersion"] == "11.0"
    assert info["NSHighResolutionCapable"] is True
    exe = app / "Contents/MacOS/CarRec Pipeline"
    assert os.access(exe, os.X_OK)
    text = exe.read_text()
    assert baked_root(exe) == str(repo.resolve())
    assert "__KBPIPE_ROOT_PLACEHOLDER__" not in text
    assert subprocess.run(["bash", "-n", str(exe)]).returncode == 0
    icns = app / "Contents/Resources/AppIcon.icns"
    assert icns.exists() or "Warning: could not build the icon" in r.stderr
    assert "Keep in Dock" in r.stdout
    plist = plistlib.loads((tmp_path / "agents" / "com.carrec.kbpipe-panel.plist").read_bytes())
    assert plist["Label"] == "com.carrec.kbpipe-panel"
    assert plist["ProgramArguments"] == [str(repo.resolve() / "bin" / "kbpipe"), "panel", "--no-open", "--port", "8765"]
    assert plist["WorkingDirectory"] == str(repo.resolve())
    assert plist["RunAtLoad"] is False and plist["KeepAlive"] is False and plist["AbandonProcessGroup"] is True
    assert plist["EnvironmentVariables"]["PYTHONUNBUFFERED"] == "1"
    assert plist["StandardInPath"] == "/dev/null"
    log = str(Path.home() / "Library/Logs/kbpipe-panel.log")
    assert plist["StandardOutPath"] == plist["StandardErrorPath"] == log
    assert subprocess.run(["plutil", "-lint", str(tmp_path / "agents" / "com.carrec.kbpipe-panel.plist")], capture_output=True).returncode == 0


def test_rebuild_idempotent_and_remove(tmp_path):
    repo = fake_repo(tmp_path)
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "sibling.txt").write_text("keep")
    cmd = [str(repo / "kbpipe/mac/make_app.sh"), "--dest", str(dest), "--agents-dir", str(tmp_path / "agents"), "--no-register"]
    for _ in range(2):
        assert subprocess.run(cmd, capture_output=True, text=True, timeout=120).returncode == 0
    assert (dest / "CarRec Pipeline.app").is_dir()
    assert not (dest / ".CarRec Pipeline.app.tmp").exists()
    r = subprocess.run(cmd + ["--remove"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "Removed" in r.stdout
    assert not (dest / "CarRec Pipeline.app").exists()
    assert not (tmp_path / "agents" / "com.carrec.kbpipe-panel.plist").exists()
    assert (dest / "sibling.txt").read_text() == "keep"
    assert (tmp_path / "agents").is_dir()


# ------------------------------------------------------------------ launcher.sh
def test_reuses_running_panel(env_):
    install_fake_kbpipe(env_)
    srv = Serve("<html><head>%s</head></html>" % MARKER)
    env_.env["KBPIPE_PORT"] = str(srv.port)
    try:
        r = run_launcher(env_)
    finally:
        srv.stop()
    assert r.returncode == 0, r.stderr
    assert opened(env_) == ["http://127.0.0.1:%d/" % srv.port]
    assert not (env_.tmp / "fake.pid").exists()


def test_starts_panel_on_fallback_port(env_):
    install_fake_kbpipe(env_)
    try:
        r = run_launcher(env_)
        assert r.returncode == 0, r.stderr
        urls = opened(env_)
        assert len(urls) == 1 and urls[0].startswith("http://127.0.0.1:")
        assert urls[0] != "http://127.0.0.1:%s/" % env_.env["KBPIPE_PORT"]
        assert "panel --no-open --port %s" % env_.env["KBPIPE_PORT"] == (env_.tmp / "fake.args").read_text()
        pid = int((env_.tmp / "fake.pid").read_text())
        time.sleep(0.3)
        assert pid_alive(pid)  # outlives the launcher
        assert "--- started" in Path(env_.env["KBPIPE_LOG"]).read_text()
    finally:
        reap(env_)


def test_other_server_is_not_the_panel(env_):
    install_fake_kbpipe(env_)
    srv = Serve("<html><head><title>Something else</title></head></html>")
    env_.env["KBPIPE_PORT"] = str(srv.port)
    try:
        r = run_launcher(env_)
    finally:
        srv.stop()
        reap(env_)
    assert r.returncode == 0, r.stderr
    assert (env_.tmp / "fake.pid").exists()  # a panel was started instead
    assert opened(env_) and opened(env_)[0] != "http://127.0.0.1:%d/" % srv.port


def test_missing_root_alerts(env_):
    r = run_launcher(env_)  # no bin/kbpipe installed
    assert r.returncode == 1
    assert "was not found at" in (env_.tmp / "alerted.txt").read_text()
    assert opened(env_) == []
    assert not (env_.tmp / "fake.pid").exists()
    assert not Path(env_.env["KBPIPE_LOG"]).exists()


def test_panel_that_exits_alerts_with_log_path(env_):
    install_fake_kbpipe(env_, "#!/bin/bash\necho 'boom: port problem'\nexit 3\n")
    env_.env["KBPIPE_WAIT"] = "8"
    t0 = time.time()
    r = run_launcher(env_)
    assert r.returncode == 1
    assert time.time() - t0 < 8
    alert = (env_.tmp / "alerted.txt").read_text()
    assert "did not start" in alert and env_.env["KBPIPE_LOG"] in alert and "boom: port problem" in alert
    assert opened(env_) == []


def test_address_from_log_is_reused(env_):
    install_fake_kbpipe(env_)
    srv = Serve("<html><head>%s</head></html>" % MARKER)
    log = Path(env_.env["KBPIPE_LOG"])
    log.parent.mkdir(parents=True)
    log.write_text("--- started old ---\nkbpipe panel: http://127.0.0.1:%d/   (Ctrl-C)\n" % srv.port)
    try:
        r = run_launcher(env_)
    finally:
        srv.stop()
    assert r.returncode == 0, r.stderr
    assert opened(env_) == ["http://127.0.0.1:%d/" % srv.port]
    assert not (env_.tmp / "fake.pid").exists()


def build_args(repo, tmp_path, *extra):
    return [str(repo / "kbpipe/mac/make_app.sh"), "--dest", str(tmp_path / "dest"), "--agents-dir", str(tmp_path / "agents"),
            "--no-register", *extra]


def test_apostrophe_and_space_in_root(tmp_path):
    repo = fake_repo(tmp_path, "it's a $repo")
    r = subprocess.run(build_args(repo, tmp_path), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    exe = tmp_path / "dest" / "CarRec Pipeline.app/Contents/MacOS/CarRec Pipeline"
    assert baked_root(exe) == str(repo.resolve())
    assert subprocess.run(["bash", "-n", str(exe)]).returncode == 0


def test_run_lock_blocks_remove_and_registration(tmp_path):
    repo = fake_repo(tmp_path)
    assert subprocess.run(build_args(repo, tmp_path), capture_output=True, timeout=120).returncode == 0
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "kbpipe.lock").write_text('{"pid": %d, "label": "test"}' % os.getpid())  # this process is alive
    env = dict(os.environ, KBPIPE_RUNS_DIR=str(runs))
    r = subprocess.run(build_args(repo, tmp_path, "--remove"), capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 1 and "A kbpipe run is in progress" in r.stderr
    assert (tmp_path / "dest" / "CarRec Pipeline.app").is_dir()
    assert (tmp_path / "agents" / "com.carrec.kbpipe-panel.plist").exists()
    r = subprocess.run(build_args(repo, tmp_path), capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0 and "A kbpipe run is in progress; run make_app.sh again after it ends." in r.stdout
    # a stale lock (dead pid) does not block
    (runs / "kbpipe.lock").write_text('{"pid": 2147480000, "label": "dead"}')
    r = subprocess.run(build_args(repo, tmp_path, "--remove"), capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0
    assert not (tmp_path / "dest" / "CarRec Pipeline.app").exists()


def fake_launchctl(ctx, print_out, print_rc=0, kick_rc=0):
    f = ctx.tmp / "launchctl.sh"
    f.write_text("#!/bin/bash\necho \"$@\" >> \"%s\"\ncase \"$1\" in\n print) printf '%%s\\n' '%s'; exit %d;;\n kickstart) exit %d;;\nesac\n"
                 % (ctx.tmp / "lctl.txt", print_out, print_rc, kick_rc))
    f.chmod(0o755)
    ctx.env["KBPIPE_DETACH"] = "launchd"
    ctx.env["KBPIPE_LAUNCHCTL"] = str(f)


def lctl_calls(ctx):
    p = ctx.tmp / "lctl.txt"
    return p.read_text().splitlines() if p.exists() else []


def test_launchd_not_registered_alerts(env_):
    install_fake_kbpipe(env_)
    fake_launchctl(env_, "", print_rc=113)
    r = run_launcher(env_)
    assert r.returncode == 1
    assert "not registered with macOS" in (env_.tmp / "alerted.txt").read_text()
    assert not [c for c in lctl_calls(env_) if c.startswith("kickstart")]


def test_launchd_kickstart_without_k(env_):
    install_fake_kbpipe(env_)
    fake_launchctl(env_, "state = waiting")
    env_.env["KBPIPE_WAIT"] = "1"
    r = run_launcher(env_)  # the fake kickstart starts nothing, so it times out and alerts
    assert r.returncode == 1
    kicks = [c for c in lctl_calls(env_) if c.startswith("kickstart")]
    assert len(kicks) == 1 and " -k" not in kicks[0]


def test_running_but_slow_waits_then_opens(env_):
    install_fake_kbpipe(env_)
    fake_launchctl(env_, "state = running")
    srv = Serve("<html><head>%s</head></html>" % MARKER)
    log = Path(env_.env["KBPIPE_LOG"])
    log.parent.mkdir(parents=True)
    log.write_text("--- started earlier ---\n")

    def later():
        time.sleep(1.0)
        with open(log, "a") as f:
            f.write("kbpipe panel: http://127.0.0.1:%d/   (Ctrl-C)\n" % srv.port)

    t = threading.Thread(target=later)
    t.start()
    try:
        r = run_launcher(env_)
    finally:
        t.join()
        srv.stop()
    assert r.returncode == 0, r.stderr
    assert opened(env_) == ["http://127.0.0.1:%d/" % srv.port]
    assert not [c for c in lctl_calls(env_) if c.startswith("kickstart")]


def test_running_but_silent_alerts_after_wait(env_):
    install_fake_kbpipe(env_)
    fake_launchctl(env_, "state = running")
    env_.env["KBPIPE_WAIT"] = "1"
    t0 = time.time()
    r = run_launcher(env_)
    assert r.returncode == 1 and time.time() - t0 < 6
    assert "running but does not answer" in (env_.tmp / "alerted.txt").read_text()
    assert not [c for c in lctl_calls(env_) if c.startswith("kickstart")]


def test_no_kickstart_k_and_tests_never_run_launchctl():
    assert "kickstart -k" not in (MAC / "launcher.sh").read_text()
    me = Path(__file__).read_text()
    calls = [l for l in me.splitlines() if l.lstrip().startswith(("r = subprocess.run([str(repo", "cmd = [str(repo"))]
    assert len(calls) == 2 and all("--no-register" in l and "--agents-dir" in l for l in calls)
    assert not [l for l in me.splitlines() if l.lstrip().startswith("subprocess.") and "launch" + "ctl" in l]
