"""Score unmarked submissions with task verification and the existing grade bands."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from task_grounding import GroundedReader, HERE

sys.path.insert(0, str(HERE.parent / 'v33'))
from upper_slot import apply as select_upper_slot
from writing import revise_result
from action_evidence import verify
from communicative import MODEL, local_server, spans
from confirmation import confirm
from grade import reviewed_direction
from replay_gate import manuscript_findings
from score_inputs import read, write
from score_upper_band import main as score_incumbent
from base_without_task import predict as estimate_without_prompt


def read_evidence(reader, task, text):
    evidence = verify(reader.examine(task, text), text, spans)
    return confirm(reader, reviewed_direction(evidence), text)


def estimate_with_prompt(rows):
    if not rows:
        return {}
    with TemporaryDirectory(dir=HERE) as tmp:
        directory = Path(tmp)
        paths = [directory / f'{index}.json' for index in range(len(rows))]
        for path, row in zip(paths, rows, strict=True):
            write(path, row)
        output = directory / 'incumbent.json'
        score_incumbent(paths, output)
        return {row['key']: row['prediction'] for row in read(output)['predictions']}


def finish_scores(cases, evidence, marks):
    if marks.keys() != cases.keys() or evidence.keys() != cases.keys():
        raise ValueError('The scorer did not return evidence and a base mark for each manuscript')
    top_cases = {key: case for key, case in cases.items() if marks[key] >= 9}
    findings = manuscript_findings(top_cases) if top_cases else {}
    scored = []
    for key, case in cases.items():
        grammar = findings.get(key, [])
        result = revise_result({'id': key, 'incumbent': marks[key], 'evidence': evidence[key], 'grammar': grammar},
                               case['text'])
        scored.append(select_upper_slot(result, case['text']))
    return scored


def score_rows(rows):
    cases = {}
    with_prompt, without_prompt = [], []
    for row in rows:
        if set(row) - {'key', 'id', 'group', 'task', 'text'} or row['key'] in cases:
            raise ValueError('Use unique unmarked submissions')
        cases[row['key']] = row
        if (row['task'].get('brief') or '').strip():
            with_prompt.append(row)
        else:
            without_prompt.append(row)
    if not cases:
        return []
    with local_server('vulkan', MODEL, HERE / 'candidate-reader.log', context_size=5120) as (session, address):
        reader = GroundedReader(session, address)
        evidence = {key: read_evidence(reader, case['task'], case['text']) for key, case in cases.items()}
    marks = estimate_with_prompt(with_prompt) | estimate_without_prompt(without_prompt)
    return finish_scores(cases, evidence, marks)
