"""Read an incomplete task without treating default points as requirements."""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'v22'))
from score_marked_only import V20, WEIGHTS, assess, document
from score_inputs import apply, extract_batch, read
from reader import local_server


LOCK = HERE.parent / 'v22/intake/locked-marked-only.json'
COVERAGE_COLUMN = 0
MATCHED_SENTENCES_COLUMN = 4


def without_unconfirmed_points(task):
    if (task.get('brief') or '').strip():
        return task
    return {**task, 'brief': '', 'points': [], 'requiredPoints': [], 'optionalPoints': []}


def center_task_features(row, center):
    # An empty list has coverage zero in the old feature extractor. The
    # frozen model must instead receive neutral inputs for unknown coverage.
    values = list(row['x'])
    values[COVERAGE_COLUMN] = float(center[COVERAGE_COLUMN])
    values[MATCHED_SENTENCES_COLUMN] = float(center[MATCHED_SENTENCES_COLUMN])
    return {**row, 'x': values}


def predict(records, *, backend='vulkan'):
    if not records:
        return {}
    if any((row['task'].get('brief') or '').strip() for row in records):
        raise ValueError('This scoring branch requires an absent task prompt')
    clean = [{**row, 'task': without_unconfirmed_points(row['task'])} for row in records]
    features = extract_batch(clean, {})
    model = [np.asarray(parameters) for parameters in read(LOCK)['model']]
    updated = []
    with local_server(backend, V20 / 'tools' / WEIGHTS, HERE / 'discourse.log', context_size=2048) as (session, address):
        for row in features:
            doc = document(row, {})
            review = assess(session, address, doc)
            size = len(doc['sentences'])
            valid = all(1 <= review[key] <= size for key in ('from_sentence', 'to_sentence'))
            severity = review['severity'] if valid else 0
            updated.append(center_task_features(
                {**row, 'x': [*row['x'], 1 - severity / 3, review['development'] / 3]}, model[0]))
    return {row['id']: row['prediction'] for row in apply(updated, model)}
