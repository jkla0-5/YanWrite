"""Review a clearly different main occasion before choosing the whole-letter band."""
from pathlib import Path

from communicative import MODEL, LocalReader, ReadingError, local_server
from evidence_gate import BANDS, supported
from grade import NAMES
from occasion_reading import MINIMUM_SUPPORT, compare_independent_events, support


HERE = Path(__file__).resolve().parent
OCCASION_REASON = '正文把主要交际事由写成另一件事，无法完成题面要求的沟通。'
WEAK_LANGUAGE_REASON = '另外，正文多处表达受限，取本档较低分。'


def exact_support(evidence, brief, text):
    return (bool(evidence['task_basis']) and evidence['task_basis'] in brief and bool(evidence['quotes'])
            and all(q['text'] and text[q['start']:q['end']] == q['text'] for q in evidence['quotes']))


def read_occasions(submissions):
    """Check unlabeled task/text inputs. Open the larger reader only after a corroborating vote."""
    known = {key: item for key, item in submissions.items() if (item['task'].get('brief') or '').strip()}
    findings = {}
    if not known:
        return findings
    try:
        with local_server('cpu', log_name=HERE / 'occasion-votes.log', context_size=2048) as (session, address):
            for key, item in known.items():
                votes = support(session, address, item['task'], item['text'])
                findings[key] = {'status': 'unconfirmed', 'votes': votes}
        alerted = {key: known[key] for key, item in findings.items() if min(item['votes'].values()) >= MINIMUM_SUPPORT}
        if alerted:
            with local_server('cpu', MODEL, HERE / 'occasion-evidence.log', context_size=5120) as (session, address):
                reader = LocalReader(session, address)
                for key, item in alerted.items():
                    task, text = item['task'], item['text']
                    details = compare_independent_events(reader, task, text)
                    status = details['status']
                    if status == 'different' and not exact_support(details, task['brief'], text):
                        status = 'unconfirmed'
                    findings[key] = {**findings[key], **details, 'status': status}
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
        raise ReadingError('本机未能完成主要交际事由的核对，可重试评分。') from error
    return findings


def apply_occasion(result, finding):
    evidence = result['evidence']
    if not finding or finding['status'] != 'different' or evidence['prompt']['status'] == 'unknown':
        return result
    purpose = {**evidence['purpose'], 'status': 'contradicted', 'basis': finding['task_basis'],
               'quotes': finding['quotes'], 'meaning': finding['facts']['described'], 'impact': OCCASION_REASON}
    revised = {**result, 'evidence': {**evidence, 'purpose': purpose}, 'occasion_review': finding}
    weak = supported(evidence['language'], 'weak')
    low, high = BANDS[1]
    bound = low if weak else high
    if result['prediction'] <= bound:
        return revised
    reasons = [OCCASION_REASON]
    if weak:
        reasons.append(WEAK_LANGUAGE_REASON)
    return {**revised, 'prediction': bound, 'band': f'{low}–{high}分 · {NAMES[1]}', 'reasons': reasons,
            'decision': {'index': 1, 'range': [low, high], 'reasons': reasons}}
