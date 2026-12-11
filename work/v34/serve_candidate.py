"""Serve the v34 practical-writing experiment on the local workbench."""
from argparse import ArgumentParser
from threading import Lock

from candidate import HERE, MODEL, score_rows
from communicative import ReadingError
from serve import open_workbench


MODEL_FILES = (MODEL, HERE.parent / 'v19/tools/Qwen3-4B-Instruct-2507-Q4_K_M.gguf')
MISSING_MESSAGE = '缺少本地评分模型。请检查工作台模型文件。'


class Workbench:
    def __init__(self):
        self.lock = Lock()
        self.scored = False

    def health(self):
        available = all(path.is_file() for path in MODEL_FILES)
        status = 'unavailable' if not available else 'ready' if self.scored else 'idle'
        return {'mode': 'semantic', 'rubric': 'verified-task', 'status': status,
                'message': 'v34 本机试验评分入口' if available else MISSING_MESSAGE}

    def review(self, task, text):
        if any(not path.is_file() for path in MODEL_FILES):
            raise ReadingError(MISSING_MESSAGE)
        if not text.strip():
            raise ReadingError('请填写作文正文后重新提交')
        task = {**task, 'type': 'small', 'points': task.get('points') or []}
        with self.lock:
            try:
                result, = score_rows([{'key': 'submission', 'task': task, 'text': text}])
            except ReadingError:
                raise
            except (ValueError, OSError, RuntimeError, KeyError, TypeError) as error:
                print('Local v34 scoring failed:', type(error).__name__, flush=True)
                raise ReadingError('本机试验评分未完成，可重试或选用规则评分') from error
        for item in result['grammar']:
            quote = {key: item[key] for key in ('text', 'start', 'end')}
            result['evidence']['observations'].append({'kind': 'local', 'scope': 'supporting', 'quotes': [quote],
                                                       'meaning': item['message'], 'impact': '本地语法复核提示'})
        self.scored = True
        return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8217)
    args = parser.parse_args()
    with open_workbench(args.port, 'vulkan', MODEL) as server:
        server.runtime = Workbench()
        html = server.product.decode('utf8')
        server.product = html.replace('1.29.0-short', '1.34.0-verified-task').replace(
            '试验版 · 小作文 · 本机语义评分', 'v34 试验版 · 小作文 · 本机语义评分').encode('utf8')
        print(f'研写工作台 v34 试验入口 http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
