"""Apply the frozen register-sensitive high-band rule to new manuscripts through the offline readers."""
from pathlib import Path
from tempfile import TemporaryDirectory
from math import floor
import argparse
import unicodedata
import numpy as np

from expanded_replay import HERE
from score_marked_only import main as score_base
from message_evidence import document,measure,WEIGHTS
from minimal_edits import evaluate,match,signals
from register import CHOICES,GUIDE
from collect import body
from reader import compare,local_server
from score_inputs import extract_batch,read,write,digest


def main(paths,output):
    policy=read(HERE/"intake/locked-upper-band.json")
    if digest(read(HERE/"intake/locked-marked-only.json"))!=policy["base_digest"]:
        raise ValueError("Different base model.")
    originals={r["key"]:r for r in (read(p) for p in paths)}
    with TemporaryDirectory(dir=HERE) as tmp:
        basefile=Path(tmp)/"base.json"
        score_base(paths,basefile)
        records=read(basefile)["predictions"]
    selected=[]
    for record in records:
        raw=originals[record["key"]]
        grade=record["review"].get("scores",[0])[0]
        record["raw_grade"]=grade
        record["base_prediction"]=record["half_point"]=record["prediction"]
        if raw["task"].get("brief") and grade>=7 and str(grade) in policy["centers"]:
            selected.append(raw)
    if selected:
        cases=extract_batch(selected,{},backend="cpu")
        voices={}
        with local_server("cpu",log_name=HERE/"upper-tone.log") as (s,url):
            for case in cases:
                strengths=[]
                for low,high in CHOICES[1:]:
                    doc={"letter":case["text"]}
                    f=compare(s,url,doc,(low,high),rubric=GUIDE)
                    b=compare(s,url,doc,(high,low),rubric=GUIDE)
                    strengths.append((f+1-b)/2)
                voices[case["key"]]=strengths
        bykey={r["key"]:r for r in records}
        with local_server("vulkan",WEIGHTS,HERE/"upper-reader.log",context_size=4096) as (s,url):
            for case in cases:
                key=case["key"]; row=bykey[key]; x=case["x"]
                doc=document(case,{})
                points=measure(s,url,doc); n=len(doc["actions"])
                clear=sum(points[f"quality{i+1}"]==3 and points[f"sentence{i+1}"]>0 for i in range(n))/n if n else .5
                text=unicodedata.normalize("NFKC",body(case["text"])).strip()
                proposed=evaluate(s,url,text)
                vector=np.asarray([x[15],x[16],x[17],x[18],x[19],x[26],x[27],clear,*signals(text,match(text,proposed))])
                normalized=(vector-policy["mean"])/policy["scale"]
                shift=(normalized-policy["centers"][str(row["raw_grade"])])@policy["slope"]
                ornate,imposing=voices[key]
                new=float(np.clip(row["base_prediction"]+np.clip(shift,0,2)*(1-ornate)*(1-imposing),0,10))
                row.update(prediction=floor(new+.5),half_point=floor(2*new+.5)/2,continuous_estimate=new)
    write(output,{"model":digest(policy),"predictions":records})
    print([(r["key"],r["prediction"],r["half_point"]) for r in records])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path);p.add_argument("inputs",nargs="+",type=Path)
    args=p.parse_args()
    if args.output.exists() or args.output.resolve() in {f.resolve() for f in args.inputs}:
        raise ValueError("Save results in a new file.")
    main(args.inputs,args.output)
