"""Historical comparison. Archived incumbent predictions are never a live lookup."""
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / 'v29'
sys.path.insert(0, str(PREVIOUS))
from replay import load_cases
from communicative import fingerprint, signature, spans, task_input
from action_evidence import verify
from grade import reviewed_direction
from benchmarks.evaluate import score
from benchmarks.quality_gate import compare
from collect import body, languagetool_check
from confirmation import SYSTEM as CONFIRM_SYSTEM, requested_checks
from diagnose import tests as behavior_tests

from evidence_gate import select


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def manuscript_findings(cases):
    # Java reports offsets in UTF-16 code units. Store exact snippets and
    # Python offsets relative to the submitted manuscript.
    scan = {key: body(case['text']) for key, case in cases.items()}
    items = languagetool_check([{'key': key, 'text': text} for key, text in scan.items()],
                               include_replacements=True)
    result = {}
    for key, marks in items.items():
        text = scan[key]
        start = cases[key]['text'].find(text)
        original = text.encode('utf-16-le')
        located = []
        for m in marks:
            if m['type'] != 'grammar' or m['kind'] != 'GRAMMAR' or not m['replacements'] or start < 0:
                continue
            offset = len(original[:2*m['start']].decode('utf-16-le'))
            at = len(original[:2*m['end']].decode('utf-16-le'))
            if offset >= at or at > len(text):
                continue
            located.append({**m, 'start': start+offset, 'end': start+at, 'text': text[offset:at]})
        result[key] = located
    if set(result) != set(cases):
        raise ValueError('Grammar result does not cover the requested texts')
    return result


def load_evidence(cases):
    raw = [json.loads(line) for line in (PREVIOUS/'evidence-replay.ndjson').read_text('utf8').splitlines()]
    result = {}
    reader = signature()
    for row in raw:
        key = row['id']
        case = cases[key]
        expected = fingerprint([reader, task_input(case['task']), case['text']])
        if key in result or row['input_sha256'] != expected:
            raise ValueError(f'Mismatched evidence for {key}')
        result[key] = reviewed_direction(verify(row['evidence'], case['text'], spans))
    if result.keys() != cases.keys():
        raise ValueError('Replay evidence coverage changed')
    return result


def confirmation_selection(evidence,cases):
    selected = {key: value for key,value in evidence.items() if requested_checks(value)}
    check = fingerprint([signature(), CONFIRM_SYSTEM, {key: (e,cases[key]['text']) for key,e in selected.items()}])
    return selected,check


def load_confirmed(evidence,cases):
    selected,check = confirmation_selection(evidence,cases)
    output = read(HERE/'confirmed.json')
    if output['signature'] != check or output['rows'].keys() != selected.keys():
        raise ValueError('Missing, stale or incomplete independent evidence')
    return evidence | output['rows']


def changes(evidence, findings, use_grammar, allow_recoverable):
    # These comparisons use earlier actual research scores for the specific
    # variants where both marks are present, without interpreting them as labels.
    old = read(HERE.parent/'v25/decision-check-results.json')
    observed = []
    for pair in old:
        original, edited = pair['original'], pair['edited']
        before = select(pair['prior_mark'],evidence[original],findings[original] if use_grammar else None,
                        allow_recoverable=allow_recoverable)
        after = select(pair['edited_mark'],evidence[edited],findings[edited] if use_grammar else None,
                       allow_recoverable=allow_recoverable)
        observed.append({'control': edited, 'prior': [pair['prior_mark'], pair['edited_mark']],
                         'after': [before.score, after.score], 'after_band': [after.low, after.high],
                         'nonincreasing': after.score <= before.score, 'reasons': after.reasons})
    return observed


def export_metrics(result):
    for name, data in result['results'].items():
        fixed = data['fixed_92']
        print(name, fixed['overall'], fixed['by_band'], fixed['same_task_pairs']['overall'])


def write_review_csv(output):
    selected = output['results']['localized-grammar']['fixed_92']['records']
    path = HERE.parents[1]/'outputs/考研小作文-v30-92篇逐篇复测.csv'
    with path.open('w',encoding='utf-8-sig',newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['卷号','年份','来源','参考下界','参考上界','原给分','本轮给分','本轮档次','有向误差','档次依据'])
        for row in selected:
            decision = output['records']['localized-grammar'][row['id']]
            writer.writerow([row['id'],row['year'],row['source_url'],*row['reference'],decision['old'],
                             row['prediction'],'–'.join(map(str,decision['band'])),row['signed_error'],
                             '。'.join(decision['reasons'])])


def main():
    archive, fixtures = load_cases()
    cases = archive | fixtures
    evidence = load_evidence(cases)
    findings = manuscript_findings(cases)
    ref = read(PREVIOUS/'benchmarks/reference.json')
    base = {row['id']: row['baseline_prediction'] for row in ref['fixed_92']}
    supplement = ref['supplements']['same_manuscript_4_6']
    base[supplement['key']] = supplement['historical_prediction']
    if base.keys() != archive.keys() | {supplement['key']}:
        raise ValueError('Wrong incumbent cohort')
    original = score(ref, base)
    output = {'scope': 'fixed historical development, replay using stored incumbent predictions',
              'behavior_scope': 'v29 evidence controls retested; separate six archived-base score pairs',
              'results': {'incumbent': original}, 'records': {}, 'acceptance': {}}
    variants = [('task-evidence', evidence, False, False),('grammar-confirmation',evidence,True,False)]
    if (HERE/'confirmed.json').is_file():
        combined = load_confirmed(evidence,cases)
        variants.extend([('targeted-recheck',combined,True,False),('localized-grammar',combined,True,True)])
    for mode, ec, use_grammar, allow_recoverable in variants:
        decisions = {key: select(mark,ec[key],findings[key] if use_grammar else None,
                                 allow_recoverable=allow_recoverable) for key,mark in base.items()}
        group = score(ref, {key: decision.score for key, decision in decisions.items()})
        output['results'][mode] = group
        controls = behavior_tests(ec,'direction')
        decision_checks = changes(ec,findings,use_grammar,allow_recoverable)
        acceptance = compare(group['fixed_92'], original['fixed_92'], controls)
        acceptance['evidence_controls'] = controls
        acceptance['archived_base_controls'] = decision_checks
        acceptance['accepts_replacement'] &= all(x['nonincreasing'] for x in decision_checks)
        output['acceptance'][mode] = acceptance
        output['records'][mode] = {key: {'score': item.score, 'band': [item.low,item.high],
                                        'old': base[key], 'reasons': item.reasons, 'grammar': findings[key]}
                                   for key, item in decisions.items()}
    output['unknown_prompt_reference_10'] = [r['id'] for r in ref['fixed_92'] if r['reference']==[10,10]
                                           and evidence[r['id']]['prompt']['status']=='unknown']
    (HERE/'gate-report.json').write_text(json.dumps(output, ensure_ascii=False, indent=2)+'\n', 'utf8')
    export_metrics(output)
    if 'localized-grammar' in output['results']:
        write_review_csv(output)
    print('Eligible for replacement:', {k:v['accepts_replacement'] for k,v in output['acceptance'].items()})


if __name__ == '__main__':
    main()
