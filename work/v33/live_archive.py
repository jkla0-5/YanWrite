"""Resume an unlabeled replay of the frozen production scorer on its 92 historical cases."""
from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from sealed import HERE,digest,load,put_new,score_files,verified
from replay_gate import load_cases
from benchmarks.evaluate import score
from benchmarks.quality_gate import compare


ROOT=HERE.parents[1]
CHECKPOINT=HERE/'live-archive.ndjson'
REFERENCE=HERE.parent/'v29/benchmarks/reference.json'
DEPLOYED_LOCKS=HERE.parent/'v22/intake'
PRIORITY=('当选主席','2018-small','2009-8','2009-10','dio45584-0','ch180128','dio45581-0','dio45585')


def build_inputs(freeze):
    historical,fixtures=load_cases()
    reference=load(REFERENCE)
    fixed={r['id']:r['text_sha256'] for r in reference['fixed_92']}
    extras={reference['supplements']['same_manuscript_4_6']['key']}
    if fixed.keys()!=historical.keys() or not extras<=fixtures.keys():
        raise ValueError('The fixed historical cohort differs from the read-only reference manifest')
    records={}
    all_rows=historical|fixtures
    for identifier in sorted(fixed.keys()|extras):
        row=all_rows[identifier]
        if identifier in fixed and sha256(row['text'].encode('utf8')).hexdigest()!=fixed[identifier]:
            raise ValueError(f'Historical manuscript changed: {identifier}')
        submission={'key':digest([freeze,identifier])[:24],
                    'task':{**row['task'],'type':'small','points':row['task'].get('points') or []},
                    'text':row['text']}
        records[identifier]=submission
    return reference,records


def read_results(freeze,records,checkpoint_path=CHECKPOINT):
    checkpoint={}
    if not checkpoint_path.is_file():
        return checkpoint
    for line in checkpoint_path.read_text('utf8').splitlines():
        row=json.loads(line)
        key=row['id']
        if key in checkpoint or key not in records or row['freeze']!=freeze or row['input_sha256']!=digest(records[key]):
            raise ValueError(f'Duplicate, stale, or unexpected checkpoint record: {key}')
        checkpoint[key]=row
    return checkpoint


def assert_quotes(result,text):
    evidence=result['evidence']
    parts=['purpose','audience','tone','language','organization','specificity']
    quoted=[evidence[k] for k in parts]+evidence['requirements']+evidence['observations']
    quotes=[q for p in quoted for q in p.get('quotes',[])]
    quotes.extend(t['quote'] for t in evidence.get('transactions',[]))
    if any(text[q['start']:q['end']]!=q['text'] for q in quotes):
        raise ValueError('Production scorer cited an invalid original span')
    return len(quotes)


def compact(identifier,freeze,submission,result):
    n=assert_quotes(result,submission['text'])
    return {'id':identifier,'freeze':freeze,'input_sha256':digest(submission),
            'incumbent':result['incumbent'],'prediction':result['prediction'],
            'band':result['decision']['range'],'reasons':result['decision']['reasons'],
            'quotes_verified':n,'prompt_status':result['evidence']['prompt']['status'],
            'evidence':result['evidence']}


def compute(group,records,freeze,*,scorer=score_files,checkpoint_path=CHECKPOINT):
    with TemporaryDirectory() as directory:
        paths=[]
        for i,identifier in enumerate(group):
            path=Path(directory)/f'{i:03}.json'
            put_new(path,records[identifier])
            paths.append(path)
        predictions=scorer(paths)
    actual={r['id']:r for r in predictions}
    if len(actual)!=len(group) or actual.keys()!={records[i]['key'] for i in group}:
        raise ValueError('Production scorer did not return one result per manuscript')
    completed=[compact(key,freeze,records[key],actual[records[key]['key']]) for key in group]
    existing=read_results(freeze,records,checkpoint_path)
    if existing.keys()&set(group):
        raise ValueError('Checkpoint was updated by a different scoring process')
    output=NamedTemporaryFile(mode='w',encoding='utf8',dir=checkpoint_path.parent,delete=False)
    scratch=Path(output.name)
    try:
        with output:
            for row in [*existing.values(),*completed]:
                output.write(json.dumps(row,ensure_ascii=False)+'\n')
        scratch.replace(checkpoint_path)
    finally:
        scratch.unlink(missing_ok=True)
    for row in completed:
        print('LIVE',row['id'],row['incumbent'],row['prediction'],row['quotes_verified'],flush=True)
    return completed


