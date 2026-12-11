"""Prepare and score the independent year holdout without passing marks to inference."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from importlib.metadata import version
import json
from math import isfinite
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
BASE=HERE.parent/'v30'
sys.path.insert(0,str(BASE))
from replay_gate import load_cases
from benchmarks.evaluate import score_pairs

FORMAT='yanwrite-blind-v1'
BANDS=('low','middle','high')
V32='v32-scope-and-band'


def load(path):
    return json.loads(path.read_text('utf-8-sig'))


def digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def put_new(path, data):
    with path.open('x',encoding='utf8') as dest:
        json.dump(data,dest,ensure_ascii=False,indent=2,allow_nan=False)
        dest.write('\n')


def grade_ok(value):
    return type(value) in (int,float) and isfinite(value) and 0<=value<=10


def band(value):
    return 'low' if value<=3 else 'high' if value>=9 else 'middle'


def words(raw):
    return tuple(re.findall(r'[\w]+',raw.casefold()))


def fingerprint(raw):
    return digest(words(raw))


def shingles(raw):
    tokens=words(raw)
    return {tokens[i:i+5] for i in range(max(0,len(tokens)-4))}


def overlaps(a,b):
    return bool(a and b) and len(a&b)/len(a|b)>=.90


def genuine(rating):
    return (isinstance(rating,dict) and grade_ok(rating.get('score')) and all(
        isinstance(rating.get(k),str) and rating[k].strip()
        for k in ('teacher_code','identity_evidence','score_evidence')))


def inspect(intake, archive, prior_years):
    rows=intake['papers']
    candidates=intake['years']
    if (len(candidates)!=3 or len(set(candidates))!=3 or any(type(y) is not int or y<2000 for y in candidates)):
        raise ValueError('Declare three distinct exam years')
    if used_years:=set(candidates)&prior_years:
        raise ValueError(f'Historical development graded material from these exam years: {sorted(used_years)}')
    audit=intake.get('year_audit')
    if not isinstance(audit,dict) or set(audit)!=set(map(str,candidates)) or not all(
        isinstance(note,str) and note.strip() for note in audit.values()
    ):
        raise ValueError('Give a private exposure-audit record for each year')
    existing={(fingerprint(case['text']),fingerprint(case['task'].get('brief',''))) for case in archive.values()}
    existing_text={text for text,_ in existing}
    existing_prompts={prompt for _,prompt in existing}
    historical=[shingles(case['text']) for case in archive.values()]
    tally=Counter()
    target_endpoints=Counter()
    second=0
    seen=set()
    current=[]
    for i,row in enumerate(rows,1):
        year=row.get('year')
        if type(year) is not int or year not in candidates or row.get('exam') not in ('I','II','unified') or row.get('original_state')!='unrevised':
            raise ValueError(f'Paper {i} is missing an eligible exam or unrevised manuscript confirmation')
        if not all(isinstance(row.get(k),str) and row[k].strip() for k in (
            'prompt','prompt_source','text','manuscript_source','manuscript_evidence')) or not genuine(row.get('rating')):
            raise ValueError(f'Paper {i} is missing original prompt, manuscript or teacher evidence')
        mark=row['rating']['score']
        b=band(mark)
        text_id=fingerprint(row['text'])
        sh=shingles(row['text'])
        if not sh or text_id in existing_text or text_id in seen or any(overlaps(sh,x) for x in historical+current):
            raise ValueError(f'Paper {i} is duplicated or nearly identical to earlier material')
        if fingerprint(row['prompt']) in existing_prompts:
            raise ValueError(f'Paper {i} uses a task already present in historical development')
        seen.add(text_id)
        current.append(sh)
        tally[year,b]+=1
        if 2<=mark<=3 or 9<=mark<=10:
            target_endpoints[b]+=1
        if 'second_rating' in row:
            other=row['second_rating']
            if (not genuine(other) or other['teacher_code']==row['rating']['teacher_code']
                    or other['score_evidence']==row['rating']['score_evidence']):
                raise ValueError(f'Paper {i} cannot count as independently double rated')
            second+=1
    return {'n':len(rows),'double_rated':second,'target_endpoints':dict(target_endpoints),
            'counts':{year:{b:tally[year,b] for b in BANDS} for year in sorted(candidates)},
            'missing':{year:{b:max(0,4-tally[year,b]) for b in BANDS} for year in sorted(candidates)},
            'full':len(rows)==36 and all(tally[y,b]==4 for y in candidates for b in BANDS)}


def historical_inputs():
    from replay_gate import PREVIOUS
    archive,fixtures=load_cases()
    reference=load(PREVIOUS/'benchmarks/reference.json')['fixed_92']
    years={r['year'] for r in reference if type(r['year']) is int}
    years.update(int(r['group']) for r in reference if re.fullmatch(r'20\d\d',str(r['group'])))
    for case in [*archive.values(),*fixtures.values()]:
        year=case['task'].get('year')
        if type(year) is int:
            years.add(year)
    # Earlier reference articles are included for manuscript de-duplication.
    # Question-bank presence alone does not establish year-level tuning.
    seen={}
    for path in sorted((HERE.parent/'v22/source-review/reported-inputs').glob('*.json')):
        row=load(path)
        seen[row['key']]=row
    years.add(2019)  # Earlier local student scans and score attachments were opened.
    return archive|fixtures|seen,years


def verify_freeze(path):
    expected=load(path)
    name=expected.get('candidate','v30-localized-grammar')
    common={'work/v29/freeze.json'}
    if name==V32:
        required=common|{'work/v30/freeze.json','work/v32/writing.py','work/v32/scope_and_band.py',
                         'work/v32/replay-report.json','work/v32/credit_probe.py','work/v32/credit-probe.json','work/v31/holdout.py',
                         'work/v19/tools/Qwen3-4B-Instruct-2507-Q4_K_M.gguf','work/v20/tools/Qwen3.5-9B-Q4_K_M.gguf'}
        report='work/v32/replay-report.json'
        mode='confirmed-credit'
    elif name=='v30-localized-grammar':
        required=common|{'work/v30/live_score.py','work/v30/evidence_gate.py',
                         'work/v30/confirmation.py','work/v30/gate-report.json'}
        report='work/v30/gate-report.json'
        mode='localized-grammar'
    else:
        raise ValueError('This holdout runner does not recognize the frozen candidate')
    files=expected['file_sha256']
    if not required<=files.keys():
        raise ValueError('The freeze does not identify the live scorer and its development gate')
    checked={}
    def check_map(files):
        for name, checksum in files.items():
            target=(ROOT/name).resolve()
            if not target.is_relative_to(ROOT) or not target.is_file():
                raise ValueError(f'Missing or invalid frozen dependency: {name}')
            if target not in checked:
                with target.open('rb') as file:
                    checked[target]=file_digest(file,'sha256').hexdigest()
            if checked[target]!=checksum:
                raise ValueError(f'Frozen dependency changed: {name}')
    check_map(files)
    check_map(load(ROOT/'work/v29/freeze.json')['file_sha256'])
    if name==V32:
        check_map(load(ROOT/'work/v30/freeze.json')['file_sha256'])
        node=subprocess.run(['node','--version'],check=True,capture_output=True,text=True,timeout=8).stdout.strip()
        actual={'python':platform.python_version(),'node':node,
                'python_packages':{k:version(k) for k in ('numpy','scipy','scikit-learn','requests','onnxruntime','tokenizers')}}
        if expected['runtime']!=actual:
            raise ValueError('The Python or Node inference environment differs from the frozen run')
    gate=load(ROOT/report)['acceptance'][mode]
    if not gate['accepts_replacement']:
        raise ValueError('The scorer has not passed its development acceptance gate')
    return digest(expected)


def make_packets(intake,counts,freeze_hash):
    if not counts['full']:
        raise ValueError('A full holdout requires four original papers in each year and band')
    records=[]
    labels={}
    for row in intake['papers']:
        key=uuid4().hex
        records.append({'key':key,'task':{'type':'small','brief':row['prompt'],'points':[]},'text':row['text']})
        labels[key]={k:v for k,v in row.items() if k not in ('text','prompt')}
    key={'nonce':uuid4().hex,'format':FORMAT,'labels':labels,'coverage':counts,
         'year_audit':intake['year_audit'],'frozen_candidate':freeze_hash}
    records.sort(key=lambda row:row['key'])
    packet={'format':FORMAT,'frozen_candidate':freeze_hash,'key_commitment':digest(key),'records':records}
    return packet,key


def check_packet(packet):
    if set(packet)!= {'format','frozen_candidate','key_commitment','records'}:
        raise ValueError('Unexpected fields in the blind scoring packet')
    records=packet['records']
    if packet['format']!=FORMAT or len(records)!=36 or len({r['key'] for r in records})!=36:
        raise ValueError('Unrecognized or incomplete scoring packet')
    if any(set(r)!= {'task','key','text'} or set(r['task'])!= {'type','brief','points'}
           or r['task']['type']!='small' or r['task']['points']!=[] for r in records):
        raise ValueError('The scoring packet contains fields outside the blind input format')


def evaluate(packet,key,predictions):
    check_packet(packet)
    if (digest(key)!=packet['key_commitment'] or digest(packet)!=predictions['packet_sha256']
            or packet['frozen_candidate']!=key['frozen_candidate']
            or packet['frozen_candidate']!=predictions['frozen_candidate']):
        raise ValueError('Packet, private grading key, or frozen scorer differs from the committed run')
    rows=predictions['scores']
    marks={r['id']:r['prediction'] for r in rows}
    if (len(rows)!=len(marks) or marks.keys()!=key['labels'].keys()
            or marks.keys()!={r['key'] for r in packet['records']}
            or any(type(value) is not int or not grade_ok(value) for value in marks.values())):
        raise ValueError('Missing, duplicate or invalid predictions')
    joined=[]
    buckets=defaultdict(list)
    by_source=defaultdict(list)
    prompts={r['key']:r['task']['brief'] for r in packet['records']}
    for identifier, mark in marks.items():
        rated=key['labels'][identifier]
        reference=rated['rating']['score']
        error=mark-reference
        buckets[rated['year'],band(reference)].append(error)
        by_source[rated['manuscript_source']].append(error)
        joined.append({'id':identifier,'year':rated['year'],'reference':reference,'prediction':mark,'signed_error':error,
                       'second_reference':rated.get('second_rating',{}).get('score')})
    def stats(values):
        return {'n':len(values),'within_one':sum(abs(x)<=1 for x in values),'over_two':sum(abs(x)>2 for x in values),
                'max_error':max(map(abs,values)),'mae':sum(map(abs,values))/len(values),'bias':sum(values)/len(values)}
    pairs=score_pairs([{
        **r,'reference':[r['reference'],r['reference']],
        'task_key':(r['year'],key['labels'][r['id']]['exam'],fingerprint(prompts[r['id']])),
        'source_page':key['labels'][r['id']]['manuscript_source'],
        'source_family':key['labels'][r['id']]['manuscript_source'],
    } for r in joined])
    second=[r['prediction']-r['second_reference'] for r in joined if r['second_reference'] is not None]
    return {'scope':'independent holdout as attested by the collectors', 'coverage':key['coverage'],
            'all':stats([r['signed_error'] for r in joined]),'year_and_band':{
                str(year):{b:stats(buckets[year,b]) for b in BANDS} for year in sorted({r['year'] for r in joined})},
            'by_source':{k:stats(v) for k,v in sorted(by_source.items())},'records':joined,
            'same_prompt_pairs':pairs,'second_rating_overlap':stats(second) if second else None}


def main():
    parser=ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    summary=sub.add_parser('inspect')
    summary.add_argument('intake',type=Path)
    separate=sub.add_parser('seal')
    for name in ('intake','freeze','packet','private_key'):
        separate.add_argument(name,type=Path)
    run=sub.add_parser('score')
    for name in ('freeze','packet','predictions'):
        run.add_argument(name,type=Path)
    end=sub.add_parser('evaluate')
    for name in ('packet','private_key','predictions','report'):
        end.add_argument(name,type=Path)
    args=parser.parse_args()
    if args.command in ('inspect','seal'):
        intake=load(args.intake)
        coverage=inspect(intake,*historical_inputs())
        print(json.dumps(coverage,ensure_ascii=False))
        if args.command=='seal':
            if args.packet.resolve()==args.private_key.resolve() or args.packet.exists() or args.private_key.exists():
                parser.error('Choose different, empty output paths for the scoring packet and private key')
            packet,key=make_packets(intake,coverage,verify_freeze(args.freeze))
            put_new(args.private_key,key)
            put_new(args.packet,packet)
    elif args.command=='score':
        freeze=verify_freeze(args.freeze)
        packet=load(args.packet)
        check_packet(packet)
        if freeze!=packet['frozen_candidate'] or args.predictions.exists():
            parser.error('Use the committed scorer and a new predictions path')
        if load(args.freeze).get('candidate')==V32:
            sys.path.insert(0,str(ROOT/'work/v32'))
            from writing import score_files
        else:
            from live_score import score_files
        with TemporaryDirectory() as temp:
            paths=[]
            for i,row in enumerate(packet['records']):
                path=Path(temp)/f'{i}.json'
                put_new(path,row)
                paths.append(path)
            scores=score_files(paths)
        if verify_freeze(args.freeze)!=freeze:
            raise ValueError('The scorer changed while the blind run was in progress')
        put_new(args.predictions,{'frozen_candidate':freeze,'packet_sha256':digest(packet),
                                  'scores':[{'id':r['id'],'prediction':r['prediction']} for r in scores]})
    else:
        report=evaluate(load(args.packet),load(args.private_key),load(args.predictions))
        put_new(args.report,report)


if __name__=='__main__':
    main()
