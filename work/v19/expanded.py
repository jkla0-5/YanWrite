"""Use more of the established archive while preserving four unused exam years."""
import json

from calibration import HERE, best_option, evidence_corpus, fit, folds, metric, score_set


RESERVE_YEARS = frozenset({"2006", "2014", "2015", "2022", "2025"})


def split(corpus):
    train = [r for r in corpus if r["group"] not in RESERVE_YEARS and r["role"] != "outside_development"]
    train_keys = {record["key"] for record in train}
    test = [r for r in corpus if r["key"] not in train_keys]
    if RESERVE_YEARS & {r["group"] for r in train}:
        raise ValueError("Reserved years leaked into fitting.")
    return train, test


def run():
    corpus = evidence_corpus()
    train, test = split(corpus)
    options = [
        (18, penalty, pair, strip, near_one)
        for penalty in (0.5, 2.0, 8.0) for pair in (0.0, 0.75)
        for strip in (False, True) for near_one in (False, True)
    ]
    grouped = []
    for training, testing in folds(train):
        selected = best_option(training, options)
        grouped.extend(score_set(testing, fit(training, *selected)))
    selected = best_option(train, options)
    model = fit(train, *selected)
    all_known = score_set(corpus, model)
    reserve = score_set(test, model)
    result = {
        "fit_manuscripts": [record["key"] for record in train],
        "reserve_years": sorted(RESERVE_YEARS),
        "selected_option": selected,
        "grouped_expanded": metric(grouped),
        "all_known": metric(all_known),
        "reserve": metric(reserve),
        "reference_on_reserve": metric([{**r, "prediction": r["v17"]} for r in reserve]),
        "grouped_results": grouped,
        "all_known_results": all_known,
        "reserve_results": reserve,
        "candidate_model": model,
    }
    (HERE / "expanded-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    for k in ("selected_option", "grouped_expanded", "all_known", "reserve", "reference_on_reserve"):
        print(k, result[k])


if __name__ == "__main__":
    run()
