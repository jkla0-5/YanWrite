"""Run the same communication reader on the checked development records and regressions."""
import argparse
import json
from pathlib import Path
import sys

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'v24'))
from refit_incumbent import prepare, WORK, read, write
from communicative import LocalReader, MODEL, local_server, signature, fingerprint, task_input
from grade import grade_submission

def load_cases():
    dev,held=prepare(True)
    bank={r["id"]:r for r in read(WORK/'v16/builtin-tasks.json')}
    archive={r["key"]:{"task":r.get("task") or bank[r["id"]],"text":r["text"]} for r in dev+held}
    tests={p.stem:read(p) for p in sorted((WORK/'v25/decision-check-inputs').glob('*.json'))}
    tests.update({p.stem:read(p) for p in sorted((D/'behavior-inputs').glob('*.json'))})
    conflict=read(WORK/'v28/conflict-mobile/inputs/complaint.json')
    return archive,tests|{conflict["key"]:conflict}

def run():
    ap=argparse.ArgumentParser();ap.add_argument("--probe",action="store_true");args=ap.parse_args()
    archive,tests=load_cases(); merged=tests|archive
    path=D/'evidence-replay.ndjson'
    existing={r["id"]:r for r in map(json.loads,path.read_text('utf8').splitlines())} if path.exists() else {}
    version=signature()
    def sig(k):return fingerprint([version,task_input(merged[k]["task"]),merged[k]["text"]])
    if any(k in merged and sig(k)!=r["input_sha256"] for k,r in existing.items()):
        raise ValueError("Some saved scores use different model prompts")
    high=["dio45585","dio45581-0","dio45584-0","ch180128","2009-8","2009-10"]
    keyset=list(tests)+high if args.probe else list(tests)+high+[x for x in archive if x not in high]
    waiting=[k for k in keyset if k not in existing]
    if waiting:
        seen={(r['input_sha256']):r['evidence'] for k,r in existing.items()}
        with local_server("vulkan",MODEL,D/'runtime-model.log',context_size=5120) as (session,url):
            reader=LocalReader(session,url)
            for k in waiting:
                key=sig(k);r=merged[k]
                try:
                    evidence=seen.get(key) or reader.examine(r["task"],r["text"])
                except Exception as exc:
                    print(k,"EVIDENCE_ERROR",type(exc).__name__,str(exc)[:500],flush=True)
                    continue
                seen[key]=evidence
                row={"id":k,"input_sha256":key,"evidence":evidence}
                existing[k]=row
                with path.open('a',encoding='utf8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
                result=grade_submission(evidence,r['text'])
                print(k,result['prediction'],[x['status'] for x in evidence['requirements']],
                      evidence['tone']['status'],flush=True)
    for k in keyset:
        if k not in existing:
            print('Missing',k,flush=True)
    if not args.probe and not set(archive).issubset(existing):
        raise ValueError("Replay remains incomplete")

def assemble():
    archive,tests=load_cases()
    records=archive|tests
    version=signature()
    path=D/'evidence-replay.ndjson'
    rows=[json.loads(line) for line in path.read_text('utf8').splitlines()]
    evidence={row['id']:row for row in rows}
    if len(evidence)!=len(rows):
        raise ValueError('Duplicate replay evidence IDs')
    keys=set(archive)|{key for key in tests if key.startswith('conflict-mobile')}
    if missing:=keys.difference(evidence):
        raise ValueError(f'Missing scoring evidence: {sorted(missing)}')
    for key in keys:
        case=records[key]
        expected=fingerprint([version,task_input(case['task']),case['text']])
        if evidence[key]['input_sha256']!=expected:
            raise ValueError(f'Stale scoring evidence: {key}')
    for rubric,path_name in [('rubric','replay-predictions.jsonl'),('conservative','conservative-predictions.jsonl'),
                             ('direction','direction-predictions.jsonl')]:
        dest=D/path_name
        with dest.open('w',encoding='utf8') as output:
            for key in sorted(keys):
                score=grade_submission(evidence[key]['evidence'],records[key]['text'],rubric)
                output.write(json.dumps({'id':key,**score},ensure_ascii=False)+'\n')


def main():
    if sys.argv[1:]==['--assemble']:
        assemble()
    else:
        run()
        if '--probe' not in sys.argv[1:]:
            assemble()

if __name__=="__main__":main()
