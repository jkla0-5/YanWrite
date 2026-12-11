"""Evaluate the larger reader without selecting its weights on the reserve."""
import json
from statistics import mean

from examiner import ROOT, V20
from audit import audit_variant, choose_unseen
from calibration import folds, metric
from expanded import split
from ordinal import corpus_with_signals
from transition import apply, fit_transitions


def ensemble_signals(previous, current, coefficient):
    return [*previous[:-6], *(a * (1 - coefficient) + b * coefficient for a, b in zip(previous[-6:], current[-6:], strict=True))]


def stratified_metrics(scores):
    return {name: metric([r for r in scores if test(r["label"])]) for name, test in (
        ("low", lambda y: y[1] <= 3), ("middle", lambda y: y[1] > 3 and y[0] < 9), ("high", lambda y: y[0] >= 9))}


def compare(readers):
    grouped, held = [], []
    dev, reserve = split(readers)
    for a, b in folds(dev):
        grouped.extend(apply(b, fit_transitions(a, 20.0, 0.8)))
    held = apply(reserve, fit_transitions(dev, 20.0, 0.8))
    scores = choose_unseen(grouped, held, {r["key"] for r in readers})
    return {**audit_variant(scores), "strata": stratified_metrics(scores), "grouped": metric(grouped), "reserve": metric(held),
            "all_unseen_results": scores}


if __name__ == "__main__":
    earlier = corpus_with_signals(V20 / "traits.ndjson")
    later = {r["key"]: r for r in corpus_with_signals(V20 / "traits-9b.ndjson")}
    if set(later) != {r["key"] for r in earlier}:
        raise ValueError("Reader corpora differ.")
    report = {}
    for ratio in (0., .5, 1.):
        records = [{**r, "x": ensemble_signals(r["x"], later[r["key"]]["x"], ratio)} for r in earlier]
        report[ratio] = compare(records)
        result = report[ratio]
        print(ratio, result["summary"], result["strata"], result["reserve"], result["2009_score8_vs_score10"], result["complaint_controls"])
    (ROOT / "cross-model.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
