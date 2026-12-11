"""Read the actual submitted inputs and the latest verified numerical path for each paper."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
sys.path.insert(0, str(WORK / "v41"))
from serve_images import Workbench
from live_archive import build_inputs
from score_inputs import read, write
from sealed import digest, verified


def historical():
    reference, inputs = build_inputs(verified())
    rows = read(WORK / "v38/http-cohort-checkpoint.json")["outcomes"]
    for p in ("http-checked.json", "recipient-http-checkpoint.json"):
        extra = read(WORK / "v39" / p)["rows"]
        rows.update({k: v for k, v in extra.items() if k in inputs})
    assert rows.keys() == inputs.keys()
    assert all(v["input_sha256"] == digest(inputs[k]) for k,v in rows.items())
    check = read(WORK / "v41/occasion_review/scope.json")
    assert check["historical_count"] == len(rows) and check["historical_fallback_eligible"] == []
    marks = read(WORK / "v39/recipient-http-report.json")["scores"]["fixed_92"]["records"]
    assert all(rows[r["id"]]["prediction"] == r["prediction"] for r in marks)
    return reference, inputs, rows


def core_items(row):
    return [r for r in row["evidence"]["requirements"] if r["material"] == "core" and not r.get("restriction")]


def upper_partial(row):
    e = row["evidence"]
    items = core_items(row)
    return bool(row["prediction"] >= 7 and e["prompt"]["status"] != "unknown"
                and e["purpose"]["status"] == "partial" and items
                and all(r["status"] in {"partial", "unknown"} for r in items)
                and any(r["status"] == "partial" for r in items))
