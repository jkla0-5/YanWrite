"""Assemble the scored letters and preserve their original evaluation roles."""
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
sys.path.insert(0, str(WORK / "v17"))

from blind_gate import fingerprint, read
from evaluate import version
from fit_all import group, label
from trial import features, rows, score
from year_test import get25


def load_corpus():
    v17 = WORK / "v17"
    v18 = WORK / "v18"
    manifest = read(v17 / "training-manifest.json")
    fit = {record["id"] for record in manifest}
    previous = {record["key"]: record for record in rows}
    records = []
    for item in rows:
        if item["key"] == "ch180110":
            continue  # source conflict previously audited
        records.append({
            **item,
            "label": label(item),
            "group": group(item),
            "source": item["url"],
            "role": "development" if item["key"] in fit else "known_control",
        })
    records.append({**get25(), "label": [7, 7], "group": "2025", "role": "known_control"})
    mock = read(v17 / "new-mock.json")
    records.append({**mock, "label": [mock["target"]] * 2, "role": "known_control"})
    publisher = read(v18 / "bili/cases.json")
    for case in publisher["cases"]:
        records.append({
            **case, "task": publisher["task"], "source": publisher["source"],
            "label": [case["teacher_score"]] * 2, "group": "竞赛感谢信", "role": "outside_development",
        })
    for case in read(v18 / "bili/year-cases.json"):
        record = {**case, "label": case["published_band"], "group": str(case["year"]), "role": "outside_development"}
        if "task_from" in case:
            record["task"] = previous[case["task_from"]]["task"]
        if record["group"] in {str(r["year"]) for r in manifest}:
            record["role"] = "known_year_new_manuscript"
        records.append(record)
    counts = Counter(fingerprint(record["text"]) for record in records)
    if any(count > 1 for count in counts.values()):
        raise ValueError("Duplicate manuscripts need resolution before fitting.")
    return records


def baseline_features(records):
    v17 = WORK / "v17"
    if version() != read(v17 / "frozen.json"):
        raise ValueError("The reference grader changed since it was frozen.")
    model = read(v17 / "numeric-fit.json")
    recorded = {r["id"]: r["prediction"] for r in read(v17 / "development.json")}
    outputs = features(records)
    return [
        {"features": item, "v17_regression": score(item, model), "v17_grouped": recorded.get(record["key"])}
        for record, item in zip(records, outputs, strict=True)
    ]
