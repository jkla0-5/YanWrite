"""Resolve action scope and select the mark within an already supported band."""
from copy import deepcopy
from dataclasses import replace
import re

from action_evidence import actions_for_requirement, clause_actions
from communicative import spans
from evidence_gate import EFFECTIVE, select, supported
from grade import reviewed_direction


INDEPENDENT = re.compile(r'(?:,\s*|\s+)(?:and|or|but)\s+(?=(?:(?:could|would|can|may)\s+(?:i|we|you)\b|please\b))',re.I)
BUYER=re.compile(r'你[^。；;\n]{0,18}(?:买了|购买|买的|订购)|\byou (?:just )?(?:bought|purchased|ordered)\b',re.I)
NON_AFFIRMATIVE=re.compile(r'不退|不需要|不用|无需|不要|拒绝|是否|如果|假如|\b(?:if|whether|decline|reject|not)\b',re.I)
ASKED=(
    ('refund','请求退款',re.compile(r'(?:请求|要求)[^，。；;！？\n]{0,18}(?:退款|退还[^，。；;！？\n]{0,3}(?:货款|书款))'),
     re.compile(r'退款|退还[^，。；;！？\n]{0,6}(?:货款|书款|款项)|\brefund\b',re.I)),
    ('return','请求退回物品',re.compile(r'(?:请求|要求)[^，。；;！？\n]{0,18}(?:退书|退货|退回[^，。；;！？\n]{0,8}(?:书|物品|商品|产品))'),
     re.compile(r'退书|退货|退回|\breturn\b',re.I)),
)


def action_clauses(quote):
    phrase = quote['text']
    end = 0
    for boundary in INDEPENDENT.finditer(phrase):
        yield {'text':phrase[end:boundary.start()],'start':quote['start']+end,
               'end':quote['start']+boundary.start()}
        end = boundary.end()
    yield {'text':phrase[end:],'start':quote['start']+end,'end':quote['end']}


def action_identity(item):
    return item['kind'], item['actor'], item['receiver']


def isolated_transactions(text):
    result=[]
    for sentence in spans(text):
        for clause in action_clauses(sentence):
            items=clause_actions(clause)
            cancelled={action_identity(item) for item in items if item['polarity']=='negated'}
            for item in items:
                # The older parser also reads a bare “or refund me” as an
                # affirmative alternative. In the same negative clause, that
                # duplicate does not establish a separate positive request.
                if item['polarity']=='affirmed' and action_identity(item) in cancelled:
                    continue
                if item not in result:
                    result.append(item)
    return result


def explicit_requirements(evidence):
    prompt=evidence['prompt']
    brief=prompt.get('brief','')
    if prompt['status']=='unknown' or not BUYER.search(brief):
        return []
    rows=evidence['requirements']
    result=[]
    for kind,name,pattern,existing in ASKED:
        match=pattern.search(brief)
        if (match and not NON_AFFIRMATIVE.search(match.group()) and not any(
                r.get('action')==kind or existing.search(r['label']+' '+r['basis']) for r in rows)):
            result.append({'label':name,'basis':match.group(),'material':'core','status':'unknown','quotes':[],
                           'meaning':'题干明确要求该动作，等待正文证据','impact':'尚无可核实的动作证据'})
    return result


def rescope(evidence,text):
    new=isolated_transactions(text)
    previous=evidence.get('transactions',[])
    addition=explicit_requirements(evidence)
    if previous==new and not addition:
        return evidence
    out=deepcopy(evidence)
    out['transactions']=new
    out['requirements'].extend(addition)
    for row in out['requirements']:
        if NON_AFFIRMATIVE.search(row['basis']):
            continue
        checked=row.get('verified_by')=='原文语义框架' and row.get('action') in ('return','refund')
        if checked:
            row.update(status='unknown',meaning='该分句还缺可核实的动作方向或肯定、否定证据',
                       impact='收件人与动作方向待复核')
            for field in ('actor','action','object','destination','polarity','verified_by'):
                row.pop(field,None)
        actions_for_requirement(row,new,out['prompt'].get('brief',''))
    return reviewed_direction(out)


def in_band_credit(decision,evidence):
    if (decision.low,decision.high,decision.score)!=(7,8,7):
        return decision
    task=evidence['prompt']['status']
    requirements=evidence['requirements']
    if task=='partial' or (task=='known' and (not requirements or not all(
            supported(item,'complete') for item in requirements))):
        return decision
    if not (supported(evidence['purpose'],'complete') and supported(evidence['audience'],'matched')
            and supported(evidence['tone'],'appropriate')):
        return decision
    aspects=('language','organization','specificity')
    if not all(supported(evidence[key],*EFFECTIVE) for key in aspects):
        return decision
    if any(o['kind'] in ('blocking','role_reversal') and o['scope']=='core' for o in evidence['observations']):
        return decision
    starts={q['start'] for key in ('purpose','organization','specificity') for q in evidence[key]['quotes']}
    if len(starts)<2:
        return decision
    return replace(decision,score=8,reasons=(*decision.reasons,'正文有多处具体信息支持有效沟通，取本档上限'))


def revise(base_score,evidence,text,grammar,*,scope=True,credit=True):
    updated=rescope(evidence,text) if scope else evidence
    estimate=select(base_score,updated,grammar,allow_recoverable=True)
    if credit:
        estimate=in_band_credit(estimate,updated)
    return estimate,updated
