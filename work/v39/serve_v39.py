"""Serve the v36 workbench with an explicit full-text anonymity review."""
from argparse import ArgumentParser
import sys

from disclosure import HERE, LocalReader, MODEL, local_server, replace_restrictions, restrictions
from disclosure_conflicts import read_disclosures
from signing_scope import apply_signed_name
from communicative import ReadingError
from candidate import finish_scores
from serve_v36 import Workbench as PreviousWorkbench, open_workbench, restrict_network
from serve_v36 import workbench_html as previous_html


def review_disclosures(initial, task, text, checks):
    if not checks or initial['evidence']['prompt']['status'] == 'unknown':
        return initial
    evidence = replace_restrictions(initial['evidence'], checks)
    # A fully reviewed absence satisfies the prohibition. It is neither a missing action
    # nor an independent positive content point that can raise a letter on its own.
    satisfied = [r for r in evidence['requirements'] if r.get('restriction') and r['status'] == 'complete']
    active = [r for r in evidence['requirements'] if r not in satisfied]
    for row in satisfied:
        if row.get('scope_kind') == 'signature':
            if not row['quotes'] or text[row['checked_scope']['start']:].rstrip()!=row['quotes'][0]['text']:
                raise ValueError('Invalid signature scope')
        elif row['checked_scope']['start'] != 0 or row['checked_scope']['end'] != len(text):
            raise ValueError('Incomplete coverage for a satisfied prohibition')
    input_evidence = {**evidence, 'requirements': active}
    key = initial['id']
    item = {'key': key, 'task': {**task, 'type': 'small', 'points': task.get('points') or []}, 'text': text}
    result, = finish_scores({key: item}, {key: input_evidence}, {key: initial['incumbent']})
    computed = result['evidence']['requirements']
    result['evidence'] = {**result['evidence'], 'requirements': [*computed, *satisfied]}
    result['disclosure_review'] = {'initial_mark': initial['prediction'],
                                   'initial_band': initial['decision']['range'], 'checks': list(checks)}
    for error in result['grammar']:
        quote = {field: error[field] for field in ('text', 'start', 'end')}
        observation = {'kind': 'local', 'scope': 'supporting', 'quotes': [quote],
                       'meaning': error['message'], 'impact': '本地语法复核提示'}
        if observation not in result['evidence']['observations']:
            result['evidence']['observations'].append(observation)
    return result


class Workbench(PreviousWorkbench):
    def health(self):
        state = super().health()
        state['rubric'] = 'checked-anonymity'
        if state['status'] != 'unavailable':
            state['message'] = 'v39 本机试验评分入口'
        return state

    def initial_review(self, task, text):
        result = super().initial_review(task, text)
        brief = task.get('brief') or ''
        if not restrictions(brief):
            return result
        try:
            with local_server('cpu', MODEL, HERE / 'workbench-disclosures.log', context_size=4096) as (session, address):
                checks = read_disclosures(LocalReader(session, address), brief, text)
            return review_disclosures(result, task, text, apply_signed_name(brief, text, checks))
        except (ValueError, OSError, RuntimeError, KeyError, TypeError) as error:
            raise ReadingError('本机未能完成题面隐名要求复核，请重新评分。') from error


def workbench_html(source):
    html = previous_html(source).decode('utf8')
    version, note = '1.36.0-occasion', '小作文 1.36.0 本机试验版。评分会核对写作事由与题面是否一致。'
    replacements = (
        (version, '1.39.0-disclosure'),
        (note, '小作文 1.39.0 本机试验版。题目要求隐去身份信息时，会核对整篇正文。'),
        ('...card(value), ...action(value), directionVerified:',
         '''...card(value), ...action(value),
      scopeNote: value.scope_kind === "signature" && Array.isArray(value.quotes)
        && value.quotes.some(q => {
          const checked = verifyQuote(q);
          return checked && q.start === value.checked_scope?.start && q.end === value.checked_scope.end
            && !text.slice(checked.end).trim();
        }) ? "文末落款" :
        value.restriction && value.checked_scope?.start === 0
        && value.checked_scope.end === Array.from(text).length
        && Number.isInteger(value.checked_scope.sentences) && value.checked_scope.sentences > 0
        ? "全文（" + value.checked_scope.sentences + " 个句段）" : "",
      directionVerified:'''),
        ('["理解", item.meaning], ["影响", item.impact]',
         '["核对范围", item.scopeNote], ["理解", item.meaning], ["影响", item.impact === item.meaning ? "" : item.impact]'),
    )
    for old, new in replacements:
        if html.count(old) != 1:
            raise ValueError('Unsupported workbench markup')
        html = html.replace(old, new, 1)
    return html.encode('utf8')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8221)
    args = parser.parse_args()
    sys.addaudithook(restrict_network)
    with open_workbench(args.port, 'vulkan', MODEL) as server:
        server.runtime = Workbench()
        server.product = workbench_html(server.product)
        print(f'研写工作台试验入口 http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
