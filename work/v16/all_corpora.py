from fit_all import *
from semantics import Entailment,evidence
import calibrate
built={t['id']:t for t in load(p/'builtin-tasks.json')}
def signal_runner():
 src=(p/'target.py').read_text('utf8').replace('x:calibrationSignals(r.text,task,result)','x:calibrationSignals(r.text,task,result),flags:result.features,rev:!!readerEvidence(r.text,task).reversal,conflicts:readerEvidence(r.text,task).conflicts.length,checks:next.checks')
 ns={'__name__':'derive'};exec(src,ns);return ns['run']
runner=signal_runner()
def extract(records):
    m=Entailment(p/'nli')
    signals=runner(records,load(p/'final-model.json'));out=[]
    for r,z in zip(records,signals):
        t=r.get('task') or built[r['id']]
        ev,s=evidence(m,r['text'],[q['label'] for q in t['points']])
        a=z['x'];f=z['flags'];w=f['wordCount']
        checked=sum(q['matched'] for q in z['checks'])/max(1,len(z['checks']))
        base=z['old']+2*max(0,checked-f['coverage'])
        # Several spelling issues shouldn't erase independently evidenced completion of the task.
        if checked==1 and min(s[:2])>=.7 and not(z['rev'] or f['toneSignals'] or f['audienceConflict'] or z['conflicts'] or f['missingIntent']) and w>=75 and f['groundedSentences']>=2:
            base=max(base,7.0)
        cap=10
        if f['missingIntent'] or z['rev'] or z['conflicts'] or w<55 or f['promptCopiedWords']>=12:cap=min(cap,z['old'])
        if f['audienceConflict'] or f['toneSignals']>=2:cap=min(cap,6)
        if f['toneSignals']==1:cap=min(cap,8)
        if checked<1:cap=min(cap,z['old'])
        if a[20]>=2:cap=min(cap,4 if checked<1 else 6)
        if z['old']==0:cap=0
        features=[a[0],a[1],a[9],a[10],a[13],a[14],a[16],a[17],*s,checked,a[20],min(1,w/100),f['formatRate'],f['clauseRatio'],min(3,f['groundedSentences'])]
        item=dict(key=r['key'],source=r['url'],x=features,base=base,cap=cap,old=z['old'])
        try:item.update(group=group(r),low=label(r)[0],high=label(r)[1])
        except (KeyError,TypeError):pass
        out.append(item)
    return out
if __name__=='__main__':
    all_rows=[r for r in rows if r['key']!='ch180110'];derived=extract(all_rows)
    trained=[r for r in derived if r['key'] not in ['2018-small','ch180102']]
    dump(p/'training.json',trained); model,oof=calibrate.refit(trained)
    dump(p/'fitted.json',model); dump(p/'group-predictions.json',oof)
    cv={r['key']:r['prediction'] for r in oof}
    scores=[]
    for r in derived:
        method='历史错例复测' if r['key'] not in cv else ('整年留出复核' if r['group'].isdigit() else '同类书信留出复核')
        pred=cv.get(r['key'],calibrate.predict(r,model))
        scores.append(dict(key=r['key'],group=r['group'],split=method,low=r['low'],high=r['high'],old=r['old'],estimate=pred,source=r['source']))
    dump(p/'semantic-results.json',scores)
    sha=lambda n:hashlib.sha256((p/n).read_bytes()).hexdigest()
    files=['all_corpora.py','semantics.py','calibrate.py','fitted.json','training.json','nli/model_quantized.onnx','nli/vocab.txt','target.py','score.js','fluency.js','signals.js','final-model.json','transfer.json','stable-transfer.json','jf.json','lex.json']
    dump(p/'sealed.json',{k:sha(k) for k in files})
    for r in scores:
        if r['group'].isdigit() or r['split']=='历史错例复测' or r['key'] in ['dio45572-0','dio45576-0']:print(r['key'],r['low'],r['high'],r['estimate'])
