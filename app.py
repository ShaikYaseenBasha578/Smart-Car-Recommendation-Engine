from flask import Flask, request, jsonify, render_template, Response, abort
from flask_cors import CORS

import pandas as pd
import numpy as np
import logging
import os
import pickle
import re
import traceback

from services.new_car_service import get_new_car_recommendations

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Used-car search needs selenium/bs4 + headless Chrome; off unless explicitly enabled.
ENABLE_USED_CARS = os.environ.get("ENABLE_USED_CARS", "0") == "1"

if ENABLE_USED_CARS:
    from services.used_car_service import get_used_car_recommendations


app = Flask(__name__)
CORS(app)

# gunicorn configures only its own loggers, and Python's fallback handler prints WARNING and above, so the INFO
# "rag_outcome" line would never reach the Render log. Only carrec.rag_explain gets a handler and INFO (its lines are
# codes and counts only); every other logger stays as it was.
_rag_log = logging.getLogger("carrec.rag_explain")
if not _rag_log.handlers:
    _rag_handler = logging.StreamHandler()
    _rag_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    _rag_log.addHandler(_rag_handler)
_rag_log.setLevel(logging.INFO)
_rag_log.propagate = False


@app.context_processor
def inject_feature_flags():
    return {"used_cars_enabled": ENABLE_USED_CARS}


# =========================
# Load Assets
# =========================

ASSETS_DIR = os.path.join(BASE_DIR, "car_recommendation_assets")

with open(os.path.join(ASSETS_DIR, "label_encoders.pkl"), "rb") as f:
    label_encoders = pickle.load(f)

with open(os.path.join(ASSETS_DIR, "categorical_mappings.pkl"), "rb") as f:
    categorical_mappings = pickle.load(f)

df = pd.read_csv(os.path.join(ASSETS_DIR, "processed_dataset.csv"))


# =========================
# Helper Functions
# =========================

def make_json_safe(value):
    """
    Converts NumPy/Pandas/Python values into valid JSON-safe values.
    Handles NaN and Infinity properly.
    """

    if isinstance(value, dict):
        return {k: make_json_safe(v) for k, v in value.items()}

    if isinstance(value, list):
        return [make_json_safe(v) for v in value]

    if isinstance(value, tuple):
        return [make_json_safe(v) for v in value]

    if isinstance(value, np.ndarray):
        return [make_json_safe(v) for v in value.tolist()]

    if isinstance(value, (np.integer, int)) and not isinstance(value, bool):
        return int(value)

    if isinstance(value, (np.floating, float)):
        if np.isnan(value) or np.isinf(value):
            return None
        return float(value)

    try:
        if pd.isna(value):
            return None
    except Exception:
        pass

    return value


# =========================
# Page Routes
# =========================

@app.route("/")
def index():
    from services.catalogue import get_catalogue
    return render_template("index.html", variant_count=f"{len(get_catalogue()):,}")


# "How it works" pages: four generated, self-contained HTML files in project_pages/ (refresh: scripts/sync_project_pages.py).
# Only these fixed names are served, so there is no path to traverse.
PROJECT_PAGES = {
    "": "index.html",
    "pipeline": "pipeline.html",
    "knowledge-base": "kb.html",
    "engine": "engine.html",
}


# the generated pages carry their own header; it is swapped at serve time for the app's shared one (templates/_project_header.html)
_PROJECT_HEADER = re.compile(r'<header class="site-header".*?</header>', re.S)


