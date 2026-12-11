"""Correct a source-verified alias allegation before the later scoring reviews."""

from pathlib import Path
import sys

if __package__:
    from .alias_review import review_assigned_signature
else:
    from alias_review import review_assigned_signature


def correct_initial(initial, task, text):
    """Replace a false disclosure, re-score at the same base mark, then show the alias."""
    evidence = initial['evidence']
    if evidence['prompt']['status'] == 'unknown':
        return initial
    rows = evidence['requirements']
    correction = review_assigned_signature(task.get('brief') or '', text, rows)
    if correction is None:
        return initial

    # v39 keeps a properly satisfied prohibition out of positive scoring evidence.
    rows = list(rows)
    rows[correction['index']] = correction['disclosure']
    active = [row for row in rows if not (row.get('restriction') and row['status'] == 'complete')]
    completed = [row for row in rows if row.get('restriction') and row['status'] == 'complete']

    signature = correction['signature']
    alias_clause = signature['basis'].split('.', 1)[1]
    alias_bases = {' '.join(part.strip().rstrip('.').split()).casefold()
                  for part in (signature['basis'], alias_clause)}
    active = [row for row in active if row.get('restriction') or
              ' '.join(row.get('basis', '').strip().rstrip('.').split()).casefold() not in alias_bases]

    v39 = str(Path(__file__).resolve().parents[2] / 'v39')
    if v39 not in sys.path:
        sys.path.insert(0, v39)
    from serve_v39 import finish_scores

    key = initial['id']
    submission = {'key': key, 'task': {**task, 'type': 'small', 'points': task.get('points') or []}, 'text': text}
    scored, = finish_scores({key: submission}, {key: {**evidence, 'requirements': active}}, {key: initial['incumbent']})
    shown = scored['evidence']
    observation = {'kind': '指定署名核对', 'scope': 'supporting', 'basis': signature['basis'],
                   'quotes': signature['quotes'], 'meaning': '结尾使用了题面指定的署名。',
                   'impact': '落款已核对，本项未单独加分。'}
    observations = list(shown['observations'])
    if observation not in observations:
        observations.append(observation)
    for error in scored['grammar']:
        quote = {field: error[field] for field in ('text', 'start', 'end')}
        note = {'kind': 'local', 'scope': 'supporting', 'quotes': [quote],
                'meaning': error['message'], 'impact': '本地语法复核提示'}
        if note not in observations:
            observations.append(note)

    return {**initial, **scored,
            'evidence': {**shown, 'requirements': [*shown['requirements'], *completed], 'observations': observations},
            'assigned_alias_review': {'initial_mark': initial['prediction'], 'initial_band': initial['decision']['range'],
                                      'source_start': signature['basis_start'], 'source_end': signature['basis_end']}}
