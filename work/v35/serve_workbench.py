"""Serve the local grader with source-checked transfer fields in the workbench."""
from argparse import ArgumentParser
from pathlib import Path
from threading import Lock
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'v34'))
from loopback_trial import restrict_network
from serve_candidate import MODEL, Workbench as PreviousWorkbench, open_workbench
from review_recovery import review_recovered


class Workbench(PreviousWorkbench):
    def __init__(self):
        super().__init__()
        self.request_lock = Lock()

    def health(self):
        status = super().health()
        status['rubric'] = 'verified-task-recovery'
        if status['status'] != 'unavailable':
            status['message'] = 'v35 本机试验评分入口'
        return status

    def review(self, task, text):
        with self.request_lock:
            return review_recovered(self.initial_review(task, text), task, text)

    def initial_review(self, task, text):
        return super().review(task, text)


def workbench_html(source):
    replacements = (
        ('1.29.0-short', '1.35.1-recovery'),
        ('试验版 · 小作文 · 本机语义评分', '小作文 · 本机语义评分试验版'),
        ('<p>小作文 1.3 试用版。',
         '<p>小作文 1.35.1 本机试验版。历史 92 篇中有 72 篇误差在 1 分以内。'
         '新增的跨年师评盲测尚未完成，当前总分仍供练习参考。</p><p>旧版小作文 1.3 的记录。'),
        ('function shortActionFields(item) {',
         'function shortActionFields(item) {\n  if (!["return", "refund"].includes(item.action)) return [];'),
        ('...card(value), ...action(value), label:',
         '...card(value), ...action(value), directionVerified: value.verified_by === "原文语义框架", label:'),
        ('function semanticEvidenceCard(label, item, {index, status = true} = {}) {',
         'function semanticEvidenceCard(label, item, {index, status = true, transaction = false} = {}) {'),
        ('+ semanticFields(shortActionFields(item))',
         '+ semanticFields(transaction || item.directionVerified ? shortActionFields(item) : [])'),
        ('semanticEvidenceCard("可核对的退货或退款动作", item, {status: false})',
         'semanticEvidenceCard("可核对的退货或退款动作", item, {status: false, transaction: true})'),
    )
    html = source.decode('utf8')
    for original, updated in replacements:
        if html.count(original) != 1:
            raise ValueError('The frozen workbench has a different evidence markup')
        html = html.replace(original, updated, 1)
    return html.encode('utf8')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8218)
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
