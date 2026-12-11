"""Verify narrowly recognizable actions against the actual participants and direction."""
from copy import deepcopy
import re
import unicodedata

# These patterns recognize resolved English frames. Failure to match leaves
# the model's assessment intact, including indirect requests and paraphrases.
PERSON=r"(?:i|we|you)"
ITEM=r"\b(?:book|item|product|package|parcel|goods|phone|device)\b"
REQUEST = re.compile(r"\b(?:(?:could|would|can|may)\s+(?P<asked>i|we|you)\s+(?P<modal_not>not\s+)?|"
                     r"(?P<own>i|we)\s+(?:would like|want|ask|expect)\s+to\s+|"
                     r"(?P<please>please)\s+(?P<imperative_not>do\s+not\s+|don't\s+)?)"
                     r"(?P<verb>send|refund|return|accept|issue|let|allow|reimburse)\b")
ACTOR={"i":"writer","we":"writer","me":"writer","us":"writer","my":"writer","our":"writer","you":"recipient","your":"recipient"}
AFFIRM_VOLUNTEER=re.compile(r"\b(?:we|our (?:school|university|team|club|committee|union))\s+"
    r"(?:(?:now|currently)\s+)?(?:need|are looking for|seek|are recruiting|invite)\s+(?:\d+\s+|some\s+|more\s+|dedicated\s+)?volunteers?\b")
TIME_RE=re.compile(r"\b(?:[0-2]?\d:[0-5]\d|[0-2]?\d\s*(?:a\.?m\.?|p\.?m\.?|o'clock)|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|today|tonight|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"morning|noon|afternoon|evening|midnight|weekend|"
    r"(?:this|next|following|last)\s+(?:week|month|year|day)|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\b",re.I)
TIME_WORD = re.compile(r"时间|日期|何时|\b(?:when|time|date)\b",re.I)
PLACE_WORD = re.compile(r"地点|地址|何处|\b(?:where|location|venue|address)\b",re.I)
INVALID_RETURN=re.compile(r"\b(?:you|the (?:seller|shop|store))\s+(?:could|can|would|should)\s+be returned\s+(?:the|this|that|my|a|an)\s+"+ITEM)
BOUNDARY=re.compile(r"(?<=[.;!?])\s+|,\s+(?=(?:but|however|instead)\b)",re.I)

def fold(s):
    return unicodedata.normalize("NFKC",s).casefold().replace("’","'")

def destination(tail):
    match=re.search(r"\b(?:back\s+)?to\s+(me|us|you|my|our|your)\b",tail)
    return ACTOR[match[1]] if match else ""

def clause_actions(excerpt):
    words=fold(excerpt["text"])
    actions=[]
    for clause in BOUNDARY.split(words):
        for match in REQUEST.finditer(clause):
            who=ACTOR[match["asked"] or match["own"] or "you"]
            negated=bool(match["modal_not"] or match["imperative_not"])
            rest=clause[match.end():]
            # The object returned belongs to the writer; double indirect
            # objects in an invalid passive cannot prove either party acted.
            verb=match["verb"]
            peer=destination(rest)
            kind=None
            if verb in ("refund","issue","reimburse") and (verb!="issue" or "refund" in rest):
                direct=re.match(r"\s+(me|us|you)\b",rest)
                peer=ACTOR[direct[1]] if direct else peer
                kind="refund"
            elif verb in ("return","send") and re.search(ITEM,rest) and (verb!="send" or "back" in rest):
                kind="return"
            elif verb in ("let","allow") and re.search(r"\b(?:me|us)\s+(?:to\s+)?return\b",rest) and re.search(ITEM,rest):
                who,peer,kind="writer","recipient","return"
            elif verb=="accept" and re.search(r"^\s+(?:a |the |my |our )?return\b",rest):
                who,peer,kind="writer","recipient","return"
                if negated and re.search(r"\bor\s+refund\b",rest):
                    actions.append({"kind":"refund","actor":"recipient","receiver":destination(rest) or "writer",
                                    "polarity":"negated","quote":excerpt})
            if kind and (peer or negated):
                actions.append({"kind":kind,"actor":who,"receiver":peer,"polarity":"negated" if negated else "affirmed","quote":excerpt})
        alternate=re.search(r"[,;]\s*(?:preferably|otherwise|alternatively|or)\s+(?:refund|reimburse)\s+(me|us)\b",clause)
        if alternate and re.search(r"\b(?:if you could|if you would|could you|would you|please)\b",clause):
            actions.append({"kind":"refund","actor":"recipient","receiver":"writer","polarity":"affirmed","quote":excerpt})
    if INVALID_RETURN.search(words):
        actions.append({"kind":"return","actor":"unknown","receiver":"unknown","polarity":"unclear","quote":excerpt})
    return actions

def replace(row,status,quote,meaning,impact):
    row.update(status=status,quotes=quote,meaning=meaning,impact=impact,verified_by="原文语义框架")

