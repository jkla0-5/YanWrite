"""Learn grade probabilities and select by probability of being within one point."""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

HERE = Path(__file__).resolve().parent
V19 = HERE.parent / "v19"
sys.path.insert(0, str(V19))
from calibration import evidence_corpus, folds, metric
from corpus import WORK, read
from expanded import split
from trial import score as legacy_score

from requirements import collect, features


def enrich(record, sentence_probabilities, task, reader_traits=None):
    probabilities = np.asarray(sentence_probabilities or [0.5])
    record["x"] += [float(probabilities.mean()), float(np.quantile(probabilities, .25)), float(np.mean(probabilities >= 0.5))]
    evidence = collect(record, task)
    record["recipient_detail_evidence"] = evidence
    record["x"] += features(evidence)
    if reader_traits is not None:
        record["x"] += [reader_traits[name] for name in ("purpose", "content", "recipient", "meaning", "language", "economy")]
    return record


def corpus_with_signals(traits_file=None):
    corpus = evidence_corpus()
    cola = read(V19 / "acceptability-result.json")["sentences"]
    bank = {task["id"]: task for task in read(WORK / "v16/builtin-tasks.json")}
    signals = {} if traits_file is None else {
        row["id"]: row for row in (json.loads(line) for line in traits_file.read_text(encoding="utf8").splitlines())
    }
    if traits_file is not None and {item["key"] for item in corpus} != signals.keys():
        raise ValueError("Reader probabilities are missing or contain unexpected manuscripts.")
    for record in corpus:
        task = record.get("task") or bank[record["id"]]
        enrich(record, cola[record["key"]], task, signals.get(record["key"]))
    return corpus


def fit_ordinal(records, regularization, weight_tail, pair_strength=0.0, *, sample_weight=None):
    matrix = np.asarray([record["x"] for record in records])
    center = matrix.mean(0)
    scale = np.maximum(matrix.std(0), 0.17)
    x = np.clip((matrix - center) / scale, -3, 3)
    lower, upper = np.asarray([r["label"] for r in records]).T
    thresholds = np.arange(1.5, 10)
    eligible = (thresholds < lower[:, None]) | (thresholds > upper[:, None])
    above = thresholds < lower[:, None]
    bands = np.digitize((lower + upper) / 2, [3.5, 6.5, 8.5])
    counts = Counter(bands)
    weights = np.asarray([1 / counts[b]**weight_tail for b in bands])
    if sample_weight is not None:
        weights *= sample_weight
    weights /= weights.mean()
    importance = eligible * weights[:, None] / len(thresholds)
    width = len(center)
    pairs = []
    margins = []
    if pair_strength:
        for a, b in combinations(range(len(records)), 2):
            if records[a]["group"] != records[b]["group"]:
                continue
            weaker, stronger = (a, b) if lower[a] < lower[b] else (b, a)
            gap = lower[stronger] - upper[weaker]
            if gap >= 2:
                pairs.append(x[stronger] - x[weaker])
                margins.append(min(2.0, 0.5 * gap))
    differences = np.asarray(pairs)
    pair_weight = pair_strength * len(records) / max(len(pairs), 1)

    def cost(params):
        coef, cutoffs = params[:width], params[width:]
        intercepts = cutoffs[0] - np.r_[0, np.cumsum(cutoffs[1:])]
        logits = (x @ coef)[:, None] + intercepts
        neglog = np.logaddexp(0, logits) - above * logits
        prob_error = (expit(logits) - above) * importance
        error_by_threshold = prob_error.sum(axis=0)
        loss = (neglog * importance).sum() + regularization * (coef @ coef)
        gradient = np.r_[x.T @ prob_error.sum(axis=1) + 2 * regularization * coef,
                         error_by_threshold.sum(), -np.cumsum(error_by_threshold[::-1])[-2::-1]]
        if pairs:
            missed_margin = np.asarray(margins) - differences @ coef
            loss += pair_weight * np.logaddexp(0, missed_margin).sum()
            gradient[:width] -= pair_weight * (differences.T @ expit(missed_margin))
        return loss, gradient

    constraints = [(0, None)] * 6 + [(None, 0)] * 8 + [(0, None)] + [(None, 0)] * 3 + [(0, None)] * (width - 18)
    for column in (2, 3):
        constraints[column] = (0, 0)
    constraints += [(None, None)] + [(0.08, None)] * (len(thresholds) - 1)
    initial = np.r_[np.zeros(width), 4, np.repeat(0.65, len(thresholds) - 1)]
    result = minimize(cost, initial, jac=True, bounds=constraints, method="L-BFGS-B", options={"maxiter": 600})
    if not result.success:
        raise RuntimeError(result.message)
    values = result.x[width:]
    return center, scale, result.x[:width], values[0] - np.r_[0, np.cumsum(values[1:])]