# browsers ask for /favicon.ico on their own (pages without a <link rel="icon">, direct visits); answer with the same SVG as the pages link to
@app.route("/favicon.ico")
def favicon():
    with open(os.path.join(BASE_DIR, "static", "favicon.svg"), "rb") as f:
        svg = f.read()
    return Response(svg, mimetype="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


_ICON_LINK = '<link rel="icon" type="image/svg+xml" href="/static/favicon.svg">'


@app.route("/project", defaults={"name": ""})
@app.route("/project/<name>")
def project_page(name):
    filename = PROJECT_PAGES.get(name)
    if filename is None:
        abort(404)
    with open(os.path.join(BASE_DIR, "project_pages", filename), "rb") as fh:
        body = fh.read()
    html = body.decode("utf-8")
    if _PROJECT_HEADER.search(html):
        header = render_template("_project_header.html", current=name)
        html = _PROJECT_HEADER.sub(lambda _m: header, html, count=1)
        if 'rel="icon"' not in html:   # the generated pages have their own <head>; add the icon at serve time like the header
            html = html.replace("</head>", _ICON_LINK + "</head>", 1)
        body = html.encode("utf-8")
    return Response(body, mimetype="text/html", headers={"Cache-Control": "public, max-age=300"})


@app.route("/recommend")
def recommend_page():
    from services.catalogue import get_catalogue
    # the loading skeleton says "Checking N variants…" with the same catalogue size the landing page shows
    from services.new_car_service import data_as_of
    meta = data_as_of()
    # the page keys its saved answers on this, so a catalogue update never shows a stale answer after Back
    return render_template("recommend.html", variant_count_raw=len(get_catalogue()),
                           catalogue_stamp=f"{meta['exported']}|{meta['kb_phase']}")


COMPARE_SORTS = {"best", "price", "mileage", "safety"}


def _stamp_date(data_as_of):
    """'14 Nov 2026', the same format as the results page's "Prices and specs updated" line."""
    from datetime import date
    try:
        d = date.fromisoformat(str(data_as_of["exported"]))
    except (KeyError, TypeError, ValueError):
        return str((data_as_of or {}).get("exported") or "")
    return f"{d.day} {d:%b} {d.year}"


@app.route("/compare")
def compare_page():
    from urllib.parse import urlencode
    from services.compare import get_compare, parse_ids

    ids = parse_ids(request.args.get("ids", ""))
    q = request.args.get("q", "")[:500]
    drop = request.args.get("drop", "")[:200]
    sort = request.args.get("sort", "")
    sort = sort if sort in COMPARE_SORTS and sort != "best" else ""
    diff = request.args.get("diff") == "1"
    data = get_compare(ids, app.root_path, diff=diff)
    cars = data["cars"]

    def search_args(**extra):
        args = {k: v for k, v in {"q": q, "drop": drop, "sort": sort}.items() if v}
        args.update(extra)
        return args

    back_url = "/recommend" + ("?" + urlencode(search_args()) if q else "")
    for car in cars:
        left = ",".join(str(c["variant_id"]) for c in cars if c is not car)
        car["remove_url"] = "/compare?" + urlencode(search_args(ids=left, **({"diff": "1"} if diff else {})), safe=",")
    shown = len(cars) >= 2
    # "Show differences only" is a plain link to the same comparison with diff=1 added (or removed), so it works without JavaScript
    all_ids = ",".join(str(c["variant_id"]) for c in cars)
    diff_url = "/compare?" + urlencode(search_args(ids=all_ids, **({} if diff else {"diff": "1"})), safe=",")
    names = [c["model"] for c in cars]
    title = " vs ".join(names) + " | CarRec" if shown else "Compare cars | CarRec"
    if shown and len(title) > 60:
        title = f"Compare {len(cars)} cars | CarRec"
    return render_template("compare.html", page_title=title, shown=shown, cars=cars, rows=data["rows"],
                           missing=data["missing"], stamp=_stamp_date(data["data_as_of"]), q=q, back_url=back_url,
                           diff=diff and shown, diff_url=diff_url, all_equal=data["all_equal"] and shown)


@app.route("/used")
def used_page():
    if not ENABLE_USED_CARS:
        return render_template("coming_soon.html")
    return render_template("used.html")


# =========================
# Used Cars Route
# =========================

@app.route("/used-cars", methods=["POST"])
def get_used_cars():
    if not ENABLE_USED_CARS:
        return jsonify({"error": "Used-car search is not available in this demo"}), 404

    try:
        query = request.get_json().get("query")

        if not query:
            return jsonify({"error": "No query provided"}), 400

        response_payload = get_used_car_recommendations(
            query=query,
            make_json_safe=make_json_safe
        )

        return jsonify(response_payload), 200

    except Exception as e:
        traceback.print_exc()
        print("❌ Used-car error:", e)
        # fixed text: the exception detail stays in the server log, never in the response
        return jsonify({"error": "The search hit a problem on our side."}), 500


# =========================
# New Car Recommendation Route
# =========================

@app.route("/predict", methods=["POST"])
def predict():
    try:
        user_query = request.json.get("query")

        if not user_query:
            return jsonify({"error": "No query provided"}), 400

        response_payload = get_new_car_recommendations(
            user_query=user_query,
            df=df,
            categorical_mappings=categorical_mappings,
            app_root_path=app.root_path,
            make_json_safe=make_json_safe,
            drop=request.json.get("drop")
        )

        return jsonify(response_payload), 200

    except Exception as e:
        traceback.print_exc()
        print("❌ Prediction error:", e)
        # fixed text: the exception detail stays in the server log, never in the response
        return jsonify({"error": "The search hit a problem on our side."}), 500


# =========================
# Deferred cited explanations (RAG_EXPLAIN_MODE=deferred)
# =========================

EXPLAIN_MAX_QUERY = 1000
EXPLAIN_MAX_IDS = 10


def _explain_ids(raw):
    """Catalogue variant ids as shown, in order; None when the list is not 1..10 distinct ids that exist."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= EXPLAIN_MAX_IDS:
        return None
    ids = []
    for item in raw:
        if isinstance(item, bool) or not (isinstance(item, int) or (isinstance(item, str) and item.isdigit())):
            return None
        ids.append(int(item))
    from services.catalogue import get_catalogue
    known = set(get_catalogue()["variant_id"].tolist())
    if len(set(ids)) != len(ids) or any(i not in known for i in ids):
        return None
    return [str(i) for i in ids]


@app.route("/explain", methods=["POST"])
def explain_cars():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON body required"}), 400
    query = body.get("query")
    if not isinstance(query, str) or not query.strip() or len(query) > EXPLAIN_MAX_QUERY:
        return jsonify({"error": "query must be a non-empty string of at most %d characters" % EXPLAIN_MAX_QUERY}), 400
    ids = _explain_ids(body.get("ids"))
    if ids is None:
        return jsonify({"error": "ids must be 1 to %d distinct catalogue ids" % EXPLAIN_MAX_IDS}), 400
    drop = body.get("drop")
    if drop is not None and not (isinstance(drop, list) and len(drop) <= 20
                                 and all(isinstance(d, str) and len(d) <= 80 for d in drop)):
        return jsonify({"error": "drop must be a list of constraint keys"}), 400
    try:
        from services.recsys import rag_explain
        from services.recsys.api import explain_for
        if not rag_explain.enabled():
            return jsonify({"rag": {"status": "fallback", "reason": "off"}, "explanations": {}}), 200
        from services.new_car_service import ranker_name
        if rag_explain.mode() != "deferred" or ranker_name() != "v3":
            return jsonify({"error": "Not found"}), 404
        return jsonify(explain_for(query, ids, drop=drop)), 200
    except Exception as e:  # noqa: BLE001 - explanations are optional; the page keeps its standard summaries
        traceback.print_exc()
        return jsonify({"rag": {"status": "fallback", "reason": "internal_error"}, "explanations": {}}), 200


# Counts only (no query text, car ids or names); in-memory since the last restart. Not linked from the nav. No model call.
@app.route("/stats")
def stats_page():
    from services.recsys import rag_explain
    resp = Response(render_template("stats.html", v=rag_explain.stats_view()))
    resp.headers["X-Robots-Tag"] = "noindex"
    return resp


@app.route("/stats.json")
def stats_json():
    from services.recsys import rag_explain
    return jsonify(rag_explain.stats_view())


# =========================
# Car Detail Route
# =========================

@app.route("/api/car/<make_slug>/<model_slug>")
def car_detail_api(make_slug, model_slug):
    from services.car_detail import get_car_detail

    drop = [d for d in request.args.get("drop", "").split(",") if d]
    variant_id = request.args.get("variant_id", type=int)
    detail = get_car_detail(make_slug, model_slug, q=request.args.get("q", ""), drop=drop,
                            variant_id=variant_id, app_root_path=app.root_path)
    if detail is None:
        return jsonify({"error": f"No car found for {make_slug}/{model_slug}"}), 404
    return jsonify(make_json_safe(detail)), 200


@app.route("/car/<make_slug>/<model_slug>")
def car_page(make_slug, model_slug):
    from services.car_detail import find_model

    rows = find_model(make_slug, model_slug)
    if rows is None:
        return render_template("car.html", page_title="Car not found | CarRec", not_found=True), 404
    first = rows.iloc[0]
    return render_template("car.html", page_title=f"{first['make']} {first['model']} | CarRec", not_found=False), 200


if __name__ == "__main__":
    app.run(debug=True, port=5001)