"""Replay verified inputs or score a JSON object/array of unlabeled manuscripts offline."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
V20 = WORK / 'v20'
sys.path.insert(0, str(V20))
from ordinal import corpus_with_signals, enrich
from acceptability import EXTRACTOR_VERSION, assess_sentences, cached_sentences, summary_features
from calibration import grammar_features
from collect import body, harper_check, languagetool_check
from corpus import read
from expanded import split
from reader import CHOICES, compare, local_server, prompt
from recipient import apply_recipient_evidence
from transition import apply, fit_transitions, run
from format_features import with_context


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf8')).hexdigest()


def write(path, value):
    tmp = tempfile.NamedTemporaryFile(mode='w', encoding='utf8', dir=path.parent, delete=False)
    tmp_path = Path(tmp.name)
    try:
        with tmp:
            json.dump(value, tmp, indent=2, ensure_ascii=False, allow_nan=False)
            tmp.write('\n')
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)


def manuscript(record, bank):
    text = record.get('text')
    if not isinstance(text, str):
        raise ValueError('Each manuscript needs a text string.')
    task = record.get('task') or bank.get(record.get('id'))
    if not isinstance(task, dict) or not isinstance(task.get('points'), list):
        raise ValueError('Supply a built-in task id or a workbench task object with a points array.')
    if task.get('type') != 'small':
        raise ValueError('This ten-point model accepts practical writing tasks (type=small).')
    for point in task['points']:
        if not isinstance(point, dict) or not isinstance(point.get('label'), str):
            raise ValueError('Each task point must have a label.')
    key = record.get('key') or digest([task, text])[:16]
    return {'key': key, 'id': task.get('id', 'custom-small'), 'task': task,
            'text': text, 'group': record.get('group', ''), 'label': None}


def extract_batch(records, bank, *, backend="cpu"):
    records = [manuscript(r, bank) for r in records]
    if not records or len({r['key'] for r in records}) != len(records):
        raise ValueError('The input list must be nonempty and each manuscript key must be unique.')
    texts = [{'key': r['key'], 'text': body(r['text'])} for r in records]
    baseline = with_context(records)
    harper, grammar = harper_check(texts), languagetool_check(texts)
    sentences = assess_sentences(records)
    result = []
    with tempfile.TemporaryDirectory(dir=HERE) as log_dir:
        log_path = str(Path(log_dir) / 'reader.log')
        with local_server(backend=backend, log_name=log_path) as (session, address):
            for r, base in zip(records, baseline, strict=True):
                key, task = r['key'], r['task']
                base = {**r, **base}
                base['x'] += grammar_features(r['text'], harper[key], grammar[key])
                base['recipient_evidence'] = apply_recipient_evidence(base, task)
                source = prompt(r, bank)
                reading = {}
                for name, (low, high) in CHOICES.items():
                    forward = compare(session, address, source, (low, high))
                    backward = compare(session, address, source, (high, low))
                    reading[name] = round((forward + 1 - backward) / 2, 6)
                base['reader_traits'] = reading
                base['grammar_extractor_version'] = EXTRACTOR_VERSION
                result.append(enrich(base, sentences[key], task, reading))
                print('Scored features for', key, flush=True)
    return result


def refresh_grammar_features(records, cache_path=None):
    probabilities = cached_sentences(records, cache_path) if cache_path is not None else assess_sentences(records)
    updated = []
    for record in records:
        if len(record["x"]) < 21:
            raise ValueError("The archived 3-column grammar feature block is missing.")
        x = list(record["x"])
        x[18:21] = summary_features(probabilities[record["key"]])
        updated.append({**record, "x": x, "grammar_extractor_version": EXTRACTOR_VERSION})
    return updated


def cached_feature_rows(path, signature_field, signature, inputs, bank, *, row_field="records"):
    """Migrate only the three affected columns when an archived input hash matches."""
    current = path.with_name(f"{path.stem}-{EXTRACTOR_VERSION}{path.suffix}")
    if current.exists():
        stored = read(current)
        if stored.get(signature_field) == signature and stored.get('grammar_extractor_version') == EXTRACTOR_VERSION:
            return stored[row_field]
    original = read(path) if path.exists() else {}
    if original.get(signature_field) == signature:
        result = refresh_grammar_features(original[row_field])
    else:
        result = extract_batch(inputs, bank)
    write(current, {signature_field: signature, 'grammar_extractor_version': EXTRACTOR_VERSION, row_field: result})
    return result


def replay(bank):
    corpus = corpus_with_signals(V20 / 'traits.ndjson')
    patches = read(HERE / 'overrides.json')
    changed = [{**r, **patches[r['key']]} for r in corpus if r['key'] in patches]
    if len(changed) != len(patches):
        raise ValueError('Some input overrides do not match the archive.')
    # Only features go to the reader. Labels and original evaluation roles stay in the archive.
    recomputed = extract_batch(changed, bank)
    cols = ('x', 'flag', 'reader_traits', 'recipient_evidence', 'recipient_detail_evidence', 'grammar_extractor_version')
    features_for_key = {r['key']: {col: r[col] for col in cols} for r in recomputed}
    write(HERE / 'corrected-features.json', features_for_key)
    for r in corpus:
        if r['key'] in patches:
            r.update(**patches[r['key']], **features_for_key[r['key']])
    corpus = refresh_grammar_features(corpus)
    result = run(corpus, (20.,))[20.]
    write(HERE / 'reevaluation.json', result)
    development, _ = split(corpus)
    model = fit_transitions(development, 20., 0.8)
    manifest = {'transition_strength': 20., 'shared_regularization': 0.8, 'grammar_extractor_version': EXTRACTOR_VERSION,
                'upper_band_weight': 1., 'reader': 'Qwen3-4B-Instruct-2507-Q4_K_M.gguf / CPU',
                'overrides_sha256': digest(patches), 'training_keys': [r['key'] for r in development],
                'training_groups': sorted({r['group'] for r in development}),
                'parameters': [v.tolist() for v in model]}
    write(HERE / 'model.json', manifest)
    print('Reevaluation', result['summary'], flush=True)


def score_file(path, output, bank):
    if path.resolve() == output.resolve():
        raise ValueError('Use a separate file for predictions.')
    raw = read(path)
    rows = [raw] if isinstance(raw, dict) else raw
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError('Input must be a JSON object or an array of manuscript objects.')
    if any(set(r) & {'label', 'target', 'teacher_score', 'published_band', 'score'} for r in rows):
        raise ValueError('Remove reference marks before scoring.')
    fit = read(HERE / 'model.json')
    scored = extract_batch(rows, bank)
    predictions = apply(scored, [np.asarray(v) for v in fit['parameters']])
    outputs = []
    for record, pred in zip(scored, predictions, strict=True):
        task_format = record['task'].get('format')
        outputs.append({'key': record['key'], 'input_sha256': digest([record['task'], record['text']]),
                        'prediction': pred['prediction'], 'reader_traits': record['reader_traits'],
                        'flags': record['flag'], 'task_format': task_format,
                        'outside_letter_format': task_format not in ('letter', 'email') if task_format else None,
                        'group_in_training': record['group'] in fit['training_groups'] if record['group'] else None})
    write(output, {'model_sha256': digest(fit), 'grammar_extractor_version': EXTRACTOR_VERSION, 'predictions': outputs})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('replay', help='Re-extract the changed inputs, replay all earlier splits and export the fitted scorer.')
    score = sub.add_parser('score', help='Score input JSON using the archived model without fitting.')
    score.add_argument('input', type=Path)
    score.add_argument('output', type=Path)
    args = parser.parse_args()
    bank = {task['id']: task for task in read(WORK / 'v16/builtin-tasks.json')}
    bank.update(read(HERE / 'external-tasks.json'))
    if args.mode == 'replay':
        replay(bank)
    else:
        score_file(args.input, args.output, bank)
