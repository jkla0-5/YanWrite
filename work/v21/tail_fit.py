"""Fit a short-writing rubric for large grading errors as well as average error."""
import json

import numpy as np
from scipy.optimize import minimize

from examiner import ROOT, V20
from audit import audit_variant, choose_unseen
from calibration import folds, metric
from corpus import read
from cross_model import stratified_metrics
from expanded import split
from ordinal import corpus_with_signals
from trial import score


def features():
    rows = corpus_with_signals(V20 / "traits.ndjson")
    changes, recomputed = [read(ROOT / "prompts" / f) for f in ("overrides.json", "corrected-features.json")]
    for r in rows:
        if r["key"] in changes:
            r.update(changes[r["key"]])
            r.update(recomputed[r["key"]])
    return rows


def train(rows, tail_fraction, penalty):
    matrix = np.asarray([r["x"] for r in rows])
    lo, hi = np.asarray([r["label"] for r in rows]).T
    center, scale = matrix.mean(0), np.maximum(.17, matrix.std(0))
    design = np.c_[np.ones(len(rows)), np.clip((matrix-center)/scale, -3, 3)]
    # Indeterminate label intervals have no loss between their endpoints.
    # A separate variable estimates the worst group's upper error quantile.
    # Use a smooth hinge for stable, deterministic derivatives.
    delta = .08

    def hinge(x):
        pos = np.maximum(0., x)
        slope = np.minimum(1., pos/delta)
        return pos*slope - .5*delta*slope*slope, slope

    def objective(parameters):
        beta, cutoff = parameters[:-1], parameters[-1]
        predicted = design @ beta
        signed = predicted - np.clip(predicted, lo, hi)
        errors = np.abs(signed)
        excess, slope = hinge(errors-cutoff)
        ordinary, dw = hinge(errors)
        loss = .5 * ordinary.mean() + .5 * (cutoff + excess.mean()/tail_fraction) + penalty * (beta[1:] @ beta[1:])
        deriv = np.sign(signed)*(.5*dw + .5*slope/tail_fraction)/len(rows)
        gradient = design.T @ deriv
        gradient[1:] += 2*penalty*beta[1:]
        return loss, np.r_[gradient, .5*(1-slope.mean()/tail_fraction)]

    signs = [(None,None)] + [(0,None)]*6 + [(None,0)]*8 + [(0,None)] + [(None,0)]*3 + [(0,None)]*(len(center)-18)
    signs[3] = signs[4] = (0,0)
    start = np.r_[5., np.zeros(len(center)), 2.]
    fitted = minimize(objective, start, jac=True, method="L-BFGS-B", bounds=[*signs, (0.,10.)],
                      options={"maxiter":1200,"ftol":1e-10})
    if not fitted.success:
        raise ValueError(fitted.message)
    return {"intercept":fitted.x[0], "coef":fitted.x[1:-1], "center":center, "scale":scale}


def predict(rows, model):
    return [{"id":r["key"],"group":r["group"],"label":r["label"],"prediction":score(r,model)} for r in rows]


def preference(rows):
    result = metric(rows)
    return result["max_error"], -result["within_one"], result["mae"]


def main():
    dev, reserve = split(features())
    options = [(p,r) for p in (.12,.30) for r in (.015,.06)]
    development = {}
    for opt in options:
        development[opt] = [p for a,b in folds(dev) for p in predict(b, train(a,*opt))]
    fixed = min(options, key=lambda opt: preference(development[opt]))
    model = train(dev,*fixed)
    held = predict(reserve,model)
    together = choose_unseen(development[fixed],held,{r["key"] for r in dev+reserve})
    report = {**audit_variant(together),"selection":fixed,"development_options":{str(k):metric(v) for k,v in development.items()},
              "reserve":metric(held),"strata":stratified_metrics(together),"all_unseen_results":together}
    (ROOT/"tail-fit.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
    print(fixed,report["summary"],report["reserve"],report["complaint_controls"],report["2009_score8_vs_score10"])


if __name__ == "__main__":
    main()
