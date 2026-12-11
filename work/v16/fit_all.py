from target import *
import csv
from collections import Counter
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

def group(r):
    k=r['key']
    for g,ks in {'2009':['2009-small','2009-5','2009-8','2009-10'],'2012':['2012英一','gd2012'],'2017':['gd2017-top'],'2018':['q2018','gd2018-grade','2018-small'],'2020':['2020英二'],'2024':['2024英二','q2024']}.items():
        if k in ks:return g
    return r.get('group') or r['task']['genre']

def label(r):
    t=r.get('target',r.get('range'))
    return t if isinstance(t,list) else [t,t]

def train(rs,signals):
    X=np.array([signals[r['key']] for r in rs]); lo,hi=np.array([label(r) for r in rs]).T
    sc=StandardScaler().fit(X); z=np.clip(sc.transform(X),-2.5,2.5)
    bucket=np.digitize((lo+hi)/2,[3.5,6.5,8.5]); count=Counter(bucket)
    weights=np.array([1/np.sqrt(count[i]) for i in bucket]); weights/=weights.mean()
    # Fit interval labels only if the current estimate falls outside their range.
    y=(lo+hi)/2
    for _ in range(25):
        m=Ridge(alpha=12).fit(z,y,sample_weight=weights)
        y=np.clip(m.predict(z),lo,hi)
    return dict(bias=float(m.intercept_),coef=m.coef_.tolist(),center=sc.mean_.tolist(),scale=sc.scale_.tolist())

def result(r,z,split):
    l,h=label(r);return dict(key=r['key'],group=group(r),split=split,low=l,high=h,estimate=z['score'],old=z['old'],error=z['score']-np.clip(z['score'],l,h).item(),source=r['url'])

def freeze():
    dev=[r for r in rows if r['key'] not in ['ch180110','2018-small','ch180102']]
    dummy=dict(coef=[0]*22,center=[0]*22,scale=[1]*22,bias=5)
    feats={r['key']:q['x'] for r,q in zip(dev,run(dev,dummy))}
    assert all(len(x)==22 for x in feats.values())
    model=train(dev,feats);dump(p/'final-model.json',model)
    sha=lambda n:hashlib.sha256((p/n).read_bytes()).hexdigest()
    dump(p/'final-frozen.json',{'train':[r['key'] for r in dev],'models':{k:sha(k) for k in ['score.js','target.py','final-model.json','jf.json','lex.json','stable-transfer.json','transfer.json','signals.js','fluency.js','fit_all.py']}})
    scores=[]
    for g in sorted(set(map(group,dev))):
        tr=[r for r in dev if group(r)!=g];va=[r for r in dev if group(r)==g]
        fm=train(tr,feats)
        scores+= [result(r,z,'整年留出复核' if g.isdigit() else '同类书信留出复核') for r,z in zip(va,run(va,fm))]
    extra=[r for r in rows if r['key'] in ['2018-small','ch180102']]
    scores.extend(result(r,z,'历史错例复测') for r,z in zip(extra,run(extra,model)))
    dump(p/'group-results.json',scores);dump(p/'train-features.json',[{'key':r['key'],'low':label(r)[0],'high':label(r)[1],'group':group(r),'source':r['url'],'x':feats[r['key']]} for r in dev])
    for s in scores:
        if s['group'].isdigit() or s['split']=='历史错例复测' or s['key'] in ['dio45572-0','dio45576-0']:print(s['key'],s['low'],s['high'],s['estimate'])
if __name__=='__main__':freeze()
