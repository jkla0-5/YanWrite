"""Keep an observation's location distinct from the effect of the observed wording."""
from collections import Counter


DISPLAY = {'strength':'这句为相应交际内容提供正面证据',
           'polish':'这处可以优化表达，原意可辨',
           'local':'这句有局部表达问题，需结合上下文判断影响'}
LEGACY = ('妨碍主要交际','影响局部理解或表达')


def corrected(row):
    message = DISPLAY.get(row['kind'])
    if message and row.get('impact') in LEGACY:
        return {**row, 'impact':message}
    return row


def normalize(result):
    evidence = result['evidence']
    rows = evidence['observations']
    revised = [corrected(r) for r in rows]
    if all(first is second for first,second in zip(rows,revised)):
        return result
    return {**result,'evidence':{**evidence,'observations':revised}}


def check_archive():
    from serve_v39 import HERE
    from score_inputs import read, write
    fixed = {r['id'] for r in read(HERE.parent/'v29/benchmarks/reference.json')['fixed_92']}
    archive = read(HERE.parent/'v38/http-cohort-checkpoint.json')['outcomes']
    counts, affected = Counter(),set()
    for key in fixed:
        row = archive[key]
        revised = normalize(row)
        assert revised['prediction']==row['prediction'] and revised['band']==row['band']
        for a,b in zip(row['evidence']['observations'],revised['evidence']['observations'],strict=True):
            if a!=b:
                assert {**a,'impact':b['impact']}==b and b['impact']==DISPLAY[b['kind']]
                affected.add(key)
                counts[a['kind']]+=1
    write(HERE/'observation-impact-audit.json',{'fixed':len(fixed),'affected':len(affected),'counts':dict(counts),
          'score_changes':0,'example':normalize(archive['zhuwei-volunteer'])['evidence']['observations']})
    print(len(affected),'of',len(fixed),'had mislabeled effects',dict(counts))


if __name__=='__main__':
    check_archive()
