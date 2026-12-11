from pathlib import Path
import csv, json, re, subprocess, hashlib
from collections import Counter, defaultdict
import numpy as np
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import Ridge
from scipy.stats import spearmanr

p=Path(__file__).resolve().parent
def dump(path,obj): path.write_text(json.dumps(obj,separators=(',',':'),ensure_ascii=False),encoding='utf8')
def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def features(texts):
    runner=p/'signal-runner.cjs'
    runner.write_text((p/'signals.js').read_text(encoding='utf8')+'''
const fs=require('fs');for(const t of JSON.parse(fs.readFileSync(process.argv[2],'utf8')))console.log(JSON.stringify(writingSignals(t)));
''',encoding='utf8')
    dump(p/'signal-input.json',texts)
    with (p/'signals.ndjson').open('w',encoding='utf8') as f:
        subprocess.run(['node',str(runner),str(p/'signal-input.json')],stdout=f,check=True)
def feature_stream():
    with (p/'signals.ndjson').open(encoding='utf8') as f:
        for line in f:yield json.loads(line)
def dedup(rows):
    # Sorted-shingle signatures retrieve candidates for an actual Jaccard comparison.
    import zlib
    seen=set(); buckets=defaultdict(list); accepted=[]; grams=[]; removed=Counter()
    salts=[0x1e35a7bd,0x9382cd21,0xa24baed5,0x9fb21c65,0x84ca41b3,0xd3a2646d]
    for r in rows:
        tokens=re.findall('[a-z]+',r['essay'].lower());norm=' '.join(tokens)
        if not tokens or norm in seen:removed['empty_or_exact']+=1;continue
        seen.add(norm)
        g={zlib.crc32(' '.join(tokens[j:j+4]).encode()) for j in range(len(tokens)-3)}
        keys=[(i,min((h^s for h in g),default=0)) for i,s in enumerate(salts)] if len(g)>10 else []
        matches={i for k in keys for i in buckets[k]}
        if any(len(g&grams[i])/len(g|grams[i])>=.84 for i in matches):removed['near_copy']+=1;continue
        for k in keys:buckets[k].append(len(accepted))
        grams.append(g);accepted.append(r)
    return accepted,dict(removed)
def fit(X,y,tr,alpha=22):
    keep=np.asarray((X[tr]!=0).sum(axis=0)).ravel()>=12
    m=Ridge(alpha=alpha,solver='lsqr',tol=.0001).fit(X[tr][:,keep],y[tr])
    return m,keep
if __name__=='__main__':
    with (p/'csee.csv').open(encoding='utf-8-sig',newline='') as f:
        raw=list(csv.DictReader(f))
    rows,removed=dedup(raw)
    ids=[r['essay_id'] for r in rows];topics=np.asarray([r['prompt_id'] for r in rows])
    cols=['content_score','language_score','structure_score']
    y=np.array([[float(r[c]) for c in cols] for r in rows])
    features([r['essay'] for r in rows]);vec=DictVectorizer();X=vec.fit_transform(feature_stream())
    stats={'total':len(raw),'unique':len(rows),'excluded':removed,'sha256':hashlib.sha256((p/'csee.csv').read_bytes()).hexdigest(),'cv':{}}
    for topic in sorted(set(topics)):
        tr=topics!=topic;m,keep=fit(X,y,tr)
        est=m.predict(X[~tr][:,keep]);err=abs(est-y[~tr]);stats['cv'][topic]={'n':int(sum(~tr)),'mae':np.round(err.mean(axis=0),3).tolist(),'baseline_mae':np.round(abs(y[tr].mean(axis=0)-y[~tr]).mean(axis=0),3).tolist(),'rho':[round(float(spearmanr(est[:,j],y[~tr,j]).statistic),3) for j in range(3)]}
    m,keep=fit(X,y,np.ones(len(rows),dtype=bool));terms=np.asarray(vec.feature_names_)[keep]
    dump(p/'transfer.json',{'terms':dict(zip(terms,np.round(m.coef_.T,7).tolist())),'bias':m.intercept_.tolist()})
    dump(p/'transfer-metrics.json',stats);print(stats,flush=True)
