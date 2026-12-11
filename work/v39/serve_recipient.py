"""Trial workbench using two independent recipient answers to choose within the 7–8 band."""
from argparse import ArgumentParser
from threading import Lock
import json
import sys

from serve_v39 import HERE, MODEL, LocalReader, ReadingError, local_server, open_workbench, restrict_network
from serve_v39 import Workbench as PriorWorkbench, workbench_html as prior_html
from recipient_credit import apply, eligible, observe
from observation_impact import DISPLAY, LEGACY, normalize


class Workbench(PriorWorkbench):
    def __init__(self):
        super().__init__()
        self.credit_lock = Lock()

    def health(self):
        state = super().health()
        state['rubric'] = 'recipient-answers'
        if state['status'] != 'unavailable':
            state['message'] = 'v40 收件人信息复核试验入口'
        return state

    def review(self, task, text):
        with self.credit_lock:
            result = normalize(super().review(task,text))
            if not eligible(result):
                return result
            try:
                with local_server('cpu',MODEL,HERE/'recipient-product.log',context_size=5120) as (session,url):
                    finding = observe(LocalReader(session,url),task,text)
            except (ValueError, OSError, RuntimeError, KeyError, TypeError) as error:
                raise ReadingError('本机未能完成档内信息核对，请重新提交。') from error
            return {**apply(result,finding), 'recipient_checked':True,'initial_grade':result['prediction']}


def workbench_html(source):
    html = prior_html(source).decode('utf8')
    # Previously saved semantic results reach the renderer without re-submission to the API.
    labels=json.dumps(DISPLAY,ensure_ascii=False)
    legacy=json.dumps(LEGACY,ensure_ascii=False)
    replacements = [('1.39.0-disclosure','1.40.0-recipient'),
                    ('const classification = semanticText(item.material || item.scope);',
                     'const classification = semanticText(item.material || item.scope);\n'
                     + f'  if ({legacy}.includes(item.impact) && Object.hasOwn({labels}, item.kind)) '
                     + f'item = {{...item, impact: {labels}[item.kind]}};'),
                    ('小作文 1.39.0 本机试验版。题目要求隐去身份信息时，会核对整篇正文。',
                     '小作文 1.40.0 本机试验版。档内复核会展示收件人能从原稿获得的信息。')]
    for old,new in replacements:
        if html.count(old)!=1:
            raise ValueError('Unexpected workbench version')
        html=html.replace(old,new)
    return html.encode('utf8')


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--port',type=int,default=8222)
    args = cli.parse_args()
    sys.addaudithook(restrict_network)
    with open_workbench(args.port,'vulkan',MODEL) as server:
        server.runtime = Workbench()
        server.product = workbench_html(server.product)
        print(f'研写工作台研究入口 http://127.0.0.1:{server.server_port}/',flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
