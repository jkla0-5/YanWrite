"""Verify the actual one-point target without trusting calculated summary fields."""
from collections import Counter
from pathlib import Path
import argparse
import json

from examiner import ROOT
from calibration import distance
from corpus import load_corpus, read


def failed_scores(predictions, references):
    identifiers = Counter(r["id"] for r in predictions)
    if identifiers != Counter({key: 1 for key in references}):
        raise ValueError("Predictions must cover each expected manuscript exactly once.")
    errors = []
    for row in predictions:
        key = row["id"]
        score = row["prediction"]
        if type(score) is not int or not 0 <= score <= 10:
            raise ValueError(f"Invalid grade in {key}")
        target = references[key]
        if distance(score, target) > 1:
            errors.append({"id": key, "teacher": target, "prediction": score, "error": distance(score,target)})
    return sorted(errors, key=lambda r: (-r["error"], r["id"]))


def audit_archived(predictions):
    corpus = {r["key"]: r for r in load_corpus()}
    labels = {key:row["label"] for key,row in corpus.items()}
    for row in predictions:
        key = row["id"]
        if key in corpus and (row["group"] != corpus[key]["group"] or row["label"] != corpus[key]["label"]
                              or row.get("validation") not in ("excluded_group", "outside_fit")):
            raise ValueError(f"Reference, group, or held-out prediction mismatch in {key}.")
    misses = failed_scores(predictions, labels)
    scores = {r["id"]:r["prediction"] for r in predictions}
    cases = {
        "score_2_complaints": [scores[key] for key in ("ch180128","dio45584-0")],
        "same_task_scores_8_and_10": [scores[key] for key in ("2009-8","2009-10")],
    }
    pair = cases["same_task_scores_8_and_10"]
    return {"count":len(corpus), "within_one":len(corpus)-len(misses), "misses": misses,
            "controls":cases, "archive_within_one_and_ordered":not misses and pair[0] < pair[1],
            "interval_labels":sum(lo != hi for lo,hi in labels.values())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model_output",type=Path)
    p.add_argument("--section",action="append",default=[])
    p.add_argument("--output",type=Path,default=ROOT/"archive-acceptance.json")
    a = p.parse_args()
    report = read(a.model_output)
    for section in a.section:
        report = report[section]
    result = audit_archived(report["all_unseen_results"])
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f'Archive within one: {result["within_one"]}/{result["count"]}. '
          f'Complaint controls: {result["controls"]["score_2_complaints"]}. '
          f'Eight and ten: {result["controls"]["same_task_scores_8_and_10"]}.')
    return result["archive_within_one_and_ordered"]


if __name__=="__main__":
    if not main():
        raise SystemExit(1)
