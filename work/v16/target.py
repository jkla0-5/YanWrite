from transfer import p,dump,load
import sys,subprocess,json,re,hashlib
from pathlib import Path
import numpy as np
from sklearn.linear_model import Ridge,HuberRegressor
from sklearn.preprocessing import StandardScaler
from scipy.stats import spearmanr
w=p.parent;v15=w/'v15';sys.path.insert(0,str(v15))
# The portable package does not load research essays.
rows = []
def script():
    pieces=[(p/n).read_text(encoding='utf8') for n in ['signals.js','fluency.js','score.js']]
    for k,n in [('letterLexicon','lex.json'),('grammarPairModel','jf.json'),('stableLetterModel','stable-transfer.json'),('characterLetterModel','transfer.json')]:
        pieces.append('const '+k+'='+ (p/n).read_text(encoding='utf8')+';')
    return '\n'.join(pieces)
def run(records,weights):
    b=(v15/'epub-check/EPUB/book.js').read_text(encoding='utf8').split('var y=e=>document')[0]
    s=b+script()+'''
 const readerFs=require('fs');const records=JSON.parse(readerFs.readFileSync(process.argv[2]));const model=JSON.parse(readerFs.readFileSync(process.argv[3]));
 for(const r of records){const task=r.task||re.find(t=>t.id===r.id);const result=ss(r.text,task,{references:[H[task.id]?.text||""]});const next=scoreWithTransfer(r.text,task,result,model);
 console.log(JSON.stringify({score:next.score,old:result.score,x:calibrationSignals(r.text,task,result)}));}
 })();
'''
    (p/'target.cjs').write_text(s,encoding='utf8');dump(p/'predict-in.json',[{k:r[k] for k in ['text','task','id'] if k in r} for r in records]);dump(p/'predict-model.json',weights)
    cp=subprocess.run(['node',str(p/'target.cjs'),str(p/'predict-in.json'),str(p/'predict-model.json')],capture_output=True,encoding='utf8',check=True)
    return [json.loads(s) for s in cp.stdout.splitlines()]
def fit(x,y,alpha):
    scaler=StandardScaler().fit(x);z=scaler.transform(x)
    reg=Ridge(alpha=alpha).fit(z,y);coef=reg.coef_/scaler.scale_
    return dict(coef=coef.tolist(),bias=float(reg.intercept_-coef@scaler.mean_))
def stats(rs):
    e=np.array([r['score']-r['target'] for r in rs]);return {'n':len(rs),'mae':round(float(abs(e).mean()),2),'bias':round(float(e.mean()),2),'within1':int(sum(abs(e)<=1)),'max':float(abs(e).max())}
if __name__=='__main__':
    # Calibration includes two different source families. Entire true exam years stay outside this selection.
    dev=[r for r in rows if r['use']=='参与拟合' or r['key'] in ('Mary','当选主席','shenhong')]
    x=np.array([r['x'] for r in run(dev,{'bias':5,'coef':[0]*17})])
    y=np.array([r['target'] for r in dev]);groups=np.array([r.get('group') or r['task']['genre'] for r in dev])
    options=[]
    for alpha in [5,18,50,100]:
        oof=[]
        for g in sorted(set(groups)):
            mask=groups==g;model=fit(x[~mask],y[~mask],alpha);subset=[r for r,m in zip(dev,mask) if m]
            oof.extend(dict(key=r['key'],target=r['target'],score=res['score']) for r,res in zip(subset,run(subset,model)))
        print('genre-held calibration',alpha,stats(oof),flush=True)
        options.append((stats(oof)['mae'],alpha,oof))
    _,alpha,oof=min(options,key=lambda opt:(opt[0],-opt[1]))
    model=fit(x,y,alpha)
    dump(p/'target-model.json',model)
    dump(p/'calibration-cv.json',oof)
    manifest={k:hashlib.sha256((p/k).read_bytes()).hexdigest() for k in ['score.js','signals.js','fluency.js','target-model.json','lex.json','stable-transfer.json','transfer.json']}
    dump(p/'frozen.json',dict(files=manifest,alpha=alpha,train=[r['key'] for r in dev]))
    print('frozen',len(dev),alpha,flush=True)
