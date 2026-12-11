"""Extract original workbench signals when its letter grade short-circuits."""
import json
from pathlib import Path
import subprocess
import tempfile

from context_check import inspect_context
from trial import features


HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]


def with_context(records):
    try:
        return features(records)
    except KeyError as exc:
        if exc.args != ('wrongPerson',):
            raise
    # The workbench skips letter calibration for notices and zero-score answers.
    # Keep the genuine format checks and run its existing context extractor explicitly.
    runner = r'''
    const records = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
    for (const r of records) {
      const result = ss(r.text, r.task, {references: []});
      if (result.features.audienceConflict === undefined) {
        const context = letterContext(r.text, r.task, result);
        Object.assign(result.features, {
          audienceConflict: context.wrongAudience, toneSignals: context.tone, missingIntent: context.absence
        });
      }
      console.log(JSON.stringify(letterFeatures(r.text, r.task, result)));
    }
    })();'''
    source = (WORK / 'v15/epub-check/EPUB/book.js').read_text(encoding='utf8').split('var y=e=>document')[0]
    chunks = [source, (WORK / 'v16/signals.js').read_text('utf8'), (WORK / 'v16/fluency.js').read_text('utf8'),
              'const frequency=' + (WORK / 'v16/lex.json').read_text('utf8') + ';',
              (WORK / 'v17/numeric.js').read_text('utf-8-sig'), runner]
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        path = Path(temp)
        (path / 'features.cjs').write_text('\n'.join(chunks), encoding='utf8')
        inputs = [{'text': r['text'], 'task': r['task']} for r in records]
        (path / 'records.json').write_text(json.dumps(inputs), encoding='utf8')
        proc = subprocess.run(['node', str(path / 'features.cjs'), str(path / 'records.json')],
                              capture_output=True, check=True, encoding='utf8')
    result = [json.loads(line) for line in proc.stdout.splitlines()]
    for record, numeric in zip(records, result, strict=True):
        context = inspect_context(record['text'], record['task'])
        flag = numeric['flag']
        flag['wrongPerson'] = bool(context['audience_conflict'] or flag['wrongPerson'])
        flag['deadline_only'] = bool(context['unmet_event_time'])
        if flag['deadline_only']:
            numeric['x'][0] = min(numeric['x'][0], 1 - 1 / max(1, flag['required']))
    return result