def actions_for_requirement(requirement,transactions,brief):
    basis=requirement["basis"]
    b=fold(brief)
    # Only use the directional checker when the original prompt clearly
    # places the writer in the buyer role seeking a seller's resolution.
    buyer=bool(re.search(r"你.{0,18}(?:买了|购买|买的|订购)|\byou (?:just )?(?:bought|purchased|ordered)",b))
    if not buyer or not re.search(r"请求|要求|ask|request",b):
        return
    if re.search(r"退回|退书|return\b",basis,re.I) and not re.search(r"退款|退还.{0,3}(?:货款|书款)|refund",basis,re.I):
        expected=("return","writer","recipient")
    elif re.search(r"退款|退还.{0,3}(?:货款|书款)|refund",basis,re.I) and not re.search(r"退回|退书|return\b",basis,re.I):
        expected=("refund","recipient","writer")
    else:
        return
    act,actor,recipient=expected
    relevant=[t for t in transactions if t["kind"]==act and t["polarity"]!="unclear"]
    def winner(t):return (t["actor"],t["receiver"],t["polarity"])==(actor,recipient,"affirmed")
    def opposite(t):
        return (t["actor"],t["receiver"])==(recipient,actor) or t["polarity"]=="negated"
    roles=("退书","写信人退回物品给卖方") if act=="return" else ("退款","卖方将款项退给写信人")
    if hit:=next((t for t in relevant if winner(t)),None):
        replace(requirement,"complete",[hit["quote"]],roles[1],"原文有明确的主体、动作和目的方")
    elif hit:=next((t for t in relevant if opposite(t)),None):
        why="原文明确拒绝该动作" if hit["polarity"]=="negated" else "原文写成相反的交付方向"
        replace(requirement,"contradicted",[hit["quote"]],why,f"{roles[0]}要求未按题目方向表达")
    else:
        return
    requirement.update(actor=hit["actor"],action=act,object="款项" if act=="refund" else "物品",
                       destination=hit["receiver"],polarity=hit["polarity"])

INVITATION = re.compile(r"(?:通过(?:电子)?邮件|(?:请)?写(?:一封)?(?:电子邮件|邮件|信))[,， ]*邀请[^。；\n]{1,55}")
SALUTATION = re.compile(r"^\s*dear[^.!?\r\n]+(?:[,：:]|$)",re.I)

def verify_scope(out):
    audience=out["audience"]
    if audience["status"]=="wrong" and len(audience["quotes"])==1:
        quote=audience["quotes"][0]["text"]
        if SALUTATION.fullmatch(quote) and "\n" not in quote:
            audience.update(status="local_mismatch",impact="该证据只出现在称呼中，无法据此认定整体身份错位")
    # A short instruction can open with the explicitly requested invitation.
    # The reader assesses the main purpose even when the task extractor did
    # not emit a second item for that first sentence.
    intro=INVITATION.search(out["prompt"].get("brief",""))
    if not intro:
        return
    first=next((r for r in out["requirements"] if "邀请" in r["label"] and
                not TIME_WORD.search(r["label"]) and not PLACE_WORD.search(r["label"])),None)
    if not first:
        inferred=deepcopy(out["purpose"])
        first={**inferred,"label":"发出邀请","basis":intro[0],"material":"core"}
        out["requirements"].insert(0,first)
    else:
        first.update(label="发出邀请",basis=intro[0],material="core")
        if first["status"] in ("partial","unknown") and out["purpose"]["status"]=="complete":
            first.update(out["purpose"])
        out["requirements"].remove(first)
        out["requirements"].insert(0,first)

def verify(evidence,text,spans):
    """Check model evidence without adding obligations not present in the prompt."""
    out=deepcopy(evidence)
    source=spans(text)
    verify_scope(out)
    transactions=[match for quote in source for match in clause_actions(quote)]
    if transactions:
        out["transactions"]=transactions
        has_clear_refund=any(t["kind"]=="refund" and t["actor"]=="recipient" and t["receiver"]=="writer"
                             and t["polarity"]=="affirmed" for t in transactions)
        weak=[t for t in transactions if t["kind"]=="return" and t["polarity"]=="unclear"]
        if weak:
            quote=weak[0]["quote"]
            exists=any(quote in o["quotes"] and o["kind"]=="role_reversal" for o in out["observations"])
            if not exists:
                out["observations"].append({"kind":"role_reversal","scope":"supporting" if has_clear_refund else "core",
                     "quotes":[quote],"meaning":"被动结构没有建立谁把物品退给谁",
                     "impact":"该退货词句不计作有效动作" + ("；退款另有清楚表达" if has_clear_refund else "")})
    for p in out["requirements"]:
        actions_for_requirement(p,transactions,out["prompt"].get("brief",""))
        label=p["label"]
        if ("志愿者" in label and re.search(r"招募|征募",label)) or re.search(r"recruit.{0,12}volunteers",label,re.I):
            for quote in source:
                if AFFIRM_VOLUNTEER.search(fold(quote["text"])):
                    replace(p,"complete",[quote],"组织者正在招募志愿服务人员","原文明确招募的参与角色")
                    break
        if TIME_WORD.search(label) and not PLACE_WORD.search(label) and p["status"] in ("complete","partial"):
            # A word of caution is not proof of omission. Restrict the check
            # to explicit event scheduling and the absence of any time marker.
            event=bool(re.search(r"活动|举行|典礼|会议|\bevent\b|\bceremony\b",out["prompt"].get("brief",""),re.I))
            if event and not TIME_RE.search(fold(text)) and not re.search(r"\bafter|before|until|as soon as\b",fold(text)):
                replace(p,"missing",[],"全文未给出可定位的活动时间","收件人无法确定何时参加")
    return out
