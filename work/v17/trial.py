import json,sys,subprocess,tempfile
from pathlib import Path
import numpy as np
from scipy.optimize import lsq_linear
from collections import Counter
from blind_gate import fingerprint,write,read,RESERVED_YEARS
p=Path(__file__).resolve().parent
w=p.parent
sys.path.insert(0,str(w/'v16'))
from target import rows
from fit_all import label,group
from context_check import inspect_context
def features(records):
    base=(w/'v15/epub-check/EPUB/book.js').read_text('utf8').split('var y=e=>document')[0]
    js = [base,(w/'v16/signals.js').read_text('utf8'),(w/'v16/fluency.js').read_text('utf8'),
        'const frequency='+(w/'v16/lex.json').read_text('utf8')+';',
        (p/'numeric.js').read_text('utf-8-sig'),'''
        const records=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));
        for (const r of records){
          const task=r.task||re.find(t=>t.id===r.id);
          const result=ss(r.text,task,{references:[]});
          console.log(JSON.stringify({task, ...letterFeatures(r.text,task,result)}));
        }
        })();''']
    with tempfile.TemporaryDirectory(dir=p) as temp:
        f=Path(temp)
        (f/'signals.cjs').write_text('\n'.join(js),encoding='utf8')
        write(f/'inputs.json',[{k:r[k] for k in ('text','task','id') if k in r} for r in records])
        cp=subprocess.run(['node',str(f/'signals.cjs'),str(f/'inputs.json')],capture_output=True,encoding='utf8',check=True)
    result=[json.loads(line) for line in cp.stdout.splitlines()]
    for r,d in zip(records,result):
        c=inspect_context(r['text'],d.pop('task'))
        d['flag']['wrongPerson']=bool(c['audience_conflict'] or d['flag']['wrongPerson'])
        d['flag']['deadline_only']=bool(c['unmet_event_time'])
        if c['unmet_event_time']:d['x'][0]=min(d['x'][0],1-1/max(1,d['flag']['required']))
    return result
def solve(data,alpha):
    x=np.asarray([r['x'] for r in data])
    center=x.mean(axis=0); scale=np.maximum(x.std(axis=0),0.15)
    design=np.c_[np.ones(len(x)),np.clip((x-center)/scale,-3,3)]
    low,high=np.asarray([r['label'] for r in data]).T
    y=(low+high)/2
    bins=np.digitize(y,[3.5,6.5,8.5]);counts=Counter(bins)
    weights=np.sqrt([1/np.sqrt(counts[b]) for b in bins]);weights/=np.mean(weights)
    regularizer=np.diag([0]+[np.sqrt(alpha)]*x.shape[1])
    # Larger value denotes better completion in the first six signals. Separate language burdens cannot increase marks.
    bounds=([-np.inf]+[0]*6+[-np.inf]*8+[0],[np.inf]*7+[0]*8+[np.inf])
    for _ in range(12):
        coeff=lsq_linear(np.r_[design*weights[:,None],regularizer],np.r_[weights*y,np.zeros(x.shape[1]+1)],bounds=bounds).x
        y=np.clip(design@coeff,low,high)
    return dict(center=center.tolist(),scale=scale.tolist(),intercept=float(coeff[0]),coef=coeff[1:].tolist())
def score(r,m):
    flag=r['flag'];x=np.clip((np.asarray(r['x'])-m['center'])/m['scale'],-3,3)
    estimate=m['intercept']+np.asarray(m['coef'])@x
    cap=10
    if flag['wrongPerson'] or flag['deadline_only'] or flag['conflict']:cap=6
    if flag['missingIntent']:cap=min(cap,5)
    if flag['reversal']:cap=min(cap,3)
    if not flag['covered'] and flag['required']:cap=min(cap,5)
    if flag['words']<50:cap=min(cap,4)
    return min(cap,max(1,int(np.floor(estimate+.5)))) if flag['words']>=5 else 0
def build():
    excluded={'ch180110','2018-small','ch180102','ch180128','dio45584-0'}
    data=[]
    dev=[r for r in rows if r['key']!='ch180110']
    for r, feat in zip(dev,features(dev)):
        data.append(dict(id=r['key'],group=group(r),label=label(r),digest=fingerprint(r['text']),source=r['url'],**feat))
    fit=[r for r in data if r['id'] not in excluded and r['group']!='2009']
    assert not ({int(r['group']) for r in fit if r['group'].isdigit()} & RESERVED_YEARS)
    def compact(alpha):
        pred={}
        for g in {r['group'] for r in fit}:
            m=solve([r for r in fit if r['group']!=g],alpha)
            pred.update({r['id']:score(r,m) for r in fit if r['group']==g})
        error={r['id']:abs(pred[r['id']]-np.clip(pred[r['id']],*r['label'])) for r in fit}
        bands=[[error[r['id']] for r in fit if test(r['label'])] for test in (lambda a:a[1]<=3,lambda a:3<a[1]<9,lambda a:a[0]>=9)]
        return np.mean([np.mean(v) for v in bands]),pred
    alpha=min([2,4,8,16],key=lambda a:compact(a)[0])
    m=solve(fit,alpha)
    cv=compact(alpha)[1]
    write(p/'numeric-fit.json',m)
    write(p/'training-manifest.json',[{'id':r['id'],'year':int(r['group']) if r['group'].isdigit() else None,'digest':r['digest']} for r in fit])
    new_mock=read(p/'new-mock.json')
    mock_features=features([new_mock])[0]
    write(p/'new-mock-result.json',{'id':new_mock['key'],'teacher':new_mock['target'],'prediction':score(mock_features,m)})
    write(p/'development.json',[dict(**r,prediction=cv[r['id']] if r['id'] in cv else score(r,m),use='各组留出调参' if r['id'] in cv else '已知复测') for r in data])
    print('dev',len(fit),'alpha',alpha,'group mean abs per band',compact(alpha)[0])
    for r in data:
        if r['id'] not in cv:print(r['id'],r['label'],score(r,m),len(r['flag']['severeSentences']))
if __name__=='__main__':build()
