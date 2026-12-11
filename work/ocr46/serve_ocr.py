"""Run the photo workbench on loopback, preserving the signed v42.1 scoring runtime."""
from argparse import ArgumentParser
from contextlib import contextmanager
import errno
from pathlib import Path
import sys
from urllib.request import ProxyHandler, build_opener
import webbrowser
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'v43'))
import study43
from serve_signed import signed_server, restrict_network
from handwritten_evidence import EvidenceReader
from region_review import install, RegionHandler

@contextmanager
def workbench(port):
    from ui.photo_ui46 import workbench_html
    with signed_server(port) as app:
        app.pages=EvidenceReader()
        app.product=install(workbench_html(app.product))
        app.RequestHandlerClass=RegionHandler
        yield app

def open_in_browser(url):
    try:
        if webbrowser.open(url, new=2):
            return
    except (OSError, webbrowser.Error):
        pass
    print(f'无法自动打开浏览器。请手动打开 {url}', flush=True)


def existing_workbench(url):
    client = build_opener(ProxyHandler({}))
    try:
        with client.open(url, timeout=1) as response:
            product = response.read()
    except (OSError, ValueError):
        return False
    return b'yanwrite-ocr46-local' in product and b'ywOcrExportBackup' in product


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('--port',type=int,default=8238)
    cli.add_argument('--open-browser', action='store_true')
    cli.add_argument('--reuse-existing', action='store_true')
    args=cli.parse_args()
    sys.addaudithook(restrict_network)
    url = f'http://127.0.0.1:{args.port}/'
    if args.reuse_existing and args.port and existing_workbench(url):
        print(f'YanWrite 已在运行 {url}', flush=True)
        open_in_browser(url)
        return
    try:
        with workbench(args.port) as app:
            url = f'http://127.0.0.1:{app.server_port}/'
            print(f'YanWrite 手写原稿复核 {url}', flush=True)
            if args.open_browser:
                open_in_browser(url)
            app.serve_forever()
    except OSError as error:
        if error.errno not in (errno.EADDRINUSE, 10048) and getattr(error, 'winerror', None) != 10048:
            raise
        if args.reuse_existing and existing_workbench(url):
            open_in_browser(url)
            return
        raise SystemExit(f'端口 {args.port} 已被占用。请关闭占用该端口的窗口后重试。') from None


if __name__=='__main__':
    main()
