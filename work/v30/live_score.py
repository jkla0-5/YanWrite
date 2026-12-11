"""Score new practical-writing submissions using local readers and the candidate gate."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from replay_gate import HERE, manuscript_findings
from score_upper_band import main as score_incumbent
from communicative import LocalReader, MODEL, local_server, spans
from action_evidence import verify
from grade import reviewed_direction
from confirmation import confirm
from evidence_gate import select


def score_files(files):
    cases = {}
    for file in files:
        row = json.loads(file.read_text('utf8'))
        if set(row) - {'key','id','group','task','text'} or row['key'] in cases:
            raise ValueError('Use unique, unmarked submissions in the existing offline input format')
        cases[row['key']] = row
    evidence = {}
    with local_server('vulkan',MODEL,HERE/'live-reader.log',context_size=5120) as (session,address):
        reader = LocalReader(session,address)
        for key,case in cases.items():
            text = case['text']
            answer = reader.examine(case['task'],text)
            evidence[key] = confirm(reader,reviewed_direction(verify(answer,text,spans)),text)
    with TemporaryDirectory(dir=HERE) as tmp:
        path = Path(tmp)/'incumbent.json'
        score_incumbent(files,path)
        baseline = {r['key']:r['prediction'] for r in json.loads(path.read_text('utf8'))['predictions']}
    if baseline.keys() != cases.keys():
        raise ValueError('The offline incumbent did not score every manuscript')
    top_cases = {k:v for k,v in cases.items() if baseline[k]>=9}
    findings = manuscript_findings(top_cases) if top_cases else {}
    output = []
    for key in cases:
        answer = evidence[key]
        issues = findings.get(key,[])
        chosen = select(baseline[key],answer,issues,allow_recoverable=True)
        output.append({'id':key,'prediction':chosen.score,'band':[chosen.low,chosen.high],
                       'incumbent':baseline[key],'reasons':chosen.reasons,'grammar':issues,'evidence':answer})
    return output


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    parser.add_argument('submissions',nargs='+',type=Path)
    args = parser.parse_args()
    if args.destination.exists():
        parser.error('Choose a new destination for the local scoring results')
    scores = score_files(args.submissions)
    with args.destination.open('x',encoding='utf8') as output:
        json.dump(scores,output,ensure_ascii=False,indent=2)
        output.write('\n')
    print([(r['id'],r['incumbent'],r['prediction']) for r in scores])


if __name__ == '__main__':
    main()
