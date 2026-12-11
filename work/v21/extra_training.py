"""Add separately scored practice manuscripts after preserving their first predictions."""
from pathlib import Path
import json
import sys

from examiner import ROOT, V20
from calibration import folds, metric
from corpus import WORK, read
from cross_model import stratified_metrics
from audit import audit_variant, choose_unseen
from expanded import split
from ordinal import corpus_with_signals
from transition import apply, fit_transitions

sys.path.insert(0, str(ROOT / "prompts"))
from score_inputs import EXTRACTOR_VERSION, cached_feature_rows, digest, refresh_grammar_features, write


SOURCES = ("exercise", "exercise-extra", "recommendation")


def extra_rows():
    docs, labels = [], {}
    for name in SOURCES:
        inputs = read(ROOT / "sources" / f"{name}-inputs.json")
        teacher = read(ROOT / "sources" / f"{name}-labels.json")
        frozen = read(ROOT / "prompts" / f"{name}-predictions.json")
        by_key = {r["key"]: r for r in frozen["predictions"]}
        for item in inputs:
            if digest([item["task"], item["text"]]) != by_key[item["key"]]["input_sha256"]:
                raise ValueError("Original blind prediction does not cover the training input.")
        docs.extend(inputs)
        labels.update({r["key"]: r["teacher_score"] for r in teacher})
    if set(labels) != {r["key"] for r in docs}:
        raise ValueError("New practice manuscript and label sets differ.")
    signature = digest(docs)
    cache = ROOT / "prompts/extra-training-features.json"
    bank = {r["id"]: r for r in read(WORK / "v16/builtin-tasks.json")}
    batch = cached_feature_rows(cache, "inputs_sha256", signature, docs, bank)
    for r in batch:
        score = labels[r["key"]]
        r["label"] = [score, score]
    return batch


def corrected(*, historical_grammar=False):
    records = corpus_with_signals(V20 / "traits.ndjson")
    overrides = read(ROOT / "prompts/overrides.json")
    cached = read(ROOT / "prompts/corrected-features.json")
    for record in records:
        key = record["key"]
        if key in overrides:
            record.update(overrides[key])
            record.update(cached[key])
    if historical_grammar:
        return records
    return refresh_grammar_features(records, ROOT / "prompts" / f"corrected-sentences-{EXTRACTOR_VERSION}.json")


def main():
    dev, archive = split(corrected())
    extra = extra_rows()
    if {r["group"] for r in dev + archive} & {r["group"] for r in extra}:
        raise ValueError("Practice and archive have overlapping evaluation groups.")
    if len({r["key"] for r in dev + archive + extra}) != len(dev + archive + extra):
        raise ValueError("Duplicate training or evaluation manuscript.")
    augmented = dev + extra
    by_group = [p for fit, held in folds(augmented) for p in apply(held, fit_transitions(fit, 20., .8))]
    fitted = fit_transitions(augmented, 20., .8)
    archived = apply(archive, fitted)
    old_keys = {r["key"] for r in dev + archive}
    old_grouped = [r for r in by_group if r["id"] in old_keys]
    old = choose_unseen(old_grouped, archived, old_keys)
    scores = choose_unseen(by_group, archived, old_keys | {r["key"] for r in extra})
    report = {
        "fit_keys": [r["key"] for r in augmented], "fixed_reserve": metric(archived),
        "old_66": audit_variant(old), "old_66_strata": stratified_metrics(old),
        "expanded": audit_variant(scores), "grouped_results": by_group,
        "reserve_results": archived, "expanded_strata": stratified_metrics(scores),
        "parameters": [v.tolist() for v in fitted],
    }
    write(ROOT / "practice-training.json", report)
    print("Old 66", report["old_66"]["summary"], "All", report["expanded"]["summary"],
          "Reserve", report["fixed_reserve"], "Controls", report["expanded"]["complaint_controls"],
          report["expanded"]["2009_score8_vs_score10"], flush=True)


if __name__ == "__main__":
    main()
