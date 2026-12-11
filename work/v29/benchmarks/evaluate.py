"""Evaluate historical replay predictions against a fixed reference on a 0–10 scale."""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
REFERENCE = HERE / 'reference.json'
DEFAULT_PREDICTIONS = HERE.parent / 'replay-predictions.jsonl'
SEALED = HERE.parent / 'sealed-evaluation'


def read_jsonl(path, required_ids, optional_ids):
    path = path.resolve()
    if path.is_relative_to(SEALED.resolve()):
        raise ValueError('Historical replay accepts only historical prediction files')
    data = path.read_bytes()
    result = {}
    for line_number, line in enumerate(data.decode('utf-8-sig').split('\n'), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f'Invalid JSON at line {line_number}: {error.msg}') from error
        if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not item['id']:
            raise ValueError(f'Expected a nonempty string id at line {line_number}')
        key = item['id']
        if key in result:
            raise ValueError(f'Duplicate prediction id at line {line_number}: {key}')
        if key not in required_ids and key not in optional_ids:
            raise ValueError(f'Unknown historical prediction id at line {line_number}: {key}')
        mark = item.get('prediction')
        if isinstance(mark, bool) or not isinstance(mark, (int, float)) or not 0 <= mark <= 10 or not math.isfinite(mark):
            raise ValueError(f'Expected a finite number on the 0–10 scale at line {line_number}: {key}')
        result[key] = mark
    if missing := sorted(required_ids - result.keys()):
        raise ValueError(f'Missing {len(missing)} historical predictions: {", ".join(missing)}')
    return result, hashlib.sha256(data).hexdigest()


def signed_distance(prediction, bounds):
    lo, hi = bounds
    return prediction - min(max(prediction, lo), hi)


def rounded(value):
    return round(value, 6)


def describe(rows):
    errors = [row['absolute_error'] for row in rows]
    n = len(errors)
    within = sum(e <= 1 for e in errors)
    over = sum(e > 2 for e in errors)
    return {
        'n': n, 'mae': rounded(mean(errors)) if n else None,
        'within_one': within, 'within_one_rate': rounded(within / n) if n else None,
        'over_two': over, 'over_two_rate': rounded(over / n) if n else None,
        'max_error': rounded(max(errors)) if n else None,
        'signed_bias': rounded(mean(row['signed_error'] for row in rows)) if n else None,
        'all_within_one': within == n if n else None,
    }


def group_metrics(rows, field):
    groups = defaultdict(list)
    for row in rows:
        key = row[field]
        groups[str(key) if key is not None else '未核实'].append(row)
    return {key: describe(group) for key, group in sorted(groups.items())}


def score_records(reference, predictions):
    rows = []
    for r in reference:
        lo, hi = r['reference']
        prediction = predictions[r['id']]
        error = signed_distance(prediction, r['reference'])
        source_type = r['source_type']
        if source_type == '出版分档教学例':
            evidence_group = '出版教学例'
        elif lo != hi:
            evidence_group = '区间评定'
        elif source_type == '辅导班教师批改与分项分':
            evidence_group = '原批含总分和分项'
        else:
            evidence_group = '其他来源精确分'
        rows.append({
            **{k: r[k] for k in ('id', 'reference', 'source_type', 'source_url', 'source_page',
                                 'source_family', 'year', 'group', 'task_key', 'task_title')},
            'reference_form': 'exact' if lo == hi else 'interval',
            'evidence_group': evidence_group,
            'band': 'low' if hi <= 3 else 'high' if lo >= 9 else 'middle',
            'prediction': prediction, 'signed_error': error, 'absolute_error': abs(error),
        })
    return rows


def describe_pairs(pairs):
    n = len(pairs)
    correct = sum(row['order'] == 'correct' for row in pairs)
    tied = sum(row['order'] == 'tie' for row in pairs)
    return {
        'n': n, 'correct_order': correct, 'incorrect_order_including_ties': n - correct,
        'ties': tied, 'reversed': n - correct - tied,
        'correct_order_rate': rounded(correct / n) if n else None,
        'gap_mae': rounded(mean(row['gap_absolute_error'] for row in pairs)) if n else None,
        'gap_signed_bias': rounded(mean(row['gap_signed_error'] for row in pairs)) if n else None,
        'gap_max_error': rounded(max(row['gap_absolute_error'] for row in pairs)) if n else None,
    }


def score_pairs(rows):
    tasks = defaultdict(list)
    for row in rows:
        if row['task_key'] is not None:
            tasks[row['task_key']].append(row)
    pairs = []
    for task, scripts in sorted(tasks.items()):
        for left, right in combinations(sorted(scripts, key=lambda x: x['id']), 2):
            lower, upper = sorted((left, right), key=lambda item: item['reference'])
            min_gap = upper['reference'][0] - lower['reference'][1]
            if min_gap < 2:
                continue
            max_gap = upper['reference'][1] - lower['reference'][0]
            pred_gap = upper['prediction'] - lower['prediction']
            error = signed_distance(pred_gap, (min_gap, max_gap))
            pairs.append({
                'task_key': task, 'lower_id': lower['id'], 'upper_id': upper['id'],
                'lower_reference': lower['reference'], 'upper_reference': upper['reference'],
                'lower_prediction': lower['prediction'], 'upper_prediction': upper['prediction'],
                'reference_gap': [min_gap, max_gap], 'predicted_gap': pred_gap,
                'order': 'correct' if pred_gap > 0 else 'tie' if pred_gap == 0 else 'reversed',
                'gap_absolute_error': abs(error), 'gap_signed_error': error,
                'same_source_page': lower['source_page'] == upper['source_page'],
                'same_source_family': lower['source_family'] == upper['source_family'],
            })
    return {
        'overall': describe_pairs(pairs),
        'same_source_page': describe_pairs([p for p in pairs if p['same_source_page']]),
        'same_source_family': describe_pairs([p for p in pairs if p['same_source_family']]),
        'pairs': pairs,
    }


