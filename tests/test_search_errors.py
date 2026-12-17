"""Search failures: the app never leaks exception text from /predict or /used-cars, and the page shows one calm panel per failure kind.

The page half runs the real static/script.js in Node (vm), like tests/test_v3_frontend.py. Skipped there when node is missing.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
FIXED = "The search hit a problem on our side."


@pytest.fixture
def client():
    from app import app
    return app.test_client()


def test_predict_500_has_a_fixed_message(client, monkeypatch):
    import app as app_module

    def boom(**kwargs):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(app_module, "get_new_car_recommendations", boom)
    resp = client.post("/predict", json={"query": "family suv"})
    assert resp.status_code == 500
    assert resp.get_json() == {"error": FIXED}
    assert "secret detail" not in resp.get_data(as_text=True)


def test_predict_400_is_unchanged(client):
    resp = client.post("/predict", json={"query": ""})
    assert resp.status_code == 400 and resp.get_json() == {"error": "No query provided"}


def test_used_cars_500_has_a_fixed_message(client, monkeypatch):
    import app as app_module

    def boom(**kwargs):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(app_module, "ENABLE_USED_CARS", True)
    monkeypatch.setattr(app_module, "get_used_car_recommendations", boom, raising=False)
    resp = client.post("/used-cars", json={"query": "swift"})
    assert resp.status_code == 500
    assert resp.get_json() == {"error": FIXED}
    assert "secret detail" not in resp.get_data(as_text=True)


def run_js(expr):
    harness = """
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({ console, URL, location: { origin: 'http://x', pathname: '/recommend', search: '' } });
vm.runInContext(fs.readFileSync(process.argv.at(-1), 'utf8'), ctx);
process.stdout.write(JSON.stringify(vm.runInContext(process.argv.at(-2), ctx)));
"""
    out = subprocess.run(["node", "-e", harness, expr, str(ROOT / "static" / "script.js")], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
@pytest.mark.parametrize("args,kind", [
    ("{offline: true, status: undefined}", "offline"),
    ("{offline: true, aborted: true}", "offline"),
    ("{aborted: true}", "timeout"),
    ("{status: 502}", "waking"),
    ("{status: 503}", "waking"),
    ("{status: 504}", "waking"),
    ("{status: 200, json: false}", "waking"),
    ("{status: undefined}", "waking"),          # fetch TypeError while online: the cold start
    ("{status: 500, json: true}", "server"),
    ("{status: 400, json: true}", "server"),
])
def test_search_error_kind(args, kind):
    assert run_js(f"searchErrorKind({args})") == kind


COPY = {
    "offline": "You seem to be offline. Check your connection, then try again.",
    "waking": "The server is starting up. Try again in a few seconds.",
    "timeout": "This is taking longer than it should. Try again.",
    "server": "The search hit a problem on our side. Try again, or reword your search.",
}


@needs_node
@pytest.mark.parametrize("kind", list(COPY))
def test_search_error_panel(kind):
    html = run_js(f"searchErrorState('{kind}')")
    assert COPY[kind] in html
    assert 'role="alert"' in html
    assert 'type="button"' in html and "data-retry-search" in html and ">Try again</button>" in html
    assert "Something went wrong" not in html


@needs_node
def test_search_error_panel_never_renders_server_text():
    # an unknown kind falls back to the fixed server copy; nothing a server sends can reach the panel
    html = run_js("searchErrorState('<img src=x onerror=alert(1)>')")
    assert "<img" not in html and COPY["server"] in html
    # a non-ok answer drawn through renderResults ignores the payload's own error text
    drawn = run_js("(() => { const box = {innerHTML: ''}; renderResults(box, {error: 'secret detail <b>'}, false, ''); return box.innerHTML; })()")
    assert "secret detail" not in drawn and COPY["server"] in drawn and "data-retry-search" in drawn


@needs_node
def test_loading_stages_include_the_cold_start_sentence():
    stages = run_js("loadingStages('Checking 1 variants…')")
    assert [s[0] for s in stages] == [2000, 6000, 12000]
    assert stages[2][1] == "Still working. After a quiet spell the server can take up to a minute to wake up."
    assert stages[2][2] is True      # the 12 s stage also goes to the polite status line
    assert run_js("[SEARCH_TIMEOUT_MS, SEARCH_RETRY_WAIT_MS]") == [75000, 3000]