def fit_coverage(fixed):
    core=set(load(DEPLOYED_LOCKS/'locked-marked-only.json')['fit_keys'])
    upper=set(load(DEPLOYED_LOCKS/'locked-upper-band.json')['fit_keys'])
    return {'in_base_fit':len(core&fixed),'in_upper_band_fit':len(upper&fixed),
            'in_either_fit':len((core|upper)&fixed),'in_both_fits':len(core&upper&fixed)}


def summarize(reference,checkpoint):
    fixed={r['id'] for r in reference['fixed_92']}
    previous=load(HERE/'report.json')
    historical=previous['records']
    base={r['id']:r['baseline_prediction'] for r in reference['fixed_92']}
    covered=[r for r in reference['fixed_92'] if r['id'] in checkpoint]
    fit=fit_coverage(fixed)
    subset={r['id']:{'predicted':checkpoint[r['id']]['prediction'],'historical':historical[r['id']],
                     'incumbent':checkpoint[r['id']]['incumbent'],'historical_incumbent':base[r['id']],
                     'reference':r['reference']} for r in covered}
    differing={key:r for key,r in subset.items() if r['predicted']!=r['historical']}
    observed={'scope':'completed historical cases only; variable cohort size','completed':len(covered),
              'expected':len(fixed),'same_as_historical':len(covered)-len(differing),
              'differences_when_incumbent_unchanged':sum(r['incumbent']==r['historical_incumbent'] for r in differing.values()),
              'fixed_cohort_fit_overlap':fit,'different':differing,'includes_supplement':bool(checkpoint.keys()-fixed)}
    (HERE/'live-archive-progress.json').write_text(json.dumps(observed,ensure_ascii=False,indent=2)+'\n','utf8')
    if not fixed<=checkpoint.keys():
        print('Progress',len(covered),'/',len(fixed),'historical papers;',len(differing),'differ from historical replay',flush=True)
        return
    actual={k:r['prediction'] for k,r in checkpoint.items()}
    measured=score(reference,actual)
    dual=reference['supplements']['same_manuscript_4_6']
    original=score(reference,{**base,dual['key']:dual['historical_prediction']})
    numerical_checks=compare(measured['fixed_92'],original['fixed_92'],[])['checks']
    numerical_checks.pop('behaviors')
    data={'scope':'historical development, frozen deployment pipeline',
          'fixed_cohort_fit_overlap':fit,
          'historical_scoring_comparison':previous['results']['fixed_92']['overall'],
          'deployment_results':measured,
          'numeric_development_gate':numerical_checks,'numeric_development_gate_pass':all(numerical_checks.values()),
          'behavior_scope':'previous fixtures are separate; 92 papers alone do not retest all interactive variants',
          'same_as_historical_replay':sum(actual[k]==historical[k] for k in fixed),
          'different':differing}
    (HERE/'live-archive-report.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n','utf8')
    with (ROOT/'outputs/考研小作文-v33-实际链路92篇复测.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(['卷号','年份','来源','参考分下界','参考分上界','历史回放','实际基础估分','实际给分','分差','有向误差'])
        for row in measured['fixed_92']['records']:
            k=row['id']
            writer.writerow([k,row['year'],row['source_url'],*row['reference'],historical[k],
                             checkpoint[k]['incumbent'],actual[k],actual[k]-historical[k],row['signed_error']])
    print('Complete',data['same_as_historical_replay'],'same as recorded replay;',measured['fixed_92']['overall'],flush=True)


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('--batch-size',type=int,default=8)
    cli.add_argument('--status',action='store_true')
    args=cli.parse_args()
    if args.batch_size<1:
        cli.error('Choose a positive batch size')
    freeze=verified()
    reference,records=build_inputs(freeze)
    cache=read_results(freeze,records)
    if args.status:
        summarize(reference,cache)
        return
    rest=set(records)-set(PRIORITY)
    order=PRIORITY+tuple(sorted(rest,key=lambda k:records[k]['key']))
    waiting=[k for k in order if k not in cache]
    for offset in range(0,len(waiting),args.batch_size):
        chunk=waiting[offset:offset+args.batch_size]
        print('Batch',offset//args.batch_size+1,'of',(len(waiting)+args.batch_size-1)//args.batch_size,flush=True)
        for row in compute(chunk,records,freeze):
            cache[row['id']]=row
        summarize(reference,cache)
    if verified()!=freeze:
        raise ValueError('The frozen scorer changed during the replay')


if __name__=='__main__':
    main()
