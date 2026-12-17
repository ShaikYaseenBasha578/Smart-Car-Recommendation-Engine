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


# ---- the request itself (requestSearch): fetch mock + timers we control, no real waiting
REQUEST_HARNESS = """
const vm = require('vm'), fs = require('fs');
const scenario = process.argv.at(-2);
const timers = []; let now = 0, calls = 0, id = 0;
const fakeSetTimeout = (fn, ms) => { timers.push({ id: ++id, at: now + ms, fn }); return id; };
const fetchMock = (url, init) => {
  calls++;
  const steps = SCENARIOS[scenario], step = steps[Math.min(calls, steps.length) - 1];
  if (step === 'hang') return new Promise((_, rej) => init.signal.addEventListener('abort', () => rej(new TypeError('aborted'))));
  if (step === 'slow503') return new Promise(res => fakeSetTimeout(() => res({ ok: false, status: 503, json: () => Promise.resolve({}) }), 73500));
  if (step === 'typeerror') return Promise.reject(new TypeError('Failed to fetch'));
  const [status, body] = step;
  return Promise.resolve({ ok: status < 400, status, json: () => body === null ? Promise.reject(new SyntaxError('x')) : Promise.resolve(body) });
};
const SCENARIOS = {
  retry_ok: [[503, {}], [200, {a: 1}]], waking_twice: [[503, {}], [502, {}]], hang: ['hang'],
  nonjson: [[200, null], [200, {a: 1}]], offline: ['typeerror'], wait_abort: ['slow503', [200, {a: 1}]],
};
const ctx = vm.createContext({
  console, URL, AbortController, fetch: fetchMock, location: { origin: 'http://x', pathname: '/recommend', search: '' },
  navigator: { onLine: scenario !== 'offline' },
  setTimeout: fakeSetTimeout,
  clearTimeout: (i) => { const k = timers.findIndex(t => t.id === i); if (k >= 0) timers.splice(k, 1); },
});
vm.runInContext(fs.readFileSync(process.argv.at(-1), 'utf8'), ctx);
const tick = () => new Promise(r => setImmediate(r));
async function advance(ms) {   // run due timers in order, letting promises settle between them
  const end = now + ms;
  for (;;) {
    await tick(); await tick();
    const next = timers.filter(t => t.at <= end).sort((a, b) => a.at - b.at)[0];
    if (!next) break;
    timers.splice(timers.indexOf(next), 1); now = next.at; next.fn();
  }
  now = end; await tick();
}
(async () => {
  const p = vm.runInContext('requestSearch("q", [])', ctx);
  let out; p.then(o => { out = o; });
  await advance(100000);
  process.stdout.write(JSON.stringify({ out, calls }));
})();
"""


def run_request(scenario):
    out = subprocess.run(["node", "-e", REQUEST_HARNESS, scenario, str(ROOT / "static" / "script.js")], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_request_503_then_200_retries_once_and_succeeds():
    assert run_request("retry_ok") == {"out": {"data": {"a": 1}}, "calls": 2}


@needs_node
def test_request_503_twice_is_waking_after_exactly_two_calls():
    assert run_request("waking_twice") == {"out": {"kind": "waking"}, "calls": 2}


@needs_node
def test_request_that_never_answers_times_out_at_75_s():
    assert run_request("hang") == {"out": {"kind": "timeout"}, "calls": 1}


@needs_node
def test_budget_expiring_during_the_3_s_wait_is_timeout_with_no_second_fetch():
    # the first answer (503) arrives at 73.5 s; the 75 s budget fires inside the 3 s wait
    assert run_request("wait_abort") == {"out": {"kind": "timeout"}, "calls": 1}


@needs_node
def test_non_json_200_is_waking_and_retried():
    assert run_request("nonjson") == {"out": {"data": {"a": 1}}, "calls": 2}


@needs_node
def test_offline_fetch_error_is_offline_with_no_retry():
    assert run_request("offline") == {"out": {"kind": "offline"}, "calls": 1}