def grade_distribution(record, model):
    center, scale, coef, intercepts = model
    x = np.clip((np.asarray(record["x"]) - center) / scale, -3, 3)
    cumulative = expit(x @ coef + intercepts)
    return -np.diff(np.r_[1., cumulative, 0.])


def score_distribution(record, dist, utility, upper_band_weight=1.0):
    grades = np.arange(1, 11)
    gap = np.abs(grades[:, None] - grades[None, :])
    value = np.where(gap <= 1, 1.0, 0.0) - utility * gap
    importance = np.where(grades >= 9, upper_band_weight, 1.0)
    raw = int(grades[np.argmax(value @ (dist * importance))])
    # Keep evidence-backed caps, using the repaired intent check where applicable.
    return legacy_score({**record, "x": [0]}, {"center": [0], "scale": [1], "coef": [0], "intercept": raw})


def predict(record, model, utility):
    return score_distribution(record, grade_distribution(record, model), utility)


def predictions(records, model, utility):
    return [{"id": r["key"], "group": r["group"], "label": r["label"], "prediction": predict(r, model, utility)} for r in records]


def optimize(records, configs):
    scores = {params: [] for params in configs}
    for train, test in folds(records):
        fitted = {}
        for params in configs:
            reg, weight, utility = params
            if (reg, weight) not in fitted:
                fitted[(reg, weight)] = fit_ordinal(train, reg, weight)
            scores[params].extend(predictions(test, fitted[(reg, weight)], utility))
    return max(configs, key=lambda p: (m := metric(scores[p]))["within_one"] - m["mae"] * 0.001)


def run(corpus, name):
    train, reserve = split(corpus)
    configs = [(reg, weight, util) for reg in (0.8, 2.5) for weight in (0.0, 0.5) for util in (0.15, 0.4)]
    all_grouped = []
    for a, b in folds(train):
        config = optimize(a, configs)
        all_grouped.extend(predictions(b, fit_ordinal(a, *config[:2]), config[2]))
    config = optimize(train, configs)
    model = fit_ordinal(train, *config[:2])
    reserved = predictions(reserve, model, config[2])
    full = all_grouped + reserved
    report = {"selected": config, "grouped": metric(all_grouped), "reserve": metric(reserved), "all_unseen": metric(full),
              "grouped_results": all_grouped, "reserve_results": reserved,
              "recipient_adjustments": {r["key"]: r["recipient_detail_evidence"] for r in corpus if r["recipient_detail_evidence"]["recovered_opinion_request"]}}
    (HERE / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(name, {field: report[field] for field in ("selected", "grouped", "reserve", "all_unseen")}, flush=True)


if __name__ == "__main__":
    traits = HERE / "traits.ndjson"
    run(corpus_with_signals(), "ordinal-base")
    if traits.exists() and len(traits.read_text(encoding="utf8").splitlines()) == len(evidence_corpus()):
        run(corpus_with_signals(traits), "ordinal-reader")
