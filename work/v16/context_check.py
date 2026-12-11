"""Evidence about a letter's addressee and the time of an event."""
import re, unicodedata
def inspect_context(text,task):
    normal=unicodedata.normalize('NFKC',text).replace('’',"'")
    audience=(task.get('audience') or '')+' '+(task.get('brief') or '')
    head=re.search(r'^\s*(?:Dear|Hi|Hello)\s+([^,\n!.]{1,80})',normal,re.I)
    kin=r'(?:(?:my|dearest|sweet|beloved)\s+)*(?:grand(?:ma|pa|mother|father)|mum|mom|mother|dad|father|aunt(?:ie)?|uncle|sis(?:ter)?|brother|mummy|daddy)\b'
    official=re.search(r'专家|教授|编辑|校长|委员会|招聘经理|负责人|主编|店长|招生办',audience)
    compatible=re.search(r'亲属|家人|母亲|父亲|叔叔|阿姨|奶奶|爷爷|外婆|外公|祖母|祖父|姑妈|舅舅',audience)
    conflict=bool(head and official and not compatible and re.match(kin,head[1],re.I))
    deadlines=[]; times=[]
    for s in re.split(r'(?<=[.!?])\s+|\n+',normal):
        for clause in re.split(r'[,;]|\s+(?:but|and (?:please|let me know))\b',s):
            t=re.search(r'\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|January|February|March|April|May\s+\d|June|July|August|September|October|November|December|noon|midnight|tomorrow|(?:this|next)\s+(?:week|month)|\d{1,2}[:.]\d{2}|\d{1,2}\s*(?:am|pm)|(?:morning|afternoon|evening))\b',clause,re.I)
            if not t:continue
            if re.search(r'\b(?:RSVP|reply|respond|confirm|register|registration|deadline|reserve|let (?:us|me) know|sign up)\b',clause,re.I):deadlines.append(clause.strip())
            else:times.append(clause.strip())
    invalid=[]
    if deadlines and not times:
        invalid=[pt['label'] for pt in task.get('points',[]) if re.search(r'举行时间|活动时间|典礼时间|开始时间',pt['label'])]
    return {'audience_conflict':conflict,'greeting':head[1] if head else '', 'unmet_event_time':invalid,'deadline_evidence':deadlines}
def apply_context(score,result,task):
    if result['audience_conflict']:score=min(score,6)
    if result['unmet_event_time']:score=min(score,6)
    return score
