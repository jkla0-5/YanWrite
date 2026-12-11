"""Train on source-verified additions while evaluating whole years and whole practice tasks."""
from pathlib import Path
import argparse
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v21"))
from examiner import ROOT
from acceptance import audit_archived
from audit import choose_unseen
from calibration import folds, metric
from corpus import read
from cross_model import stratified_metrics
from expanded import split
from extra_training import corrected, extra_rows
from score_inputs import EXTRACTOR_VERSION, digest, refresh_grammar_features, write
from transition import apply, fit_transitions


def data(include_latest=False):
    archive = corrected()
    development, held = split(archive)
    new = extra_rows()
    frozen = []
    for folder in ("curation", "video-review", "source-review"):
        for path in sorted((HERE / folder / "inputs").glob("*.json")):
            raw = read(path)
            key = raw["key"]
            # The first comparison included four new practice letters. Preserve that
            # training snapshot for the prospective scorer and its contemporaneous report.
            if not include_latest and key not in {"practice-c1","summer-a","summer-b","summer-c"}:
                continue
            source = HERE / "intake" / (key + ".json")
            if not source.exists():
                raise ValueError(f"Record a frozen prediction first: {key}")
            saved = read(source)
            label = read(HERE / folder / "labels" / path.name)
            if label["key"] != key or saved["input_sha256"] != digest([raw["task"],raw["text"]]):
                raise ValueError(f"Input or label mismatch for {key}.")
            if saved["grammar_extractor_version"] != EXTRACTOR_VERSION or saved["features"]["label"] is not None:
                raise ValueError(f"Wrong feature version or embedded reference for {key}.")
            grade = label.get("teacher_score", label.get("score"))
            if type(grade) not in (int,float) or not 0 <= grade <= 10:
                raise ValueError(f"Missing individual teacher grade for {key}.")
            group = raw["group"] or ("感谢信" if key == "practice-c1" else "")
            if not group:
                raise ValueError(f"Assign a validation group to {key}.")
            record = {**saved["features"], "group": group, "label": [grade,grade]}
            if group in {r["group"] for r in held} or group == "2021":
                held.append(record)
            else:
                new.append(record)
            url = label.get("source") or label.get("url") or label["full_text_and_mark_url"]
            frozen.append({"key": key, "source":url, "teacher":grade, "prediction":saved["prediction"]})
    meetings = refresh_grammar_features(read(ROOT / "prompts/meeting-features.json"))
    labels = read(ROOT / "sources/blind-labels.json") + read(ROOT / "more-sources/blind-labels.json")
    references = {r["key"]:r["teacher_score"] for r in labels}
    for r in meetings:
        held.append({**r,"label":[references[r["key"]]]*2})
    return development, new, held, archive, frozen


def run(encode=lambda r:r, *, include_latest=False, dataset=None):
    dev, new, reserve, archive, frozen = data(include_latest) if dataset is None else dataset
    train = [encode(r) for r in dev + new]
    hold = [encode(r) for r in reserve]
    expected = {r["key"] for r in train + hold}
    if (len(expected) != len(train + hold) or
            {r["group"] for r in train} & {r["group"] for r in hold}):
        raise ValueError("Overlapping scores or groups in the reserve.")
    grouped = []
    for a, b in folds(train):
        if {r["group"] for r in a} & {r["group"] for r in b}:
            raise ValueError("Held-out task in training.")
        grouped.extend(apply(b,fit_transitions(a,20.,.8)))
    fitted = fit_transitions(train,20.,.8)
    outside = apply(hold,fitted)
    scores = choose_unseen(grouped,outside,expected)
    old = {r["key"] for r in archive}
    by_group = {g:metric([r for r in scores if r["group"]==g]) for g in sorted({r["group"] for r in scores})}
    return {"summary":metric(scores), "strata":stratified_metrics(scores),
            "point_marks_only":metric([r for r in scores if r["label"][0]==r["label"][1]]),
            "archive":audit_archived([r for r in scores if r["id"] in old]), "by_group":by_group,
            "frozen_intake":frozen,"reserve_groups":sorted({r["group"] for r in hold}),
            "fit_keys":[r["key"] for r in train],"scores":scores}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-verified",action="store_true")
    args=parser.parse_args()
    result = run(include_latest=args.all_verified)
    target="expanded-all-verified.json" if args.all_verified else "expanded-replay.json"
    write(HERE / target,result)
    print(result["summary"],result["strata"],result["by_group"]["2021"],result["archive"]["within_one"])
