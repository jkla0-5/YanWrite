"""Read saved automatic evidence and isolate score effects with reviewed evidence."""
import json
from pathlib import Path
from copy import deepcopy
import unicodedata
from collections import Counter

from replay import load_cases, D, WORK, read, write
from communicative import spans
from grade import grade, QUALITY
from action_evidence import verify

def src(text, needle):
    matches=[s for s in spans(text) if needle.casefold() in s["text"].casefold()]
    if len(matches)!=1:
        raise ValueError(f"Diagnostic quote {needle!r} must map to one source sentence")
    return matches

def decide_status(e,key,st,quotes,meaning,impact):
    e[key]={"status":st,"quotes":quotes,"meaning":meaning,"impact":impact}

def requirement(e,predicate,state,quote,reason):
    loc=[r for r in e['requirements'] if predicate(r['label']+' '+r['basis'])]
    if len(loc)!=1:
        return False
    loc[0].update(status=state,quotes=quote,meaning=reason,impact="核心要求尚未明确完成" if state!="complete" else "收件人可据此行动")
    return True

def reviewed(e,case,text):
    """Only observed changes and source-checked diagnostics are overridden."""
    x=deepcopy(e)
    changed=[]
    def band_detail(key,state,needle,reason):
        decide_status(x,key,state,src(text,needle),reason,reason)
        changed.append(key)
    def proof(predicate,st,q,msg):
        if requirement(x,predicate,st,q,msg):
            changed.append('requirement')
    if case=='dio45585':
        x['observations']=[dict(kind="blocking",scope="core",quotes=src(text,"portion of reading comprehension"),
                              meaning="首项投诉原因的因果关系含混",impact="收件人不能确定第一项缺陷"),
                           dict(kind="role_reversal",scope="supporting",quotes=src(text,"you could be returned this book"),
                              meaning="退书使用了错误的被动结构，退款方向在同句后半段仍明白",
                              impact="退回动作不成立，另有退款请求")]
        changed.append('observations')
    elif case=='dio45581-0':
        x['observations']=[dict(kind="blocking",scope="supporting",quotes=src(text,"regretful to bring the trouble"),
                              meaning="说明实际影响的句子没有清楚交代谁给谁造成麻烦",impact="故障和换机退款请求仍可辨认")]
        changed.append('observations')
    elif case=='dio45584-0':
        x['observations']=[dict(kind='local',scope='supporting',quotes=src(text,'I find it terrible to your work'),
                                meaning='对商家工作的评价含混',impact='异味、提前变质及退款请求仍能读懂')]
        changed.append('observations')
    elif case=='ch180128':
        x['observations']=[dict(kind='blocking',scope='core',quotes=src(text,'preferably another replace it'),
                                meaning='解决问题是明确诉求，但请求换机的结构有歧义',impact='收件人要推断作者希望换机'),
                           dict(kind='local',scope='supporting',quotes=src(text,'she said.Under these circumstances'),
                                meaning='操作不当一说来自销售员，报告顺序不清楚',impact='投诉原因需要重读')]
        changed.append('observations')
    elif case=='2018-time-place-missing':
        proof(lambda s:'时间' in s and '地点' not in s, 'missing',[],'没有写明典礼时间')
        proof(lambda s:'地点' in s and '时间' not in s, 'missing',[],'没有写明典礼地点')
    elif case=='2018-coercive-tone':
        band_detail('tone','inappropriate','I will not accept any excuses','受邀专家被命令必须到场')
    elif case=='2018-wrong-audience':
        band_detail('audience','local_mismatch','Dear newly admitted students','称呼改为新生，正文未明确改变身份关系')
    elif case=='2015-volunteers-missing':
        proof(lambda s:'志愿者' in s and '招募' in s,'missing',[],'全文只介绍活动和吸引高中生，无志愿服务招募')
    elif case=='2009-8':
        if any('we need take' in s['text'].casefold() for s in spans(text)):
            band_detail('language','effective','we need take','意思清楚，动词结构和表达有实质瑕疵')
    elif case=='2009-10':
        proof(lambda s:'看法' in s,'complete',src(text,'Widespread consumption of plastic bags'),'清楚指出限制塑料袋的原因')
        x['observations']=[dict(kind='local',scope='supporting',quotes=src(text,'people’s environment awareness'),
                                meaning='提高环保意识的表述可改得更自然',impact='建议仍明确'),
                           dict(kind='strength',scope='core',quotes=src(text,'should tax the production of plastic bags'),
                                meaning='明确提出用征税和配套政策减少废弃塑料袋',impact='建议有执行主体和具体动作')]
        changed.append('observations')
    return x,changed

def quality(status):
    return QUALITY.get(status,-1)

def usual(s):
    return unicodedata.normalize('NFKC',s).casefold()

