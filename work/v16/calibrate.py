"""Offline calibration of ten-point letter scores. Input is numerical features, not essay text."""
import json,sys,math,collections
from pathlib import Path
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

def fit(records):
    x=np.array([r['x'] for r in records]); base=np.array([r['base'] for r in records])
    low,high=np.array([[r['low'],r['high']] for r in records]).T
    s=StandardScaler().fit(x);z=np.clip(s.transform(x),-2,2)
    band=np.digitize((low+high)/2,[3.5,6.5,8.5]);counts=collections.Counter(band)
    w=np.array([1/math.sqrt(counts[i]) for i in band]);w/=w.mean()
    y=(low+high)/2
    for _ in range(20):
        m=Ridge(alpha=24).fit(z,y-base,sample_weight=w)
        y=np.clip(base+m.predict(z),low,high)
    return {'center':s.mean_.tolist(),'scale':s.scale_.tolist(),'coef':m.coef_.tolist(),'bias':float(m.intercept_)}
def predict(r,model):
    z=np.clip((np.asarray(r['x'])-model['center'])/model['scale'],-2,2)
    adjustment=np.clip(model['bias']+z@model['coef'],-2.5,2.5)
    return int(max(0,min(r['cap'],math.floor(r['base']+adjustment+.5))))
def read(path):return json.loads(path.read_text('utf-8-sig'))
def write(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=1),encoding='utf8')
def refit(records):
    allres=[]
    for group in sorted({r['group'] for r in records}):
        m=fit([r for r in records if r['group']!=group])
        for r in records:
            if r['group']==group:allres.append(dict(key=r['key'],prediction=predict(r,m)))
    return fit(records),allres
if __name__=='__main__':
    p=Path(__file__).resolve().parent
    records=read(p/'training.json');model,oof=refit(records)
    write(p/'fitted.json',model);write(p/'group-predictions.json',oof)
    print('Calibrated',len(records),'letters;',len(oof),'group-held predictions.')