def report_set(rows):
    return {
        'overall': describe(rows),
        'by_reference_form': {name: describe([row for row in rows if row['reference_form'] == name])
                              for name in ('exact', 'interval')},
        'by_source_type': group_metrics(rows, 'source_type'),
        'by_evidence_group': group_metrics(rows, 'evidence_group'),
        'by_band': {band: describe([row for row in rows if row['band'] == band]) for band in ('low', 'middle', 'high')},
        'by_year': group_metrics(rows, 'year'),
        'by_source_family': group_metrics(rows, 'source_family'),
        'by_source_page': group_metrics(rows, 'source_page'),
        'same_task_pairs': score_pairs(rows),
        'records': rows,
    }


def check_supplements(supplements, predictions):
    dual = supplements['same_manuscript_4_6']
    dual_prediction = predictions.get(dual['key'])
    dual_results = []
    for ref in dual['references']:
        gap = abs(dual_prediction - ref['score']) if dual_prediction is not None else None
        dual_results.append({**ref, 'absolute_error': gap, 'within_one': gap <= 1 if gap is not None else None})
    arithmetic = supplements['published_7_components_7_5']
    prediction = predictions[arithmetic['existing_id']]
    return {
        'same_manuscript_4_6': {
            'id': dual['key'], 'outside_fixed_92_and_7': True, 'manuscript_count': 1,
            'status': 'scored' if dual_prediction is not None else 'missing_prediction',
            'prediction': dual_prediction, 'source_scores': dual_results, 'only_joint_passing_score': 5,
            'both_within_one': all(r['within_one'] for r in dual_results) if dual_prediction is not None else None,
        },
        'published_7_components_7_5': {
            'id': arithmetic['existing_id'], 'prediction': prediction,
            'published_total_used_in_fixed_92': arithmetic['published_total'],
            'components': arithmetic['subscores'], 'component_sum': arithmetic['subscore_sum'],
            'absolute_error_vs_published_total': abs(prediction - arithmetic['published_total']),
            'absolute_error_vs_component_sum': abs(prediction - arithmetic['subscore_sum']),
            'published_total_source': arithmetic['reprint'], 'historical_source': arithmetic['original_catalogue'],
        },
    }


def score(ref, predictions):
    rows = score_records(ref['fixed_92'], predictions)
    result = {
        'fixed_92': report_set(rows),
        'fixed_7': report_set([row for row in rows if row['id'] in ref['fixed_7_ids']]),
        'supplements': check_supplements(ref['supplements'], predictions),
    }
    if result['fixed_92']['same_task_pairs']['overall']['n'] != ref['audit']['eligible_fixed_92_pairs']:
        raise ValueError('Fixed same-task pair census differs from the reference')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--predictions', type=Path, help='JSONL with id and numeric prediction (default: %(default)s)',
                      default=DEFAULT_PREDICTIONS)
    mode.add_argument('--baseline-only', action='store_true', help='reproduce historical baseline with no candidate')
    parser.add_argument('--with-expanded-refit', action='store_true', help='include the pre-existing v24 alternative')
    parser.add_argument('--output', type=Path, help='write JSON under the benchmark folder')
    args = parser.parse_args()
    try:
        if args.output and (not args.output.resolve().is_relative_to(HERE) or args.output.resolve() == REFERENCE):
            raise ValueError('Use a separate output path inside work/v29/benchmarks')
        data = REFERENCE.read_bytes()
        ref = json.loads(data)
        keys = {r['id'] for r in ref['fixed_92']}
        dual = ref['supplements']['same_manuscript_4_6']
        baseline = {r['id']: r['baseline_prediction'] for r in ref['fixed_92']}
        baseline[dual['key']] = dual['historical_prediction']
        results = {'original_baseline': score(ref, baseline)}
        original = results['original_baseline']
        overall = original['fixed_92']['overall']
        control = original['fixed_7']['overall']
        if (len(keys), overall['n'], overall['within_one'], round(overall['mae'], 3), overall['max_error'],
                control['n'], control['within_one']) != (92, 92, 62, 1.196, 4, 7, 4):
            raise ValueError('Historical baseline or its fixed comparison fails reproduction')
        if args.with_expanded_refit:
            results['historical_expanded_refit'] = score(ref, {r['id']: r['expanded_refit_prediction'] for r in ref['fixed_92']})
        results['fixed_seven'] = score(ref, {**dict.fromkeys(keys, 7), dual['key']: 7})
        candidate_sha256 = None
        if not args.baseline_only:
            predictions, candidate_sha256 = read_jsonl(args.predictions, keys, {dual['key']})
            if args.output and args.output.resolve() == args.predictions.resolve():
                raise ValueError('Use a separate report and prediction file')
            results['candidate'] = score(ref, predictions)
        report = {
            'schema_version': 1,
            'scope': ref['scope'],
            'reference_sha256': hashlib.sha256(data).hexdigest(),
            'candidate_prediction_file': None if args.baseline_only else str(args.predictions.resolve()),
            'candidate_prediction_sha256': candidate_sha256,
            'candidate_training_membership_verified': None,
            'audit': ref['audit'],
            'results': results,
        }
        text = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
        if args.output:
            args.output.write_text(text, encoding='utf-8')
            for name, result in results.items():
                print(name, json.dumps({k: result[k]['overall'] for k in ('fixed_92', 'fixed_7')}, ensure_ascii=False))
            print(args.output.resolve())
        else:
            print(text, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'error: {error}\n')


if __name__ == '__main__':
    main()
