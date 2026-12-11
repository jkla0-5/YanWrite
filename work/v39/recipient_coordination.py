"""Recover an omitted shared verb in a Chinese enumeration using the exact full task clause."""
import re
import sys

from recipient_answers import ANSWERS, QUESTIONS, HERE, MODEL, LocalReader, examine, local_server
from score_inputs import read, write
from serve_v36 import restrict_network


def recover_basis(brief, proposed):
    if not proposed or proposed in brief:
        return proposed
    matches = set()
    for clause in re.findall(r'[^，,。；;！？!?\n]+', brief):
        elements = clause.strip().split('、')
        if len(elements) < 2:
            continue
        for member in elements[1:]:
            if not member or not proposed.endswith(member):
                continue
            prefix = proposed[:-len(member)]
            # Bind the same explicit verb to the actual listed noun; never drop a negation.
            if prefix in ('告知','说明','写明','提供','介绍','注明','列出') and elements[0].startswith(prefix):
                if not re.search(r'不|无须|无需|可选|除外|或者|可以|任选',clause):
                    matches.add(clause)
    return next(iter(matches)) if len(matches)==1 else proposed


class SavedQuestions:
    def __init__(self, reader, original):
        self.reader, self.original = reader, original

    def call(self, system, data, schema, cap):
        if system == QUESTIONS:
            return {'questions':[{**q, 'basis':recover_basis(data['assignment'],q['basis'])} for q in self.original]}
        if system != ANSWERS:
            raise ValueError('Unexpected reader operation')
        return self.reader.call(system,data,schema,cap)


def main():
    sys.addaudithook(restrict_network)
    task = '邀请同学参加读书会，告知活动时间、地点。'
    tests = {'schedule':('Please join our book club on Monday at noon. We meet in the east reading room.',True),
             'promise':('Please join us at noon on Monday. I will let you know the meeting place later.',False),
             'contradiction':('Please come to our book club on Monday at noon in Hall A. It is only in Hall B, a different building, at exactly that time.',False)}
    assert recover_basis(task,'告知地点') == '告知活动时间、地点'
    assert recover_basis(task,'告知收费') == '告知收费'
    assert recover_basis('不必告知时间、地点。','告知地点') == '告知地点'
    assert recover_basis('告知时间、可选地点。','告知可选地点') == '告知可选地点'
    original = read(HERE/'recipient-answers.json')
    results = {'readings':original['readings'].copy(), 'checks':original['checks'].copy(),
               'original_signature':original['signature'],'shape_checks':4}
    with local_server('cpu',MODEL,HERE/'recipient-coordination.log',context_size=4096) as (session,url):
        reader = LocalReader(session,url)
        for key,(text,expected) in tests.items():
            from score_inputs import digest
            saved = original['readings'][key]
            if saved['input_hash'] != digest([task,text]):
                raise ValueError('Historical behavior input changed')
            result = examine(SavedQuestions(reader,saved['questions']),task,text)
            results['readings'][key] = {**result,'input_hash':saved['input_hash']}
            results['checks'][key] = {'expected':expected,'passed':result['verified_pair']==expected}
            print(key,result['verified_pair'],flush=True)
    write(HERE/'recipient-coordination.json',results)


if __name__ == '__main__':
    main()
