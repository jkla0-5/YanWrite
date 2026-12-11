"""Choose the upper half of the existing 7–8 band after two verified recipient answers."""
from recipient_answers import ANSWERS, QUESTIONS, eligible, examine
from recipient_coordination import recover_basis
from event_scope import FLAGS, check


class SourceQuestions:
    def __init__(self, reader):
        self.reader = reader

    def call(self, system, data, schema, cap):
        result = self.reader.call(system,data,schema,cap)
        if system == QUESTIONS:
            return {'questions':[{**q,'basis':recover_basis(data['assignment'],q['basis'])}
                                 for q in result['questions']]}
        if system != ANSWERS:
            raise ValueError('Unexpected operation')
        return result


def allows_credit(details):
    if not details or not all(key in details for key in FLAGS):
        return False
    # Two incompatible assertions about a single continuing fact preclude affirmative credit.
    # This also covers a reader that alleges this problem but cites one sentence twice.
    unresolved = all(details[key] for key in FLAGS[:-1]) and not details['reconciled']
    return not unresolved


def observe(reader,task,text):
    answers = examine(SourceQuestions(reader),task.get('brief',''),text)
    review = check(reader,{'task':task,'text':text}) if answers['verified_pair'] else None
    return {'answers':answers,'event_review':review,'credit':answers['verified_pair'] and allows_credit(review)}


def apply(result, finding):
    if not eligible(result) or not finding['credit']:
        return result
    notes = list(result['evidence']['observations'])
    for row in finding['answers']['answers']:
        notes.append({'kind':'strength','scope':'core','quotes':[row['quote']],
                      'meaning':row['question']+' — '+row['answer'], 'impact':'收件人可从原句取得这一项信息'})
    reason = '题面要求的两项独立信息都有明确原句，收件人能据此理解。局部措辞仍有瑕疵，7–8 分档取 8 分。'
    return {**result,'prediction':8,'reasons':[reason],'decision':{**result['decision'],'reasons':[reason]},
            'evidence':{**result['evidence'],'observations':notes},'recipient_credit':finding}
