"""Recheck low estimates when a later clause supplies a verified request."""
from math import floor
from pathlib import Path

import numpy as np

from candidate import finish_scores
from analytical import WEIGHTS, infer_structured
from base_without_task import LOCK, V20
from communicative import ReadingError
from examiner import submission
from reader import local_server
from score_inputs import read


HERE = Path(__file__).resolve().parent
RECOVERY_REASON = '原文后面的独立分句写清了退回物品或退款的方向，复核时计入该请求。'


def checked_requirements(evidence):
    return [{**{key: row[key] for key in ('label', 'basis', 'status', 'meaning')},
             'source': [quote['text'] for quote in row['quotes']]}
            for row in evidence['requirements']]


def recovered_requests(evidence):
    if evidence['prompt']['status'] == 'unknown':
        return []
    core = [row for row in evidence['requirements'] if row['material'] == 'core']
    if not core or any(row['status'] != 'complete' or not row['quotes'] for row in core):
        return []
    transactions = evidence.get('transactions', [])
    recovered = []
    for requirement in core:
        action = requirement.get('action')
        if action not in ('return', 'refund') or requirement.get('verified_by') != '原文语义框架':
            continue
        expected_direction = (requirement['actor'], requirement['destination'])
        related = [item for item in transactions if item['kind'] == action]
        if any(item['polarity'] == 'negated' or (item['polarity'] == 'affirmed' and
                (item['actor'], item['receiver']) == expected_direction[::-1]) for item in related):
            return []
        proof = requirement['quotes'][0]
        if any(item['polarity'] == 'unclear' and item['quote']['end'] <= proof['start'] for item in related):
            recovered.append({'action': action, 'quote': proof})
    return recovered


def review_recovered(result, task, text, *, backend='cpu'):
    evidence = result['evidence']
    if result['decision']['range'][1] > 6 or any(
            evidence[name]['status'] not in accepted for name, accepted in (
                ('purpose', ('complete',)), ('audience', ('matched',)), ('tone', ('appropriate',)),
                ('language', ('effective', 'excellent')))):
        return result
    recovered = recovered_requests(evidence)
    if not recovered:
        return result
    if any(text[proof['quote']['start']:proof['quote']['end']] != proof['quote']['text'] for proof in recovered):
        raise ReadingError('后文请求的原文位置无法核对')
    checks = checked_requirements(evidence)
    row = {'key': result['id'], 'task': {**task, 'type': 'small', 'points': task.get('points') or []}, 'text': text}
    grade_input = {**submission(row, {}), 'checked_task_requirements': checks}
    try:
        calibration = read(LOCK)
        with local_server(backend, V20 / 'tools' / WEIGHTS, HERE / 'recovery-reader.log', context_size=2048) as (session, address):
            draft = infer_structured(session, address, grade_input)
        raw = draft['scores'][0]
        calibrated = np.interp(raw, calibration['calibration_x'], calibration['calibration_y'])
        base = floor(float(calibrated) + .5)
        if base <= result['incumbent']:
            return result
        key = row['key']
        revised, = finish_scores({key: row}, {key: evidence}, {key: base})
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
        raise ReadingError('已定位后文补足的请求，本机复核中断，请重试评分。') from error
    if revised['prediction'] <= result['prediction']:
        return result
    decision_reasons = revised['decision']['reasons']
    if decision_reasons == ['正文证据支持原估分所在档次']:
        decision_reasons.clear()
    decision_reasons.append(RECOVERY_REASON)
    revised['reasons'].append(RECOVERY_REASON)
    revised['recovery_review'] = {'initial_base': result['incumbent'], 'initial_mark': result['prediction'],
                                  'confirmed_requests': recovered}
    for item in revised['grammar']:
        quote = {field: item[field] for field in ('text', 'start', 'end')}
        revised['evidence']['observations'].append({'kind': 'local', 'scope': 'supporting', 'quotes': [quote],
                                                   'meaning': item['message'], 'impact': '本地语法复核提示'})
    return revised