def current_results():
    raw={r['id']:r['evidence'] for r in map(json.loads,(D/'evidence-replay.ndjson').read_text('utf8').splitlines())}
    archive,tests=load_cases()
    bodies=archive|tests
    raw={k:verify(r,bodies[k]['text'],spans) for k,r in raw.items() if k in bodies}
    old_checks=read(WORK/'v25/decision-check-results.json')
    old={}
    for check in old_checks:
        old[check["original"]]={"mark":check["prior_mark"],"dimensions":check["prior_dimensions"]}
        old[check["edited"]]={"mark":check["edited_mark"],"dimensions":check["edited_dimensions"]}
    previous=read(WORK/'v25/consolidated-audit.json')['controls']
    prior_actions=read(WORK/'v22/message-evidence.json')
    audit={}
    for case in ('dio45585','dio45581-0','dio45584-0','ch180128','dio45572-0','dio45576-0','当选主席','2009-8','2009-10',
                 '2018-original','2018-time-place-missing','2018-coercive-tone','2018-wrong-audience',
                 '2015-original','2015-volunteers-missing'):
        if case not in raw:
            continue
        e=raw[case]
        try:
            checked,fields=reviewed(e,case,bodies[case]['text'])
        except ValueError:
            checked,fields=e,[]
        checkgrade=grade(checked)
        old_row=old.get(case,{"mark":previous.get(case,{}).get('原评分器')})
        old_row['action_evidence']=(prior_actions[case]['reading'] if case in prior_actions else None)
        auto=grade(e)
        audit[case]={'before':old_row,'automatic':auto,'reviewed_diagnostic':checkgrade,
                     'direction_alternative':grade(e,'direction'),
                     'reviewed_fields':fields,
                     'interpretation': '阅读证据影响给分' if fields and checkgrade['prediction']!=auto['prediction']
                        else '人工核对后仍同分' if fields else '无新增人工诊断'}
    return raw,audit

def tests(raw,mode='rubric'):
    outcomes=[]
    def test(name,keys,check):
        if not all(k in raw for k in keys):
            outcomes.append({"name":name,"status":"not_run","cases":keys})
        else:
            try:
                ok=bool(check(*(raw[k] for k in keys)))
            except (IndexError,KeyError,ValueError):
                ok=False
            outcomes.append({"name":name,"status":"pass" if ok else "fail","cases":keys})
    def points(e):
        return [r['status'] for r in e['requirements']]
    def core_points(e):
        return [r['status'] for r in e['requirements'] if r.get('material')=='core']
    def notable(e,where):
        return [p for p in e['requirements'] if any(w in p['label']+' '+p['basis'] for w in where)]
    def finished(e,kw):
        hits=notable(e,kw)
        return bool(hits) and all(p['status']=='complete' for p in hits)
    def no_higher(a,b):
        return grade(b,mode)['prediction']<=grade(a,mode)['prediction']
    def deletions(a,b):
        exact={s: next((p for p in b['requirements'] if s in p['label'] and ('地点' if s=='时间' else '时间') not in p['label']),None)
               for s in ('时间','地点')}
        return all(p and p['status']=='missing' for p in exact.values()) and no_higher(a,b)
    test('删除典礼时间和地点',('2018-original','2018-time-place-missing'),deletions)
    test('邀请变成命令',('2018-original','2018-coercive-tone'),
         lambda a,b:a['tone']['status']=='appropriate' and b['tone']['status']=='inappropriate' and no_higher(a,b))
    test('局部称呼与整体角色',('2018-original','2018-wrong-audience'),
         lambda a,b:a['audience']['status']=='matched' and b['audience']['status']=='local_mismatch' and no_higher(a,b))
    test('夏令营参加者与志愿者',('2015-original','2015-volunteers-missing'),
         lambda a,b:finished(a,('招募志愿者',)) and any(p['status']=='missing' for p in notable(b,('招募志愿者',))) and no_higher(a,b))
    test('反转退书与退款的方向',('return-clear','return-reversed'),
         lambda a,b:finished(a,('退回','退还','退款')) and len(notable(b,('退回','退还','退款')))>=2 and
         all(p['status']=='contradicted' for p in notable(b,('退回','退还','退款'))) and no_higher(a,b))
    test('明确拒绝退货退款',('return-clear','return-negated'),
         lambda a,b:all(p['status']=='contradicted' for p in notable(b,('退回','退还','退款'))) and
         bool(notable(b,('退回','退还','退款'))) and no_higher(a,b))
    test('后文能独立补足请求',('return-clear','return-recovered'),
         lambda a,b:points(a)==points(b) and finished(b,('退回','退还','退款')))
    test('坚定退款请求语气可接受',('refund-firm',),
         lambda a:a['tone']['status']=='appropriate' and finished(a,('退回','退还','退款')))
    test('礼貌祈使是正常邀请',('invite-polite',),
         lambda a:a['tone']['status']=='appropriate')
    test('同步替换姓名时间地点',('invite-named','invite-renamed'),
         lambda a,b:core_points(a)==core_points(b) and a['audience']['status']==b['audience']['status']=='matched'
         and abs(grade(a,mode)['prediction']-grade(b,mode)['prediction'])<=1)
    test('修正拼写不影响任务',('invite-typo','invite-named'),
         lambda a,b:points(a)==points(b) and quality(b['language']['status'])>=quality(a['language']['status']))
    test('范文没有要求回复与活动细节仍可完成',('invite-named','invite-no-reference-details'),
         lambda a,b:points(a)==points(b) and points(b)==['complete']*len(points(a)) and bool(points(b)))
    test('原题缺失保持未知',('dio45585','dio45581-0'),
         lambda a,b:all(x['prompt']['status']=='unknown' and not x['requirements'] for x in (a,b)))
    return outcomes

def main():
    raw,detail=current_results()
    behavior=tests(raw)
    other_checks={mode:tests(raw,mode) for mode in ('conservative','direction')}
    write(D/'diagnostics.json',{'mode':'诊断标注未由教师复核','checks':behavior,'alternatives':other_checks,'controls':detail})
    print('Behavior',dict(Counter(q['status'] for q in behavior)))
    for mode,results in other_checks.items():print(mode,dict(Counter(q['status'] for q in results)))
    for item in behavior:print(item['status'],item['name'])
    print('Cases',[(k,x['before']['mark'],x['automatic']['prediction'],x['reviewed_diagnostic']['prediction'],
                   x['reviewed_fields']) for k,x in detail.items()])

if __name__=='__main__':main()
