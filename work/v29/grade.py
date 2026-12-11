"""Turn verified communication evidence into a band and then a score in that band."""
from math import isfinite

BANDS=((0,2),(3,4),(5,6),(7,8),(9,10))
NAMES=("极少有效信息","交际严重受限","部分完成","有效传达","充分有效")
QUALITY={"unknown":None,"weak":0,"uneven":1,"effective":2,"excellent":3}

def status(e,k):
    return e.get(k,{}).get("status","unknown")

def band_numbers(e, check_direction=False):
    """A single band decision. Evidence with no verified source stays unknown."""
    req=e["requirements"]
    known=[r for r in req if r["status"]!="unknown"]
    core=[r for r in known if r.get("material")=="core"]
    active=core or known
    usable=sum(r["status"] in ("complete","partial") for r in active)
    complete=sum(r["status"]=="complete" for r in active)
    missing=sum(r["status"] in ("missing","contradicted") for r in active)
    incomplete=[r for r in known if r["status"] in ("partial","missing","contradicted")]
    language=QUALITY.get(status(e,"language"))
    order=QUALITY.get(status(e,"organization"))
    details=QUALITY.get(status(e,"specificity"))
    recipient=status(e,"audience")
    voice=status(e,"tone")
    purpose=status(e,"purpose")
    # Consolidate observations about the same action or sentence. The chosen band
    # depends on the strongest established limitation, not a sum of deductions.
    adverse=set()
    for o in e.get("observations",[]):
        if o.get("kind") in ("blocking","role_reversal") and o.get("scope")=="core":
            adverse.update(q["start"] for q in o.get("quotes",[]))
    reasons=[]
    if e.get("sentence_count",0)==0:
        return 0,0.0,["没有可评分的正文"]
    if purpose in ("missing","contradicted") and not usable and (language==0 or missing==len(active)>0):
        return 0,0.9,["主要交际目的无法成立，未找到可用的核心信息"]
    if (language==0 and (adverse or purpose!="complete")) or (active and missing==len(active) and purpose!="complete"):
        reasons.append("多处核心信息无法理解，或者核心任务均未落实")
        inc=.38 if usable or purpose in ("complete","partial") else .12
        return 1,inc,reasons
    if check_direction and not active and language==0 and order in (0,1) and details in (0,1):
        return 1,.64,["原题未提供；现有正文的语言、组织及具体信息均有明显局限"]
    if incomplete:
        reasons.append("题目要求中存在缺失、未说清楚或相互矛盾的内容")
    if recipient=="wrong":
        reasons.append("整体写作对象或双方身份与题目不符")
    elif recipient=="local_mismatch":
        reasons.append("称呼有局部偏差")
    if voice=="inappropriate":
        reasons.append("措辞在双方关系下妨碍交际")
    elif voice=="mixed":
        reasons.append("语气局部不够合适")
    if adverse:
        reasons.append("有影响理解或行动的关键表达，见原句")
    major=bool(missing or (active and complete==0 and purpose!="complete") or recipient=="wrong" or
               voice=="inappropriate" or adverse or language==0 or purpose in ("missing","contradicted"))
    if major or language==1 or purpose=="partial":
        fraction=usable/len(active) if active else (1 if purpose=="complete" else .5)
        within=.56+.14*(fraction-.5)+.11*((language if language is not None else 1)-1)
        if not reasons:
            reasons.append("主要意思可辨，但表达准确性或交际效果有限")
        return 2,float(max(0,min(1,within))),reasons

    top=bool(e["prompt"]["status"]=="known" and req and all(r["status"]=="complete" for r in req)
             and purpose=="complete" and recipient=="matched" and voice=="appropriate" and language==3
             and order in (2,3) and details in (2,3))
    if top:
        sharp=(order==3 and details==3)
        return 4,(.86 if sharp else .27),["题目要求均有可定位的完成证据，语气、对象和表达均恰当"]
    if e["prompt"]["status"]=="unknown":
        reasons.append("原题未提供，按正文已传达的内容估分，任务完成状态未知")
    if not reasons:
        reasons.append("主要信息已传达；精确、完整地完成任务的证据还不足以进入最高档")
    # Casual suggestions to polish idiom do not lower the band.
    strong=(language is not None and language>=2 and details in (2,3) and voice=="appropriate"
            and recipient not in ("wrong","local_mismatch") and not incomplete)
    return 3,(.72 if strong else .29),reasons


def confirms_direction_problem(evidence,observation):
    starts={q['start'] for q in observation['quotes']}
    if any(q['start'] in starts for r in evidence['requirements'] if r['status']=='contradicted' for q in r['quotes']):
        return True
    return any(t['quote']['start'] in starts and t['polarity']=='unclear' for t in evidence.get('transactions',[]))


def reviewed_direction(evidence):
    from copy import deepcopy
    adjusted=deepcopy(evidence)
    for obs in adjusted['observations']:
        if obs['kind']=='role_reversal' and not confirms_direction_problem(adjusted,obs):
            obs['kind']='local'
            obs['scope']='supporting'
            obs['impact']='此处动作方向未获独立证据支持，保留为表达提示'
    return adjusted


def grade(e,which="rubric"):
    check_direction=which=="direction"
    if check_direction:
        e=reviewed_direction(e)
    band,fraction,reasons=band_numbers(e,check_direction)
    low,high=BANDS[band]
    if which=="conservative":
        # Test a less restrictive treatment of a single resolved communication
        # issue. It does not waive the positive conditions for the highest band.
        unresolved=[r for r in e["requirements"] if r.get("material")=="core" and r["status"] in ("missing","contradicted")]
        all_completed=not unresolved and all(r["status"]=="complete" for r in e["requirements"])
        clearer_body=(status(e,"language") in ("effective","excellent") and status(e,"purpose")=="complete"
                      and status(e,"audience") not in ("wrong","local_mismatch") and
                      status(e,"tone") not in ("inappropriate","mixed"))
        causes={q["start"] for o in e["observations"] if o.get("scope")=="core"
                and o.get("kind") in ("blocking","role_reversal") for q in o["quotes"]}
        if band==2 and all_completed and clearer_body and len(causes)<=1:
            band=3; low,high=BANDS[band]; fraction=.22
            reasons.append("其余段落已补足相同的主要交际内容")
    if not isfinite(fraction):
        raise ValueError("Invalid score evidence")
    score=int(low+(high-low)*fraction+.5)
    return {"prediction":score,"band":f"{low}–{high}分 · {NAMES[band]}","mode":"semantic",
            "decision":{"index":band,"range":[low,high],"reasons":reasons},"evidence":e}


def grade_submission(evidence,text,which="rubric"):
    from action_evidence import verify
    from communicative import spans
    return grade(verify(evidence,text,spans),which)
