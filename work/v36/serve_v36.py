"""Serve the local workbench with a source-checked occasion review."""
from argparse import ArgumentParser
from pathlib import Path
from threading import Lock
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'v35'))
from serve_workbench import MODEL, Workbench as RecoveryWorkbench, open_workbench, restrict_network
from serve_workbench import workbench_html as recovery_html
from occasion_grade import apply_occasion, read_occasions
from signature_check import review_signature


class Workbench(RecoveryWorkbench):
    def __init__(self):
        super().__init__()
        self.occasion_lock = Lock()

    def health(self):
        status = super().health()
        status['rubric'] = 'verified-task-occasion'
        if status['status'] != 'unavailable':
            status['message'] = 'v36 本机试验评分入口'
        return status

    def initial_review(self, task, text):
        return review_signature(super().initial_review(task, text), task, text)

    def review(self, task, text):
        with self.occasion_lock:
            result = super().review(task, text)
            finding = read_occasions({'submission': {'task': task, 'text': text}}).get('submission')
            revised = apply_occasion(result, finding)
            if 'occasion_review' in revised:
                revised['occasion_review'] = {**finding, 'initial_mark': result['prediction'],
                                              'initial_band': result['decision']['range']}
            return revised


def workbench_html(source):
    html = recovery_html(source).decode('utf8')
    replacements = (
        ('1.35.1-recovery', '1.36.0-occasion'),
        ('小作文 1.35.1 本机试验版。历史 92 篇中有 72 篇误差在 1 分以内。',
         '小作文 1.36.0 本机试验版。评分会核对写作事由与题面是否一致。'),
        ('if (ne(raw[key])) evidence[key] = card(raw[key]);',
         'if (ne(raw[key])) evidence[key] = {...card(raw[key]), basis: semanticText(raw[key].basis)};'),
    )
    for original, updated in replacements:
        if html.count(original) != 1:
            raise ValueError('The frozen workbench has a different evidence markup')
        html = html.replace(original, updated, 1)
    return html.encode('utf8')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8219)
    parser.add_argument('--guard-loopback', action='store_true')
    args = parser.parse_args()
    if args.guard_loopback:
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
