"""Test split and release check. Prediction runs on the inputs before labels are joined."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json, re

p = Path(__file__).resolve().parent
RESERVED_YEARS = frozenset({2011, 2013, 2014, 2015, 2016, 2019, 2021, 2022, 2023, 2026})
BANDS = {'low': (2, 3), 'mid': (5, 8), 'high': (9, 10)}

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')

def fingerprint(text):
    raw = ' '.join(re.findall(r'[a-z]+',text.lower()))
    return sha256(raw.encode()).hexdigest()

def split_check(train, unseen):
    errors = []
    known = {r['digest'] for r in train}
    test = {r['digest'] for r in unseen}
    if known & test:
        errors.append('A test manuscript also occurs in development.')
    if len(test) != len(unseen):
        errors.append('The test set contains duplicated manuscripts.')
    declared = {r['year'] for r in unseen}
    if declared - RESERVED_YEARS:
        errors.append('The test set includes a year already used in this project.')
    if declared & {r.get('year') for r in train}:
        errors.append('A blind-test year has development samples.')
    if len(declared) < 3:
        errors.append('Blind test needs at least three unused exam years.')
    n = Counter()
    for r in unseen:
        if not r.get('primary_source') or not r.get('prompt_source') or not r.get('teacher_evidence'):
            errors.append('Missing teacher or prompt evidence for ' + r['id'])
        y = r['score']
        for b, (a, z) in BANDS.items():
            if a <= y <= z:
                n[b] += 1
    for band in BANDS:
        if not n[band]:
            errors.append('No teacher-marked script in band ' + band)
    if not {8, 10} <= {r['score'] for r in unseen}:
        errors.append('Blind test needs both an exact 8 and an exact 10.')
    return errors, n

def predictions_check(labels, predictions, known_complaints):
    scores = {r['id']: r['prediction'] for r in predictions}
    if len(scores) != len(predictions) or {r['id'] for r in labels} != scores.keys():
        return ['Predictions and labels do not have the same unique IDs.']
    if any(not isinstance(s, int) or not 0 <= s <= 10 for s in scores.values()):
        return ['The grader must return integer scores in [0, 10].']
    errors = []
    for r in labels:
        expected, actual = r['score'], scores[r['id']]
        if expected <= 3 and actual > 4:
            errors.append(f'{r["id"]}: low-score script overestimated ({expected} to {actual}).')
        if expected >= 9 and actual <= 7:
            errors.append(f'{r["id"]}: top-band script underestimated ({expected} to {actual}).')
    ten = [scores[r['id']] for r in labels if r['score']==10]
    eight = [scores[r['id']] for r in labels if r['score']==8]
    if not ten or not eight or min(ten) <= max(eight):
        errors.append('The score-10 group must finish above the score-8 group.')
    if not known_complaints or any(s>3 for s in known_complaints.values()):
        errors.append('Known 2-point complaint regressions must score at most 3.')
    return errors
