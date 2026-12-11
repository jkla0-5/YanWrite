"""Test stage-specific criteria, retaining shrinkage toward the shared rubric."""
import json

import numpy as np
from scipy.optimize import isotonic_regression, minimize
from scipy.special import expit

from ordinal import HERE, corpus_with_signals, fit_ordinal, score_distribution
from audit import audit_variant, choose_unseen
from calibration import folds, metric
from expanded import split


def fit_transitions(records, strength, shared_regularization, pair_strength=0.0, *, sample_weight=None):
    center, scale, coef, intercepts = fit_ordinal(records, shared_regularization, 0.0, pair_strength, sample_weight=sample_weight)
    x = np.clip((np.asarray([r["x"] for r in records]) - center) / scale, -3, 3)
    train = np.c_[np.ones(len(x)), x]
    low, high = np.asarray([r["label"] for r in records]).T
    limits = [(None, None), *([(0, None)] * 6), *([(None, 0)] * 8), (0, None),
              *([(None, 0)] * 3), *([(0, None)] * (len(coef) - 18))]
    for column in (2, 3):
        limits[column + 1] = (0, 0)
    heads = []
    for threshold, intercept in zip(np.arange(1.5, 10), intercepts, strict=True):
        certain = (threshold < low) | (threshold > high)
        inputs = train[certain]
        labels = np.asarray(low[certain] > threshold, dtype=float)
        weight = np.ones(len(inputs)) if sample_weight is None else np.asarray(sample_weight)[certain]
        target = np.r_[intercept, coef]
        shrink = np.r_[strength * 0.4, np.repeat(strength, len(coef))]

        def loss(params):
            logits = inputs @ params
            delta = params - target
            cost = weight @ (np.logaddexp(0, logits) - labels * logits) + shrink @ delta**2
            jacobian = inputs.T @ (weight * (expit(logits) - labels)) + 2 * shrink * delta
            return cost, jacobian

        result = minimize(loss, target, jac=True, method="L-BFGS-B", bounds=limits)
        if not result.success:
            raise RuntimeError(result.message)
        heads.append(result.x)
    return center, scale, np.asarray(heads)


def apply(records, model, upper_band_weight=1.0):
    center, scale, heads = model
    scores = []
    for record in records:
        x = np.clip((np.asarray(record["x"]) - center) / scale, -3, 3)
        estimates = expit(heads @ np.r_[1, x])
        ordered = isotonic_regression(estimates, increasing=False).x
        distribution = -np.diff(np.r_[1., ordered, 0.])
        prediction = score_distribution(record, distribution, 0.15, upper_band_weight)
        scores.append({"id": record["key"], "group": record["group"], "label": record["label"],
                       "prediction": prediction})
    return scores


def run(corpus, strengths=(2.0, 7.0, 20.0), pair_strength=0.0):
    development, reserve = split(corpus)
    results = {}
    for strength in strengths:
        grouped = []
        for train, test in folds(development):
            grouped.extend(apply(test, fit_transitions(train, strength, 0.8, pair_strength)))
        reserved = apply(reserve, fit_transitions(development, strength, 0.8, pair_strength))
        unseen = choose_unseen(grouped, reserved, {r["key"] for r in corpus})
        results[strength] = {**audit_variant(unseen), "grouped": metric(grouped), "reserve": metric(reserved),
                             "all_unseen_results": unseen}
    return results


if __name__ == "__main__":
    report = run(corpus_with_signals(HERE / "traits.ndjson"))
    (HERE / "transition.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    for num, outcome in report.items():
        print(num, outcome["summary"], outcome["reserve"], outcome["complaint_controls"], outcome["2009_score8_vs_score10"])
