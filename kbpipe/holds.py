"""What earlier runs kept out of the KB, in <cache_dir>/holds.json beside the pipeline's own state file.

One rule: an entry {variant, field, value} keeps its value out until one of four things is seen.
  - the owner approved it (the entry goes once the KB holds the value);
  - the owner rejected it: out for good (the decision is copied here when first read, so deleting a folder cannot undo it);
  - it has no item the owner can tick (none was made, or its folder or item is gone): a check answers match;
  - the KB already holds that value for that variant.
Items are found by run folder (also after its _stopped_ rename) and content, never by number alone.

A second list, `unchecked` {model: [make, model], group}: a run without a checker keeps that group out for that model.
Which ops are removed is decided in pipeline.py, which also leaves brochure (OEM) values alone."""
import functools
import glob
import json
import os

from . import fields as F


def _same(e, variant, field, value):
    return e["variant"] == variant and e["field"] == field and F.same(field, e["value"], value)


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _items(e, dirs, read):
    """(run folder name, item, the owner's decision or None) for every review item made for this entry that still exists."""
    for run_dir in e["runs"]:
        for d in dirs(run_dir):
            done = read(os.path.join(d, "review_done.json"), {})
            for i in read(os.path.join(d, "pending.json"), {}).get("items", []):
                if any(_same(e, *c) for c in i.get("causes") or []):
                    yield os.path.basename(d), i, done.get(i.get("id"))


def _kb_holds(conn, e):
    table, col = F.FIELDS[e["field"]][0], e["field"]
    q = ('select t."%s" from variant v join model m on m.id=v.model_id join manufacturer mk on mk.id=m.manufacturer_id join %s '
         'where mk.name=? and m.name=? and v.name=?') % (
        col, "v_variant_canonical_q t on t.id=v.id" if table == "variant" else "powertrain t on t.id=v.powertrain_id")
    return any(r[0] is not None and F.same(col, r[0], e["value"]) for r in conn.execute(q, e["variant"].split("|", 2)))


class Memory:
    def __init__(self, cfg):
        self.path = os.path.join(cfg["cache_dir"], "holds.json")
        self.held, self.groups, self.damaged, self.missing, self.bak_error = [], [], False, False, None
        try:
            with open(self.path, encoding="utf-8") as f:
                got = json.load(f)
            held, groups = list(got["held"]), list(got["unchecked"])
            if not all(e["field"] in F.FIELDS and e["variant"].count("|") >= 2 and isinstance(e["runs"], list)
                       and "value" in e and "decision" in e for e in held) or not all("model" in g and "group" in g for g in groups):
                raise ValueError("holds.json")
            self.held, self.groups = held, groups
        except FileNotFoundError:
            self.missing = True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.damaged = True

    def refresh(self, conn):
        """Read the owner's decisions and drop what the KB holds (`conn`; None in a look-only run, whose database may be a
        staging copy). Returns (waiting {run folder: values}, values whose item is gone)."""
        waiting, gone, kept = {}, 0, []
        dirs = functools.lru_cache(None)(lambda d: [d] + sorted(glob.glob(glob.escape(d) + "_stopped_*")))
        seen = {}                                    # each folder's files are read once, however many entries point at it

        def read(path, default):
            if path not in seen:
                seen[path] = _read(path, default)
            return seen[path]
        for e in self.held:
            found = list(_items(e, dirs, read))
            said = {d for _, i, d in found if i["ops"]}
            if "rejected" in said:
                e["decision"] = "rejected"
            elif "applied" in said and e["decision"] != "rejected":
                e["decision"] = "approved"
            if conn and e["decision"] != "rejected" and _kb_holds(conn, e):
                continue
            kept.append(e)
            e["ticket"] = [] if e["decision"] else [(run, i["id"]) for run, i, d in found if i["ops"] and not d]
            for run in sorted({r for r, _ in e["ticket"]}):
                waiting[run] = waiting.get(run, 0) + 1
            gone += bool(e["runs"] and not found and not e["decision"])
        self.held = kept
        return waiting, gone

    def _find(self, variant, field, value):
        return next((e for e in self.held if _same(e, variant, field, value)), None)

    def state(self, variant, field, value):
        """(None, "") free to save; else "rejected", "held" (waits for the owner) or "recheck" (needs a match), with the item."""
        e = self._find(variant, field, value)
        if not e or e["decision"] == "approved":
            return None, ""
        if e["decision"] == "rejected":
            return "rejected", ""
        if e.get("ticket"):
            return "held", ", ".join("run %s item %s" % t for t in e["ticket"])
        return "recheck", ""

    def unchecked(self, make, model):
        return [g["group"] for g in self.groups if g["model"] == [make, model]]

    def wants(self, make, model):
        """A model with something to check again is read even when its pages did not change."""
        return bool(self.unchecked(make, model)) or any(
            e["variant"].startswith("%s|%s|" % (make, model)) and self.state(e["variant"], e["field"], e["value"])[0] == "recheck"
            for e in self.held)

    def record(self, rejected, run_dir, matched, unchecked, checked_models, stopped):
        """Fold one run in and write the file, atomically. `rejected`, `matched`: (variant, field, value). `checked_models`:
        models a saving run processed with a checker."""
        if self.damaged:
            return
        self.held = [e for e in self.held if not (
            self.state(e["variant"], e["field"], e["value"])[0] == "recheck" and any(_same(e, *m) for m in matched))]
        for variant, field, value in rejected:
            e = self._find(variant, field, value)
            if not e:
                e = {"variant": variant, "field": field, "value": value, "runs": [], "decision": None}
                self.held.append(e)
            elif e["decision"] == "approved":
                e.update(decision=None, runs=[])  # rejected again although once approved: the old approval no longer counts
            if run_dir and run_dir not in e["runs"]:
                e["runs"].append(run_dir)
        failed = [(u["model"], u["group"]) for u in unchecked]
        self.groups = [g for g in self.groups if not (
            tuple(g["model"]) in checked_models and g["group"] not in stopped and (g["model"], g["group"]) not in failed)]
        self.groups += [u for u in unchecked if u not in self.groups]
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        text = json.dumps({"held": [{k: v for k, v in e.items() if k != "ticket"} for e in self.held], "unchecked": self.groups}, indent=1)
        def put(path):
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(path + ".tmp", path)
        put(self.path)
        try:
            put(self.path + ".bak")          # the last good copy, to restore a damaged file from
        except OSError as e:                 # holds.json itself is written: said, and the run goes on
            self.bak_error = "holds.json.bak could not be written (%s), so the backup is out of date" % e
