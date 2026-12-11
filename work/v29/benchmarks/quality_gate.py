"""Check development acceptance without using the sealed cohort."""
from json import loads, dumps
from pathlib import Path

HERE=Path(__file__).resolve().parent


def compare(candidate,baseline,behavior):
    now,old=candidate['overall'],baseline['overall']
    gates={
        'within_one': now['within_one']>=old['within_one'],
        'mae': now['mae']<=old['mae'],
        'over_two': now['over_two']<=old['over_two'],
        'max_error': now['max_error']<=old['max_error'],
    }
    for band in ('low','high'):
        new_band,old_band=candidate['by_band'][band],baseline['by_band'][band]
        gates[band+'_within_one']=new_band['within_one']>=old_band['within_one']
        gates[band+'_absolute_bias']=abs(new_band['signed_bias'])<=abs(old_band['signed_bias'])
    new_pairs,old_pairs=(x['same_task_pairs']['overall'] for x in (candidate,baseline))
    gates['same_task_order']=new_pairs['correct_order']>=old_pairs['correct_order']
    gates['same_task_gap_mae']=new_pairs['gap_mae']<=old_pairs['gap_mae']
    gates['behaviors']=len(behavior)==13 and all(q['status']=='pass' for q in behavior)
    return {'accepts_replacement':all(gates.values()),'checks':gates,
            'all_historical_within_one':now['all_within_one']}


def main():
    diagnostics=loads((HERE.parent/'diagnostics.json').read_text('utf8'))
    outcomes={}
    for mode,file in (('rubric','candidate-report.json'),('conservative','conservative-report.json'),('direction','direction-report.json')):
        results=loads((HERE/file).read_text('utf8'))['results']
        behavior=diagnostics['checks'] if mode=='rubric' else diagnostics['alternatives'][mode]
        outcomes[mode]=compare(results['candidate']['fixed_92'],results['original_baseline']['fixed_92'],behavior)
    serialized=dumps(outcomes,ensure_ascii=False,indent=2)+'\n'
    (HERE/'quality-gate.json').write_text(serialized,'utf8')
    print(serialized)


if __name__=='__main__':
    main()
