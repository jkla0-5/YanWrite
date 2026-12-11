"""Serve the existing YanWrite workbench and its local short-writing reader."""
from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

import requests
from communicative import LocalReader, ReadingError, MODEL, HERE, local_server, signature
from grade import grade_submission

HTML = HERE / "product/研写工作台.html"
PRODUCT_RUBRIC = "direction"

class Runtime:
    def __init__(self, stack, backend, weights):
        self.stack = stack
        self.backend = backend
        self.weights = weights
        self.reader = None
        self.lock = Lock()

    def health(self):
        return {
            "mode": "semantic",
            "rubric": PRODUCT_RUBRIC,
            "status": "ready" if self.reader else "idle" if self.weights.is_file() else "unavailable",
            "version": signature(),
            "message": "本地模型已就绪" if self.reader else
                       "首次批改时加载本地模型" if self.weights.is_file() else "找不到本地模型文件",
        }

    def review(self, task, text):
        with self.lock:
            if not self.reader:
                if not self.weights.is_file():
                    raise ReadingError("找不到本地模型文件。请检查启动参数 --weights")
                session, address = self.stack.enter_context(local_server(self.backend, self.weights,
                                                                         HERE/"runtime-product.log", context_size=5120))
                self.reader = LocalReader(session,address)
            try:
                return grade_submission(self.reader.examine(task,text),text,PRODUCT_RUBRIC)
            except requests.ConnectionError as e:
                self.reader = None
                self.stack.close()
                raise ReadingError("本地模型连接已中断。重新评分时会再次加载模型") from e
            except (requests.Timeout, requests.HTTPError, ValueError, KeyError) as e:
                raise ReadingError("本地模型未完成本次批改。可重试，或检查主机运行日志") from e

class WorkbenchHandler(BaseHTTPRequestHandler):
    def allowed_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}",f"localhost:{port}")

    def respond(self,status,body,media="application/json; charset=utf-8"):
        if isinstance(body,dict):
            body=json.dumps(body,ensure_ascii=False).encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type",media)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):
            pass

    def do_GET(self):
        if not self.allowed_host():
            return self.respond(403,{"error":"请通过本机地址访问工作台"})
        path=urlsplit(self.path).path
        if path=="/health":
            return self.respond(200,self.server.runtime.health())
        if path=="/favicon.ico":
            return self.respond(204,b"")
        if path in ("/","/index.html"):
            return self.respond(200,self.server.product,"text/html; charset=utf-8")
        return self.respond(404,{"error":"没有此页面"})

    def do_POST(self):
        if not self.allowed_host() or (self.headers.get("Origin") and
            self.headers["Origin"]!=f"http://{self.headers['Host']}"):
            return self.respond(403,{"error":"评分接口仅接受本机工作台发来的请求"})
        if self.path!="/api/score-short":
            return self.respond(404,{"error":"没有此评分入口"})
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not (0<size<=1_000_000) or self.headers.get_content_type()!="application/json":
                raise ValueError
            raw=json.loads(self.rfile.read(size))
            task,text=raw["task"],raw["text"]
            if not isinstance(task,dict) or not isinstance(text,str) or len(text)>8000:
                raise ValueError
            brief=task.get("brief","")
            if not isinstance(brief,str) or len(brief)>3200:
                raise ValueError
        except (TypeError,ValueError,KeyError):
            return self.respond(400,{"error":"需要题目对象和英文正文；题面或正文可能过长"})
        try:
            return self.respond(200,self.server.runtime.review(task,text))
        except ReadingError as e:
            return self.respond(503,{"error":str(e)})
        except (RuntimeError,OSError) as e:
            print("Local reader startup failed:",type(e).__name__,flush=True)
            return self.respond(503,{"error":"本地模型启动失败。请检查启动终端和 runtime-product.log"})

@contextmanager
def open_workbench(port, backend, weights):
    with ExitStack() as resources, ThreadingHTTPServer(("127.0.0.1",port),WorkbenchHandler) as server:
        server.product=HTML.read_bytes()
        server.runtime=Runtime(resources,backend,weights.resolve())
        yield server

def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8213)
    parser.add_argument("--backend",choices=("cpu","vulkan"),default="vulkan")
    parser.add_argument("--weights",type=Path,default=MODEL)
    args=parser.parse_args()
    if not HTML.is_file():
        parser.error("先通过 product/build.py 生成工作台页面")
    with open_workbench(args.port,args.backend,args.weights) as server:
        print(f"研写工作台 http://127.0.0.1:{server.server_port}/",flush=True)
        print("此入口在本机运行，退出请按 Ctrl+C。",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
if __name__=="__main__":
    main()
