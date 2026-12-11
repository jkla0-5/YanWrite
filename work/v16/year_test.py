from all_corpora import *
from combine import combine
from collections import Counter
def get25():
    page=(p/'sources/796743.txt').read_text('utf8')
    txt=re.search(r'\n(Dear John[\s\S]+?Li Ming)\s*\n\s*\(老师',page)[1]
    task=prior.custom('邀请信','介绍短剧并邀请朋友 John 参演','计划把一部中国古典小说改编为短剧，请给朋友 John 写邮件，介绍这部剧并邀请他参演。','朋友 John',[('介绍短剧','short play|novel|drama|adapt|play'),('邀请朋友参演','invite|take part|participate|join|role')])
    return dict(key='2025英二-短剧',url='https://m-jixun.iqihang.com/info/yyzd/2026796743.html',task=task,text=txt)
def make():
    a={r['key']:r['estimate'] for r in load(p/'group-results.json')}
    scores=load(p/'semantic-results.json')
    allr=[r for r in rows if r['key']!='ch180110'];derived=extract(allr)
    keyed={r['key']:r for r in derived}
    for r in scores:
        k=r['key'];r['numeric']=a[k];r['semantic']=r['estimate'];r['estimate']=combine(keyed[k],a[k],r['semantic'])
    manifest=load(p/'sealed.json')
    for n in ['combine.py','fit_all.py','year_test.py']:
        manifest[n]=hashlib.sha256((p/n).read_bytes()).hexdigest()
    dump(p/'release-freeze.json',manifest)
    # Only after saving the immutable model manifest, predict on the newly obtained letter.
    new=get25();feat=extract([new])[0];b=calibrate.predict(feat,load(p/'fitted.json'))
    a=runner([new],load(p/'final-model.json'))[0]['score']
    pred=combine(feat,a,b)
    dump(p/'new-prediction.json',{'key':new['key'],'score':pred,'features':feat,'numeric':a,'semantic':b})
    target=float(re.search(r'\*\*得分：\*\*(\d+)',(p/'sources/796743.txt').read_text('utf8'))[1])
    scores.append(dict(key=new['key'],group='2025',split='冻结后新增原稿',low=target,high=target,estimate=pred,numeric=a,semantic=b,old=feat['old'],source=new['url']))
    dump(p/'results.json',scores)
    for r in scores:
        if r['group'].isdigit() or r['split']=='历史错例复测' or r['key'] in ['dio45572-0','dio45576-0','当选主席']:print(r['key'],r['low'],r['high'],r['estimate'])
if __name__=='__main__':make()
