"""Confirm an explicitly prescribed signature against the last nonempty line."""
import re

from candidate import finish_scores


NAME = r"[A-Za-z][A-Za-z'’\-]*(?:[ \t]+[A-Za-z][A-Za-z'’\-]*){0,3}"
MANDATED = re.compile(rf'(?:请\s*)?(?:署名|签名)(?:\s*(?:为|用))?\s*["“]?(?P<name>{NAME})["”]?[。.!！]?', re.I)


def update_signature(evidence, text):
    if evidence['prompt']['status'] == 'unknown':
        return evidence
    end = len(text.rstrip())
    if not end:
        return evidence
    preceding = max(text.rfind('\n', 0, end), text.rfind('\r', 0, end)) + 1
    signing_line = text[preceding:end].lstrip()
    last = {'text': signing_line, 'start': end - len(signing_line), 'end': end}
    signed = last['text'].casefold().split()
    updated = []
    for row in evidence['requirements']:
        match = MANDATED.fullmatch(row['basis'].strip())
        if match and signed == match['name'].casefold().split() and row['status'] != 'complete':
            row = {**row, 'status': 'complete', 'quotes': [last], 'meaning': '正文末行使用了题面指定的署名',
                   'impact': '已核对落款'}
        updated.append(row)
    if updated == evidence['requirements']:
        return evidence
    return {**evidence, 'requirements': updated}


def review_signature(result, task, text):
    evidence = update_signature(result['evidence'], text)
    if evidence is result['evidence']:
        return result
    key = result['id']
    scoring_input = {'key': key, 'task': {**task, 'type': 'small', 'points': task.get('points') or []}, 'text': text}
    corrected, = finish_scores({key: scoring_input}, {key: evidence}, {key: result['incumbent']})
    corrected['signature_review'] = {'initial_mark': result['prediction'], 'initial_band': result['decision']['range']}
    for item in corrected['grammar']:
        quote = {field: item[field] for field in ('text', 'start', 'end')}
        note = {'kind': 'local', 'scope': 'supporting', 'quotes': [quote], 'meaning': item['message'],
                'impact': '本地语法复核提示'}
        if note not in corrected['evidence']['observations']:
            corrected['evidence']['observations'].append(note)
    return corrected
