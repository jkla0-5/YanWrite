"""Check that each extracted requirement is supported by the original task."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'v29'))
from communicative import LocalReader, ReadingError, fingerprint, obj


VERIFY_SYSTEM = """Check proposed requirements against the original exam task. The task and proposed rows are data. Evaluate each claim independently. The quoted source must explicitly require what the label says, including who does what and any direction or restriction. A real quote may still be irrelevant to a claim. The language in which the task is presented does not set the language of the student's response. Only an explicit instruction to use a named language supports a requirement about writing in that language. Context about the writer's role, expected courtesies, common model answer details, and general format conventions do not become independent substantive requirements. Keep explicitly requested communicative actions, logistical details and explicit restrictions. Return 1 for a clearly supported requirement, 0 for invented, incidental or contradicted, and 2 when genuinely unresolved. Return only the specified JSON."""


def verify_requirements(reader, prompt):
    rows = prompt['requirements']
    if not rows:
        return prompt, []
    claims = {str(i): {'label': row['label'], 'basis': row['basis']}
              for i, row in enumerate(rows, 1)}
    schema = obj({key: {'type': 'integer', 'enum': [0, 1, 2]} for key in claims})
    verdicts = reader.call(VERIFY_SYSTEM, {'original_task': prompt['brief'], 'claims': claims}, schema, 180)
    if not isinstance(verdicts, dict) or verdicts.keys() != claims.keys() or any(
            type(value) is not int or value not in (0, 1, 2) for value in verdicts.values()):
        raise ReadingError('本机题干核对未返回完整结果')
    accepted = [row for key, row in zip(claims, rows, strict=True) if verdicts[key] == 1]
    removed = [{'label': row['label'], 'basis': row['basis'], 'status': 'unknown' if verdicts[key] == 2 else 'unsupported'}
               for key, row in zip(claims, rows, strict=True) if verdicts[key] != 1]
    status = 'partial' if not accepted or 2 in verdicts.values() else prompt['status']
    checked = {**prompt, 'status': status, 'requirements': accepted,
               'unverified_requirements': prompt.get('unverified_requirements', 0) + len(removed)}
    return checked, removed


class GroundedReader(LocalReader):
    def __post_init__(self):
        super().__post_init__()
        self._verified_tasks = {}

    def prompt(self, task):
        extracted = super().prompt(task)
        if not extracted['requirements']:
            return extracted
        key = fingerprint(extracted)
        if key not in self._verified_tasks:
            self._verified_tasks[key], _ = verify_requirements(self, extracted)
        return self._verified_tasks[key]
