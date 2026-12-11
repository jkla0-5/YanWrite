"""The established occasion check can retry with a separately read, source-anchored task event."""
from pathlib import Path

from communicative import LocalReader, MODEL, ReadingError, local_server, obj, spans, string
from occasion_grade import apply_occasion, exact_support
from occasion_reading import MINIMUM_SUPPORT, TASK_EVENT, compare_independent_events, support


def full_english_prompt(brief):
    letters = [character for character in brief if character.isalpha()]
    return bool(letters and sum(character.isascii() for character in letters) >= .9 * len(letters)
                and len(spans(brief)) >= 2)


def assigned_event(reader, brief):
    clauses = spans(brief)
    if not clauses:
        return None
    finding = reader.call(TASK_EVENT, {'题干分句': {str(i): clause['text'] for i, clause in enumerate(clauses, 1)}},
                          obj({'clause': {'type': 'integer', 'minimum': 0, 'maximum': len(clauses)},
                               'event': string()}), 180)
    number, event = finding['clause'], finding['event'].strip()
    if type(number) is not int or not 0 <= number <= len(clauses) or bool(number) != bool(event):
        raise ValueError('The assigned occasion has no matching source clause')
    if not number:
        return None
    # The instruction may refer back to the scenario in the preceding sentence.
    start = clauses[max(0, number - 2)]['start']
    end = clauses[number - 1]['end']
    return event, brief[start:end]


def recover_occasions(submissions, *, log_dir, on_check=None):
    """Retry after unsuccessful standard triage, using both original readers and the full manuscript."""
    if not submissions:
        return {}
    logs = Path(log_dir)
    findings = {}
    try:
        logs.mkdir(parents=True, exist_ok=True)
        with (local_server('cpu', log_name=logs / 'focused-votes.log', context_size=2048) as (session4, address4),
              local_server('cpu', MODEL, logs / 'focused-evidence.log', context_size=5120) as (session9, address9)):
            reader = LocalReader(session9, address9)
            for key, item in submissions.items():
                task, text = item['task'], item['text']
                brief = task.get('brief') or ''
                assigned = assigned_event(reader, brief)
                if assigned is None or not text.strip():
                    findings[key] = {'status': 'unconfirmed'}
                else:
                    event, basis = assigned
                    votes = support(session4, address4, {'brief': event}, text)
                    result = {'status': 'unconfirmed', 'focused_votes': votes, 'focused_task_basis': basis,
                              'focused_event': event}
                    if min(votes.values()) >= MINIMUM_SUPPORT:
                        detail = compare_independent_events(reader, task, text)
                        if detail['status'] == 'different' and not exact_support(detail, brief, text):
                            detail['status'] = 'unconfirmed'
                        result.update(detail)
                    findings[key] = result
                if on_check is not None:
                    on_check(key, findings[key])
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
        raise ReadingError('本机未能完成题面事由补查，请重新评分。') from error
    return findings


def eligible(result, task):
    evidence = result['evidence']
    return (not result.get('occasion_review') and
            full_english_prompt(task.get('brief') or '') and evidence['prompt']['status'] != 'unknown' and
            evidence['purpose']['status'] == 'complete' and bool(evidence['purpose'].get('quotes')))


def apply_recovered_occasion(result, finding):
    revised = apply_occasion(result, finding)
    if revised is not result:
        return {**revised, 'occasion_review': {**finding, 'initial_mark': result['prediction'],
                                               'initial_band': result['decision']['range']}}
    return revised


def review_missed_occasion(result, task, text, *, log_dir):
    if not eligible(result, task):
        return result
    finding = recover_occasions({'submission': {'task': task, 'text': text}}, log_dir=log_dir)['submission']
    return apply_recovered_occasion(result, finding)
