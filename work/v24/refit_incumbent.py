"""Refit the existing gated examiner on newly assessed classroom work, leaving full years out."""
import argparse,sys
from math import floor
import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from margin_reader import HERE,WORK,read,write,data,folds,metric,stratified_metrics,AUTHENTIC,provenance,digest
from transition import apply,fit_transitions

def prepare(extra):
    prev=WORK/'v22'
    a,b,h,_,_=data(True);dev=a+b
    bank={r['id']:r for r in read(WORK/'v16/builtin-tasks.json')}
    direct={r['id']:r['prediction'] for r in read(prev/'direct-latest.json')['scores']}
    actions=read(prev/'message-evidence.json'); edits=read(prev/'minimal-edits-readings.json')
    discourse=read(prev/'discourse-readings.json');tone=read(prev/'register-readings.json')
    def put(r,raw,clear,edit,disc,voices,allowed):
        x=r['x']
        vec=[x[i] for i in (15,16,17,18,19,26,27)]+[clear,*edit]
        return {**r,'x':[*r['x'],*disc],'upper':vec,'direct':raw,'full':bool((r.get('task') or bank[r['id']]).get('brief')),'voices':voices,'allowed':allowed}
    def old(r):
        k=r['key'];item=actions[k];n=len(item['document']['actions']);doc=item['reading']
        clear=sum(doc[f'quality{i+1}']==3 and doc[f'sentence{i+1}']>0 for i in range(n))/n if n else .5
        d=discourse[k]['reading'];ok=all(1<=d[p]<=len(item['document']['sentences']) for p in ('from_sentence','to_sentence'))
        return put(r,direct[k],clear,edits[k]['x'],[1-(d['severity'] if ok else 0)/3,d['development']/3],tone[k]['traits'][1:],provenance(r) in AUTHENTIC)
    dev,held=[old(r) for r in dev],[old(r) for r in h]
    if extra:
        feats=read(HERE/'published-v22-features.json')
        forecasts={r['key']:r for r in read(HERE/'published-v22-first.json')['predictions']}
        policy=read(HERE/'published-year-split.lock.json')['ids']
        for k,p in policy.items():
            cache=feats[k];label=read(HERE/'sources/published/labels'/(k+'.json'));q=forecasts[k]
            if p['sha256']!=q['input_sha256'] or cache['sha']!=p['sha256'] or cache['features']['label'] is not None:raise ValueError('Signature or input issue')
            r={**cache['features'],'label':[label['teacher_score']]*2,'group':p['group']}
            item=put(r,q['raw_grade'],cache['actions'],cache['edit'],cache['disc'],cache['tone'],True)
            (dev if p['role']=='development-after-forecast' else held).append(item)
    if {r['group'] for r in dev}&{r['group'] for r in held}:raise ValueError('Reserve leak')
    return dev,held
def fit(rows):
    rows=[r for r in rows if r['allowed']]
    if any(r['label'][0]!=r['label'][1] for r in rows):raise ValueError('Interval in training')
    heads=fit_transitions(rows,20.,.8)
    full=[r for r in rows if r['full']];anchors=list(range(11))
    iso=IsotonicRegression(y_min=0,y_max=10,out_of_bounds='clip').fit([r['direct'] for r in full]+anchors,[r['label'][0] for r in full]+anchors,sample_weight=[1]*len(full)+[2]*11)
    top=[r for r in rows if r['direct']>=6];g=np.asarray([r['direct'] for r in top])
    y=np.array([r['label'][0] for r in top],dtype=float);X=np.asarray([r['upper'] for r in top])
    transform=StandardScaler().fit(X);X=transform.transform(X);centers={}
    for stage in set(g):
        subset=g==stage;centers[int(stage)]=X[subset].mean(0);X[subset]-=centers[int(stage)];y[subset]-=y[subset].mean()
    slope=Ridge(alpha=20,fit_intercept=False).fit(X,y).coef_
    return {'fit_keys':[r['key'] for r in rows],'heads':[v.tolist() for v in heads],'calibration_x':iso.X_thresholds_.tolist(),'calibration_y':iso.y_thresholds_.tolist(),'mean':transform.mean_.tolist(),'scale':transform.scale_.tolist(),'centers':{str(k):v.tolist() for k,v in centers.items()},'slope':slope.tolist()}
def predict(r,m):
    if r['full']:
        base=floor(float(np.interp(r['direct'],m['calibration_x'],m['calibration_y']))+.5)
    else:
        base=apply([r],tuple(np.array(v) for v in m['heads']))[0]['prediction']
    val=float(base)
    if r['full'] and r['direct']>=7 and str(r['direct']) in m['centers']:
        z=(np.array(r['upper'])-m['mean'])/m['scale']
        change=(z-m['centers'][str(r['direct'])])@m['slope']
        a,b=r['voices'];val=float(np.clip(base+np.clip(change,0,2)*(1-a)*(1-b),0,10))
    return {'id':r['key'],'group':r['group'],'label':r['label'],'prediction':floor(val+.5),'half':floor(2*val+.5)/2}
def run(extra=False):
    dev,held=prepare(extra);scores=[];audit=[]
    for train,test in [*folds(dev),(dev,held)]:
        if {r['group'] for r in train}&{r['group'] for r in test}:raise ValueError('Fold overlap')
        m=fit(train)
        audit.append({'test':[r['key'] for r in test],'fit_keys':m['fit_keys']})
        scores.extend(predict(r,m) for r in test)
    if len(set(r['id'] for r in scores))!=len(dev)+len(held):raise ValueError('Incomplete coverage')
    if not extra:
        old={r['id']:r['prediction'] for r in read(WORK/'v22/upper-register-1.json')['scores']}
        if {r['id']:r['prediction'] for r in scores}!=old:raise ValueError('Does not reproduce incumbent on the original archive.')
    else:
        write(HERE/'expanded-incumbent.json',{'summary':metric(scores),'strata':stratified_metrics(scores),'folds':audit,'scores':scores})
        write(HERE/'expanded-incumbent-model.json',fit(dev))
    print('expanded' if extra else 'original reproduced',len(m['fit_keys']),metric(scores),flush=True)
if __name__=='__main__':
    run(False)
    if '--expanded' in sys.argv:run(True)
