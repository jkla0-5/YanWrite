"""Check what is asserted about the same event and time before calling two facts contradictory."""
import sys

from disclosure import HERE, LocalReader, MODEL, local_server
from communicative import obj, spans, string
from live_archive import build_inputs
from score_inputs import digest, read, write
from sealed import verified
from serve_v36 import restrict_network


QUESTION = """Interpret the English manuscript in its entirety, in light of its assignment. Extract any two statements which might seem incompatible about an important fact. Give their exact sentence IDs, or zero if absent. Decide each boolean on its own evidence: are the two propositions about the same entity or event, at the same relevant time, both asserted by the writer as facts, and mutually exclusive? Does a correction, qualification, chronological change, different event, hypothesis, or other sentence reconcile them? Assert mutual exclusion only if both cannot simultaneously be true. A prior belief, quoted mistake, or a would-have counterfactual is not a second actual outcome. If no apparent mismatch exists use zero for both indices, false for the first four flags. Use all of the letter even if only two sentences are cited."""
FLAGS = ('same_referent','same_time','both_asserted','mutually_exclusive','reconciled')


def check(reader, case):
    brief = case['task'].get('brief', '')
    sentences = spans(case['text'])
    if not brief or not sentences:
        return {'conflict':False,'status':'unknown','quotes':[]}
    index = {'type':'integer','minimum':0,'maximum':len(sentences)}
    schema = obj({'account':string(),'first':index,'second':index, **{k:{'type':'boolean'} for k in FLAGS}})
    row = reader.call(QUESTION, {'task':brief,'sentences':{str(i):s['text'] for i,s in enumerate(sentences,1)}},schema,240)
    quotes = [sentences[i-1] for i in dict.fromkeys([row['first'],row['second']]) if i]
    confirmed = len(quotes)==2 and all(row[f] for f in FLAGS[:-1]) and not row['reconciled']
    return {**row, 'conflict':confirmed,'quotes':quotes}


def main():
    sys.addaudithook(restrict_network)
    cases = {}
    # These comparisons introduce other communicative situations; none carries a teacher grade.
    for key, brief, text, expected in [
        ('prior-failure','向导师报告作品获奖并致谢','My first entry failed last year. Thanks to your advice, my new entry won first prize this year.',False),
        ('final-results','向导师报告作品获奖并致谢','The final official result says my entry won first prize. The same final official result says my entry won no prize at all.',True),
        ('rescheduled','邀请同学出席音乐会','We had announced Thursday. The organiser has moved the concert to Friday evening. Please come if you can.',False),
        ('concert-conflict','邀请同学出席音乐会','Please join our only concert this Friday evening. The only concert is definitely on Thursday and there is no concert on Friday.',True),
        ('two-books','向书店说明退书情况','The atlas arrived damaged. The novel arrived in excellent condition. Please refund the price of the atlas.',False),
        ('one-book','向书店说明退书情况','I received just one copy of the atlas. When it arrived, its cover was completely undamaged. At the moment of delivery that very cover was torn in half.',True),
        ('rumor','告诉新生报到地点','Someone suggested the gym. That suggestion was rejected. Registration is in the library.',False),
        ('meeting-place','告诉新生报到地点','Our one registration desk is only in the gym all morning. At exactly the same time it is only in the library, a different building.',True),
        ('condition','说明是否愿意参加活动','I would decline if the event were on Sunday. It is on Saturday and I am delighted to accept.',False),
        ('two-writers','回复活动邀请','My colleague cannot come on Friday. I will be there on Friday. I look forward to it.',False),
    ]:
        cases[key] = ({'text':text,'task':{'brief':brief}},expected)
    _, historical = build_inputs(verified())
    for k in ('yunyi-smith-case-1','2012英一','2009-5','2009-10','2018-small'):
        cases[k] = (historical[k],None)
    path = HERE / 'event-scope-results.json'
    signature = digest([cases, (HERE/'event_scope.py').read_text(encoding='utf8')])
    cache = read(path) if path.exists() else {'signature':signature,'rows':{},'checks':{}}
    if signature != cache['signature']:
        raise ValueError('Reader or cases changed')
    with local_server('cpu',MODEL,HERE/'event-scope-reader.log',context_size=4096) as (session,url):
        reader = LocalReader(session,url)
        for key,(case,expected) in cases.items():
            if key in cache['rows']:
                continue
            row = check(reader,case)
            cache['rows'][key] = row
            if expected is not None:
                cache['checks'][key] = {'expected':expected,'passed':row['conflict']==expected}
            write(path,cache)
            print(key,row['conflict'],flush=True)


if __name__ == '__main__':
    main()
