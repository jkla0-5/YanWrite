"""Fit and compare score calibrations on whole held-out genres and years."""
from collections import Counter
from itertools import combinations
import json
import math
import re

import numpy as np
from scipy.optimize import minimize

from collect import body
from corpus import HERE, load_corpus, read
from recipient import apply_recipient_evidence
from trial import score as legacy_score


WORD = re.compile(r"[a-z]+(?:'[a-z]+)?", re.I)


def grammar_features(text, harper, lt):
    text = body(text)
    words = len(WORD.findall(text))
    sentence_spans = list(re.finditer(r"[^.!?\n]+[.!?]*", text))
    serious = {issue["start"] for issue in lt if issue["type"] in {"grammar", "inconsistency"}}
    serious |= {issue["start"] for issue in harper if issue["kind"] in {"Grammar", "Agreement", "Usage"}}
    surface = {
        issue["start"] for issue in lt if issue["type"] == "misspelling"
        and not text[issue["start"]:issue["end"]][:1].isupper()
    }
    affected_sentences = sum(any(m.start() <= pos < m.end() for pos in serious) for m in sentence_spans)
    units = max(1, words / 100)
    return [
        math.log1p(len(serious) / units),
        affected_sentences / max(1, len(sentence_spans)),
        math.log1p(len(surface) / units),
    ]


def fit(records, feature_count, penalty, pair_weight, omit_scaffolding, near_one=False):
    matrix = np.asarray([record["x"][:feature_count] for record in records])
    center = matrix.mean(axis=0)
    scale = np.maximum(matrix.std(axis=0), 0.15)
    design = np.c_[np.ones(len(matrix)), np.clip((matrix - center) / scale, -3, 3)]
    lower, upper = np.asarray([r["label"] for r in records]).T
    bins = np.digitize((lower + upper) / 2, [3.5, 6.5, 8.5])
    counts = Counter(bins)
    weights = np.asarray([1 / np.sqrt(counts[b]) for b in bins])
    weights /= weights.mean()

    pairs = []
    gaps = []
    if pair_weight:
        for a, b in combinations(range(len(records)), 2):
            if records[a]["group"] != records[b]["group"]:
                continue
            if lower[a] > lower[b]:
                a, b = b, a
            gap = lower[b] - upper[a]
            if gap >= 2:
                pairs.append(design[b] - design[a])
                gaps.append(min(2, gap - 1))
    diff = np.asarray(pairs)
    min_gap = np.asarray(gaps)
    pair_scale = pair_weight * len(records) / max(1, len(gaps))
    # The estimated value is rounded to the score shown in the workbench.
    accepted_low = np.ceil(lower - 1) - 0.499
    accepted_high = np.floor(upper + 1) + 0.499

    def cost(beta):
        prediction = design @ beta
        distance = prediction - np.clip(prediction, lower, upper)
        if near_one:
            outside = prediction - np.clip(prediction, accepted_low, accepted_high)
            value = weights @ (0.2 * distance**2 + outside**2)
            gradient = 2 * (design.T @ (weights * (0.2 * distance + outside)))
        else:
            tail = np.maximum(0, np.abs(distance) - 0.5)
            value = weights @ (distance**2 + tail**2)
            gradient = 2 * (design.T @ (weights * (distance + np.sign(distance) * tail)))
        value += penalty * (beta[1:] @ beta[1:])
        gradient[1:] += 2 * penalty * beta[1:]
        if gaps:
            misses = np.minimum(0, diff @ beta - min_gap)
            value += pair_scale * (misses @ misses)
            gradient += 2 * pair_scale * (diff.T @ misses)
        return value, gradient

    order = [(None, None)] + [(0, None)] * 6 + [(None, 0)] * 8 + [(0, None)]
    order.extend([(None, 0)] * (min(feature_count, 18) - 15))
    order.extend([(0, None)] * max(0, feature_count - 18))
    if omit_scaffolding:
        for column in (2, 3):
            order[column + 1] = (0, 0)
    initial = np.array([6.0] + [0.0] * feature_count)
    fitted = minimize(cost, initial, jac=True, bounds=order, method="L-BFGS-B", options={"maxiter": 500})
    if not fitted.success:
        raise RuntimeError(fitted.message)
    return {
        "center": center.tolist(), "scale": scale.tolist(),
        "intercept": float(fitted.x[0]), "coef": fitted.x[1:].tolist(),
    }


