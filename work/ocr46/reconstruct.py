"""Ground local model readings in original-image coordinates. No linguistic correction."""
from difflib import SequenceMatcher
from math import isfinite
import re
import unicodedata

def letters(token):
    return ''.join(c for c in unicodedata.normalize('NFKC', token).casefold() if c.isalnum())

def source_box(item, size):
    points = item.get('source_polygon') or []
    if not points:
        return None
    xs, ys = zip(*points)
    w, h = size
    left, top = max(0, min(xs)/w), max(0, min(ys)/h)
    right, bottom = min(1, max(xs)/w), min(1, max(ys)/h)
    if not all(map(isfinite, [left,top,right,bottom])) or right<=left or bottom<=top:
        return None
    return [left, top, right-left, bottom-top]

def word_slots(line, values, marks):
    """Only claim word geometry on an unambiguous one-to-one segmentation."""
    groups = line['words']
    used = {e.get('word_id') for e in marks if e['type']=='strike' and e.get('visual_vote')=='D'}
    active = [g for g in groups if g['id'] not in used]
    for candidates in (active,groups):
        if len(candidates) == len(values):
            widths = [(g['bbox'][2]-g['bbox'][0])/max(1,len(v.strip('.,!?”"'))) for g,v in zip(candidates,values)]
            mid = sorted(widths)[len(widths)//2] if widths else 1
            if widths and all(0.30*mid <= width <= 3.0*mid for width in widths):
                return candidates
    return [line]*len(values)

def assemble(raw, rows, lines, events, size, trusted_layout):
    """Verbatim page text anchors undisturbed words; disagreements survive in the audit."""
    raw_matches = list(re.finditer(r'\S+', raw))
    original = [m.group() for m in raw_matches]
    records = []
    for line, value in zip(lines, rows):
        parts = value.split()
        marks = [e for e in events if e['line_id']==line['id']]
        for part, box in zip(parts,word_slots(line,parts,marks)):
            records.append({'value':part,'line':line,'box':box,'marks':marks})
    for order,r in enumerate(records):
        r['order']=order
    new = [r['value'] for r in records]
    similarity = SequenceMatcher(None,[letters(x) for x in original],[letters(x) for x in new],autojunk=False)
    # This structural guard is a fallback, not a calibrated probability.
    aligned = sum(block.size for block in similarity.get_matching_blocks())
    fallback = not trusted_layout or not records or aligned*2 < max(len(original),len(new))
    if fallback:
        words = [{'value':w,'line':{},'box':{},'marks':[]} for w in original]
        return make_result(raw, [(w, i, w['value'], [], False, False) for i,w in enumerate(words)],
                           events,size,raw_matches,True)
    plan = []
    inserts_before = {}
    for op,i,j,a,b in similarity.get_opcodes():
        subset = records[a:b]
        neighbor = records[min(a,len(records)-1)]
        if op=='equal':
            for k,r in enumerate(subset):
                old = original[i+k]
                alts = [r['value']] if r['value'] != old else []
                # Retain the page punctuation as first reading and offer the alternate.
                plan.append((r,i+k,old,alts,bool(alts),False))
            continue
        involved = subset or [neighbor]
        oldspan = ' '.join(original[i:j])
        newspan = ' '.join(new[a:b])
        if oldspan:
            anchor = dict(involved[0])
            # At a physical line ending, use visual evidence on the preceding
            # line as well as the next text anchor to locate an omitted word.
            if op == 'delete' and a>0:
                sides=[records[a-1],neighbor]
                if a<len(records) and sides[0]['line']['id']!=sides[1]['line']['id'] and len(original[i:j])==1:
                    prior=sides[0]['line']
                    last=prior['words'][-1]
                    end_marks=[e for e in sides[0]['marks'] if e.get('word_id')==last['id'] and
                               e.get('visual_vote')=='D' and e.get('geometry_strength')=='high']
                    if end_marks:
                        anchor=dict(sides[0],boundary_deleted=end_marks[0]['id'])
                for side in sides:
                    if any(e.get('visual_vote')=='D' and letters(e.get('reading',''))==letters(oldspan) for e in side['marks']):
                        anchor=dict(side)
                        break
            anchor['box'] = anchor['line']
            plan.append((anchor,i,oldspan,[newspan],True,False))
        elif subset:
            # A word seen only by the second pass remains an alternative at
            # the adjacent anchor unless there is physical insertion evidence.
            if b<len(records):
                inserts_before[b]=' '.join(new[a:b])
            elif plan:
                r,idx,value,alts,flag,add=plan[-1]
                plan[-1]=(r,idx,value,[*alts,value+' '+newspan],True,add)
    if inserts_before:
        for idx,(r,pos,value,alts,flag,added) in enumerate(plan):
            prefix=inserts_before.get(r.get('order'))
            if prefix:
                plan[idx]=(r,pos,value,[*alts,prefix+' '+value],True,added)
    plan=apply_marks(plan,events,lines)
    return make_result(raw,plan,events,size,raw_matches,False)

def apply_marks(plan,events,lines):
    """Require position, a geometric mark, and an independent crop reading."""
    by_id={l['id']:l for l in lines}
    for e in sorted(events,key=lambda item:item['type']=='insertion'):
        kind=e['type']
        if not e.get('reading') or e.get('visual_vote') not in ('D','I','K'):
            continue
        line=by_id[e['line_id']]
        members=[i for i,(r,*_) in enumerate(plan) if r['line']['id']==line['id']]
        if not members:
            continue
        x0,_,x1,_=line['bbox']
        ex0,_,ex1,_=e['bbox']
        target=((ex0+ex1)/2-x0)/max(1,x1-x0)
        lens=[len(plan[i][2])+1 for i in members]
        length=sum(lens)
        offset=0
        positions=[]
        for n in lens:
            positions.append((offset+n/2)/max(1,length))
            offset+=n
        candidate=letters(e['reading'])
        if kind=='strike':
            options=[]
            for i,frac in zip(members,positions):
                r,idx,val,alts,flag,added=plan[i]
                if len(val.split())!=1 or not val or abs(frac-target)>0.16:
                    continue
                # Fuzzy recognition of an obscured word stays in the reviewer.
                agreed=letters(val)==candidate
                crossed=e.get('visual_vote')=='D'
                boundary=r.get('boundary_deleted')==e['id'] and crossed
                if not (agreed or boundary):
                    continue
                following=plan[i+1][2] if i+1<len(plan) else ''
                traces=[v for v in events if v['type']=='strike' and v.get('word_id')==e.get('word_id') and v.get('stroke')]
                rewrite=(len(traces)>1 and len(candidate)>=4 and len(letters(following))>=3
                         and SequenceMatcher(None,candidate,letters(following),autojunk=False).ratio()>=0.7
                         and not e.get('evidence',{}).get('multiple_word_overlap'))
                # A repeated, closely related rewritten word plus multiple black
                # traces can explain a retained deletion even if one reader calls it intact.
                if boundary or (agreed and (crossed or rewrite)):
                    options.append(i)
            if len(options)==1:
                i=options[0]
                r,idx,val,alts,flag,added=plan[i]
                e.update(action='omitted',before=val,after='')
                plan[i]=(r,idx,'',alts,True,False)
        elif kind=='insertion' and e.get('anchored_word_id'):
            near=[i for i,f in zip(members,positions) if abs(f-target)<0.18 and letters(plan[i][2])==candidate]
            if len(near)==1:
                i=near[0]
                r,idx,val,alts,_,_=plan[i]
                plan[i]=(dict(r,box=e),idx,val,alts,True,False)
                e.update(action='placed',after=val)
            else:
                # Only insert at an identified replacement anchor. If the
                # struck word is illegible, offer the crop in the review panel.
                replaced=next((v for v in events if v.get('action')=='omitted' and v.get('word_id')==e['anchored_word_id']),None)
                if replaced and len(e['reading'].split())==1:
                    i=min(zip(members,positions),key=lambda pair:abs(pair[1]-target))[0]
                    r,idx,val,alts,_,_=plan[i]
                    if not val:
                        plan[i]=(dict(r,box=e),None,e['reading'],[''],True,True)
                        e.update(action='placed',after=e['reading'])
    return plan

def make_result(raw, plan, events, size, raw_matches, fallback):
    text = ''
    tokens = []
    last_i = -1
    for k,(r,i,value,alts,conflict,added) in enumerate(plan):
        if not value:
            continue
        line = r['line']
        separator = ' ' if text else ''
        if i is not None and last_i>=0 and i>last_i:
            if '\n' in raw[raw_matches[last_i].end():raw_matches[i].start()]:
                separator = '\n\n'
        if i is not None:
            last_i = i + max(0,len(value.split())-1)
            last_i = min(last_i,len(raw_matches)-1)
        text += separator
        start=len(text)
        text+=value
        quality='word' if r['box'] and r['box'] is not line else ('line' if line else 'none')
        box=source_box(r['box'],size)
        # Assign every unresolved edit to one nearby token below, independently of
        # whether the engine saw it in the page text.
        tokens.append(dict(id=f't{len(tokens)+1}',text=value,raw_text=raw_matches[i].group() if i is not None and len(value.split())==1 else (value if i is not None else ''),start=start,end=len(text),bbox=box,bbox_quality=quality,
                           line_id=line.get('id'),confidence=None,important=bool(conflict or added or '[?]' in value),
                           needs_review=bool(conflict or added or '[?]' in value),status='insertion' if added else 'active',
                           alternatives=alts,evidence='page_only' if fallback else ('readings_disagree' if conflict else 'two_readings_agree')))
    for event in events:
        row=[t for t in tokens if t['line_id']==event['line_id']]
        if not row:
            continue
        ex=source_box(event,size)
        if not ex:
            continue
        def distance(t):
            box=t.get('bbox')
            return abs(box[0]+box[2]/2-ex[0]-ex[2]/2) if box else 2
        choice=min(row,key=distance)
        choice['needs_review']=choice['important']=True
        choice.setdefault('edit_ids',[]).append(event['id'])
    if fallback:
        text=raw
        for token,m in zip(tokens,raw_matches):
            token.update(start=m.start(),end=m.end(),text=m.group())
    return dict(raw_text=raw,reconstructed_text=text,text=text,tokens=tokens,
                requires_full_review=fallback,needs_review=fallback or any(t['needs_review'] for t in tokens),
                edits=[dict(e,bbox=source_box(e,size),page_bbox=e['bbox']) for e in events])
