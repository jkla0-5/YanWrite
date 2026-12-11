"""Check whether a reader can recover two distinct substantive answers despite local wording flaws."""
import sys

from disclosure import HERE, LocalReader, MODEL, local_server
from communicative import arr, obj, spans, string
from live_archive import build_inputs
from score_inputs import digest, read, write
from sealed import verified
from serve_v36 import restrict_network


QUESTIONS = """Consider only the original writing assignment. List the concrete questions that the recipient needs this author to answer, one distinct explicit communicative task per question. Return zero to four questions. Exclude signatures, format, word counts, politeness, and plausible extra details. For each give an exact substring from the assignment that requires it. Keep separate a requested recommendation and reasons for it, or a requested event time and location. Never split one requested fact into two paraphrases."""
ANSWERS = """Act as the recipient of the manuscript. For each question give the actual answer that you can extract and the shortest English phrase in the text proving it. Copy the phrase exactly and give its sentence number. If you would have to supply a missing action or detail yourself, set guessed true. If all you have is a promise to provide the answer later, a description of writing intent, or an empty formula, set only_intent true. Read the full text including later corrections; when incompatible answers remain set conflicting true. Inelegant wording alone does not prevent recovering a definite answer. Never fill an answer out of general knowledge or the assignment. For absent answers use empty phrase and index 0."""


def examine(reader, brief, text):
    proof = obj({'question':string(),'basis':string()})
    raw = reader.call(QUESTIONS,{'assignment':brief},obj({'questions':arr(proof,4)}),250)
    prompts = raw['questions']
    if not prompts or any(not q['basis'].strip() or q['basis'] not in brief for q in prompts):
        return {'verified_pair':False,'questions':prompts,'answers':[]}
    quotes = spans(text)
    item = obj({'answer':string(),'phrase':string(),'sentence':{'type':'integer','minimum':0,'maximum':len(quotes)},
                **{k:{'type':'boolean'} for k in ('guessed','only_intent','conflicting')}})
    numbered = {str(i):q['question'] for i,q in enumerate(prompts,1)}
    answers = reader.call(ANSWERS,{'questions':numbered,'sentences':{str(i):q['text'] for i,q in enumerate(quotes,1)}},
                          obj(dict.fromkeys(numbered,item)),500)
    found = []
    for i, question in enumerate(prompts,1):
        row = answers[str(i)]
        index, phrase = row['sentence'],row['phrase']
        located = None
        if 0 < index <= len(quotes) and phrase.strip():
            sentence = quotes[index-1]
            pos = sentence['text'].find(phrase)
            if pos >= 0:
                start = sentence['start']+pos
                located = {'text':phrase,'start':start,'end':start+len(phrase)}
        found.append({**question,**row,'quote':located,'valid':bool(located and row['answer'].strip()
                      and not any(row[f] for f in ('guessed','only_intent','conflicting')))})
    disjoint = any(a['phrase']!=b['phrase'] and (a['quote']['end']<=b['quote']['start'] or b['quote']['end']<=a['quote']['start'])
                   for i,a in enumerate(found) for b in found[i+1:] if a['valid'] and b['valid'] and a['basis']!=b['basis'])
    return {'verified_pair':disjoint and all(q['valid'] for q in found),'questions':prompts,'answers':found}


def eligible(row):
    e = row['evidence']
    positive = ('effective','excellent')
    return (row['incumbent']==7 and row['prediction']==7 and e['prompt']['status']=='known'
            and e['language']['status']=='uneven' and e['language']['quotes']
            and e['organization']['status'] in positive and e['specificity']['status'] in positive
            and e['purpose']['status']=='complete' and e['audience']['status']=='matched' and e['tone']['status']=='appropriate'
            and all(e[p]['quotes'] for p in ('purpose','audience','tone','organization','specificity'))
            and len(e['requirements'])>=2 and all(r['status']=='complete' and r['quotes'] for r in e['requirements'])
            and not any(o['kind'] in ('blocking','role_reversal') and o['scope']=='core' for o in e['observations']))


def main():
    sys.addaudithook(restrict_network)
    _,inputs = build_inputs(verified())
    task = '给教授推荐一处本地景点，并说明推荐理由。'
    event = '邀请同学参加读书会，告知活动时间、地点。'
    cases = {
        'clear':(task,'Do visit the harbour museum. Its original fishing boats show how the town developed.',True),
        'empty':(task,'A place here is worth visiting. I will give my reason when you come.',False),
        'place-only':(task,'Please visit Mill Park. I look forward to your reply.',False),
        'inferable':(task,'I recommend the city library, although my sentence is not very good. You can read maps of the town from 1650 there.',True),
        'schedule':(event,'Please join our book club on Monday at noon. We meet in the east reading room.',True),
        'promise':(event,'Please join us at noon on Monday. I will let you know the meeting place later.',False),
        'contradiction':(event,'Please come to our book club on Monday at noon in Hall A. It is only in Hall B, a different building, at exactly that time.',False),
        'single-task':('写信感谢导师的帮助。','Thank you for your help. I am grateful for your support.',False),
    }
    archive = read(HERE.parent/'v38/http-cohort-checkpoint.json')['outcomes']
    for k,row in archive.items():
        if 'prediction' in row and eligible(row):
            cases[k]=(inputs[k]['task']['brief'],inputs[k]['text'],None)
    path = HERE/'recipient-answers.json'
    stamp = digest((HERE/'recipient_answers.py').read_text(encoding='utf8'))
    data = read(path) if path.exists() else {'signature':stamp,'readings':{},'checks':{}}
    if data['signature']!=stamp:
        raise ValueError('The answer extraction experiment changed')
    with local_server('cpu',MODEL,HERE/'recipient-answers-reader.log',context_size=5120) as (session,url):
        reader = LocalReader(session,url)
        for k,(brief,text,expected) in cases.items():
            if k in data['readings']:
                if data['readings'][k]['input_hash']!=digest([brief,text]):
                    raise ValueError('Input changed')
                continue
            row = examine(reader,brief,text)
            data['readings'][k] = {**row,'input_hash':digest([brief,text])}
            if expected is not None:
                data['checks'][k] = {'expected':expected,'passed':row['verified_pair']==expected}
            write(path,data)
            print(k,row['verified_pair'],flush=True)


if __name__ == '__main__':
    main()
