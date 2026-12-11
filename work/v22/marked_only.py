"""Fit only on published annotated, point-marked manuscripts and retain every known control for evaluation."""
from math import floor
import sys
from sklearn.isotonic import IsotonicRegression
from expanded_replay import HERE,data
from acceptance import audit_archived
from audit import choose_unseen
from calibration import folds,metric
from cross_model import stratified_metrics
from corpus import WORK,read
from score_inputs import digest,write
from transition import apply,fit_transitions


def provenance(r):
    key=r["key"]
    if key=="2018-small":
        return "用户定分"
    if key.startswith("2009-") or key.startswith("book-2014"):
        return "出版分档教学例"
    if r["label"][0]!=r["label"][1]:
        return "区间评定"
    if (key.startswith(("dio","ch180")) or key=="practice-c1"):
        return "公开原稿和逐处批注，教师未署名"
    if (key.startswith(("yunyi-","bili-","review-","apology-dec2","notice-dec2","summer-")) or
            "gaodun.com" in (r.get("url") or "") or key.startswith(("external-year","external-meeting"))):
        return "公开讲评或师生答疑"
    return "机构发布的单篇评分"


def main():
    dev,extra,held,archive,_=data(True);dev=dev+extra
    bank={r["id"]:r for r in read(WORK/"v16/builtin-tasks.json")}
    direct={r["id"]:r["prediction"] for r in read(HERE/"direct-latest.json")["scores"]}
    discourse=read(HERE/"discourse-readings.json");docs=read(HERE/"message-evidence.json")
    def encode(r):
        key=r["key"]; raw=discourse[key]["reading"]
        valid=all(1<=raw[k]<=len(docs[key]["document"]["sentences"]) for k in ("from_sentence","to_sentence"))
        return {**r,"x":[*r["x"],1-(raw["severity"] if valid else 0)/3,raw["development"]/3]}
    def full(r):
        return bool((r.get("task") or bank[r["id"]]).get("brief"))
    allowed={"公开原稿和逐处批注，教师未署名","公开讲评或师生答疑"}
    roles={r["key"]:provenance(r) for r in dev+held}
    write(HERE/"mark-provenance.json",roles)
    historical_only="--pre-intake" in sys.argv
    additions={p.stem for d in ("curation","video-review","source-review") for p in (HERE/d/"inputs").glob("*.json")}
    def eligible(r):
        return roles[r["key"]] in allowed and (not historical_only or r["key"] not in additions)
    def fit(train,test,freeze=False):
        if {r["group"] for r in train}&{r["group"] for r in test}:
            raise ValueError("Held-out year or practice task in fitting.")
        train=[r for r in train if eligible(r)]
        model=fit_transitions([encode(r) for r in train],20.,.8)
        initial=apply([encode(r) for r in test],model)
        qualified=[r for r in train if full(r)]
        anchors=list(range(11))
        calibration=IsotonicRegression(y_min=0,y_max=10,out_of_bounds="clip").fit(
            [direct[r["key"]] for r in qualified]+anchors,[r["label"][0] for r in qualified]+anchors,
            sample_weight=[1]*len(qualified)+[2]*11)
        if freeze:
            manifest={"version":1,"fit_keys":sorted(r["key"] for r in train),
                      "used_groups":sorted({r["group"] for r in train}),
                      "model":[v.tolist() for v in model],
                      "calibration_x":calibration.X_thresholds_.tolist(),"calibration_y":calibration.y_thresholds_.tolist(),
                      "fit_digest":digest([(r["key"],r["text"],r["label"],encode(r)["x"]) for r in train])}
            dest=HERE/"intake"/"locked-marked-only.json"
            if not dest.exists():
                write(dest,manifest)
            elif read(dest)!=manifest:
                raise ValueError("Fitting changed since the candidate was locked.")
        results={"logic":[],"routed":[]}
        for r,p in zip(test,initial,strict=True):
            results["logic"].append(p)
            n=int(floor(float(calibration.predict([direct[r["key"]]])[0])+.5)) if full(r) else p["prediction"]
            results["routed"].append({**p,"prediction":n})
        return results
    grouped=[fit(a,b) for a,b in folds(dev)]
    fixed=fit(dev,held,freeze="--freeze" in sys.argv); oldkeys={r["key"] for r in archive}
    for mode,outside in fixed.items():
        rows=choose_unseen([p for part in grouped for p in part[mode]],outside,set(roles))
        result={"summary":metric(rows),"point_marks_only":metric([r for r in rows if r["label"][0]==r["label"][1]]),
                "evaluated_annotated_only":metric([r for r in rows if roles[r["id"]] in allowed]),
                "fit_keys":[r["key"] for r in dev if eligible(r)],"strata":stratified_metrics(rows),
                "scores":rows,"archive":audit_archived([r for r in rows if r["id"] in oldkeys])}
        suffix="-pre-intake" if historical_only else ""
        write(HERE/f"marked-only-{mode}{suffix}.json",result)
        print(mode,len(result["fit_keys"]),result["summary"],result["evaluated_annotated_only"],result["archive"]["controls"])


if __name__=="__main__":
    main()