def predict(record, model):
    return legacy_score({**record, "x": record["x"][:len(model["coef"])]}, model)


def distance(score, interval):
    low, high = interval
    return max(low - score, score - high, 0)


def metric(scores):
    errors = [distance(r["prediction"], r["label"]) for r in scores]
    return {"n": len(errors), "within_one": sum(e <= 1 for e in errors), "mae": round(float(np.mean(errors)), 3), "max_error": max(errors)}


def folds(records):
    for group in sorted({r["group"] for r in records}):
        yield [r for r in records if r["group"] != group], [r for r in records if r["group"] == group]


def score_set(records, model):
    return [{"id": r["key"], "group": r["group"], "label": r["label"], "prediction": predict(r, model), "v17": r["v17_regression"]} for r in records]


def candidates(records, options):
    for option in options:
        scores = []
        for train, test in folds(records):
            scores.extend(score_set(test, fit(train, *option)))
        yield option, metric(scores)


def best_option(records, options):
    return max(candidates(records, options), key=lambda item: (item[1]["within_one"], -item[1]["mae"]))[0]


def evidence_corpus():
    corpus = load_corpus()
    baseline = read(HERE / "baseline-features.json")
    harper = read(HERE / "harper-features.json")
    lt = read(HERE / "languagetool-features.json")
    bank = {task["id"]: task for task in read(HERE.parent / "v16/builtin-tasks.json")}
    for record in corpus:
        data = baseline[record["key"]]
        base = data["features"]
        record.update({k: data[k] for k in ("v17_regression", "v17_grouped")})
        record.update(base)
        record["x"] += grammar_features(record["text"], harper[record["key"]], lt[record["key"]])
        record["recipient_evidence"] = apply_recipient_evidence(record, record.get("task") or bank[record["id"]])
    return corpus


if __name__ == "__main__":
    corpus = evidence_corpus()
    development = [r for r in corpus if r["role"] == "development"]
    postfit = [r for r in corpus if r["role"] != "development"]
    options = [
        (size, strength, pair, omit_scaffolding)
        for size in (15, 18) for strength in (1.0, 4.0, 12.0)
        for pair in (0.0, 0.75) for omit_scaffolding in (False, True)
    ]
    options_by_group = {}
    nested = []
    for train, test in folds(development):
        chosen = best_option(train, options)
        options_by_group[test[0]["group"]] = chosen
        nested.extend(score_set(test, fit(train, *chosen)))
    chosen = best_option(development, options)
    model = fit(development, *chosen)
    regression = score_set(corpus, model)
    report = {
        "fitting_options": list(candidates(development, options)),
        "model_option": chosen,
        "nested_cv_options": options_by_group,
        "development_grouped": {
            "v17": metric([{**r, "prediction": r["v17_grouped"]} for r in development]),
            "v19": metric(nested),
        },
        "all_known_replay": {
            "v17": metric([{**r, "prediction": r["v17_regression"]} for r in corpus]),
            "v19": metric(regression),
        },
        "outside_development": {
            "v17": metric([{**r, "prediction": r["v17_regression"]} for r in postfit]),
            "v19": metric(score_set(postfit, model)),
        },
        "grouped_results": nested,
        "all_known_results": regression,
    }
    (HERE / "fitted-model.json").write_text(json.dumps(model, indent=2), encoding="utf8")
    (HERE / "training-result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    for key in ("model_option", "development_grouped", "all_known_replay", "outside_development"):
        print(key, report[key])
