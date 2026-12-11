"""Offline research entry point for the frozen, annotated-only candidate."""
import argparse
import math
from pathlib import Path
import numpy as np
from expanded_replay import HERE
from analytical import WEIGHTS,infer_structured
from examiner import V20,submission
from reader import local_server
from score_inputs import apply,digest,extract_batch,read,write
from discourse import assess
from message_evidence import document


def main(input_paths,dest):
    lock=read(HERE/"intake/locked-marked-only.json")
    raw=[read(p) for p in input_paths]
    if any(set(r)-{"key","id","text","task","group"} for r in raw) or len({r["key"] for r in raw})!=len(raw):
        raise ValueError("Use unique unlabeled manuscript records.")
    partial=[r for r in raw if not r["task"].get("brief")]
    features={r["key"]:r for r in extract_batch(partial,{})} if partial else {}
    model=[np.array(v) for v in lock["model"]]
    results=[]
    with local_server("vulkan",V20/"tools"/WEIGHTS,HERE/"marked-only-reader.log",context_size=2048) as (s,url):
        for row in raw:
            if row["task"].get("brief"):
                review=infer_structured(s,url,submission(row,{}))
                pred=math.floor(float(np.interp(review["scores"][0],lock["calibration_x"],lock["calibration_y"]))+.5)
            else:
                base=features[row["key"]]
                doc=document(base,{})
                review=assess(s,url,doc)
                ok=all(1<=review[k]<=len(doc["sentences"]) for k in ("from_sentence","to_sentence"))
                base["x"] += [1-(review["severity"] if ok else 0)/3,review["development"]/3]
                pred=apply([base],model)[0]["prediction"]
            results.append({"key":row["key"],"prediction":pred,"review":review,
                            "input_sha256":digest([row["task"],row["text"]]),"in_fit":row["key"] in lock["fit_keys"],
                            "group_in_fit":row.get("group") in lock["used_groups"]})
            print(row["key"],pred,flush=True)
    write(dest,{"frozen_model":digest(lock),"predictions":results})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("output",type=Path);p.add_argument("input",type=Path,nargs="+")
    a=p.parse_args()
    if a.output.resolve() in {v.resolve() for v in a.input} or a.output.exists():
        raise ValueError("Save a new result file.")
    main(a.input,a.output)
