"""Audit the one-point target against predictions made outside each manuscript's fit."""
import json

from calibration import HERE, distance, metric
from corpus import load_corpus, read


def choose_unseen(grouped, all_scores, expected):
    selected = {row["id"]: {**row, "validation": "excluded_group"} for row in grouped}
    for row in all_scores:
        if row["id"] not in selected:
            selected[row["id"]] = {**row, "validation": "outside_fit"}
    if set(selected) != expected:
        raise ValueError("Audit predictions do not match the set of reviewed manuscripts.")
    return list(selected.values())


def audit_variant(scores):
    bounds = {r["id"]: r["prediction"] for r in scores}
    misses = [
        {**row, "absolute_error_to_reference": distance(row["prediction"], row["label"])}
        for row in scores if distance(row["prediction"], row["label"]) > 1
    ]
    return {
        "summary": metric(scores),
        "point_marks_only": metric([r for r in scores if r["label"][0] == r["label"][1]]),
        "all_within_one": not misses,
        "misses": sorted(misses, key=lambda row: -row["absolute_error_to_reference"]),
        "complaint_controls": {key: bounds[key] for key in ("ch180128", "dio45584-0")},
        "2009_score8_vs_score10": [bounds["2009-8"], bounds["2009-10"]],
        "2006_middle_vs_top_band": [bounds["bili-2006-project-hope-middle"], bounds["bili-2006-project-hope-high"]],
        "similar_job_letters_score4_vs_score8": [bounds["dio45588-0"], bounds["dio45594-0"]],
    }


if __name__ == "__main__":
    keys = {r["key"] for r in load_corpus()}
    baseline = read(HERE / "baseline-features.json")
    legacy_records = []
    for item in load_corpus():
        values = baseline[item["key"]]
        prediction = values["v17_grouped"] if item["role"] == "development" else values["v17_regression"]
        legacy_records.append({"id": item["key"], "group": item["group"], "label": item["label"], "prediction": prediction})
    checks = {"v17": audit_variant(legacy_records)}
    reports = [
        ("proofreading", "training-result.json"), ("expanded", "expanded-result.json"),
        ("teacher_edits", "edit-model-result.json"), ("sentence_acceptability", "acceptability-result.json"),
        ("combined_language", "combined-language-result.json"),
        ("local_reader", "reader-evaluation.json"), ("evidence_first_reader", "reader-evidence-evaluation.json"),
        ("combined_reader", "combined-reader-result.json"),
    ]
    for name, file in reports:
        if not (HERE / file).exists():
            continue
        raw = read(HERE / file)
        alternative = raw.get("all_known_results") or raw["reserve_results"]
        audit = choose_unseen(raw["grouped_results"], alternative, keys)
        checks[name] = audit_variant(audit)
    (HERE / "one-point-audit.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    for name, check in checks.items():
        print(name, check["summary"], check["point_marks_only"], check["complaint_controls"], check["2009_score8_vs_score10"])
