"""Serve the YanWrite scoring workbench and offline photo transcription."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
import json
import sys
from threading import Lock

from ocr_service import MAX_BYTES, InvalidPage, PageReader, ReaderUnavailable, open_page

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v39"))
from serve_checked_basis import MODEL, Workbench as ScoringWorkbench, open_workbench, restrict_network, workbench_html
from serve import WorkbenchHandler
from occasion_review.occasion_fallback import review_missed_occasion


class Workbench(ScoringWorkbench):
    def __init__(self, device):
        super().__init__()
        self.device = device

    def review(self, task, text):
        with self.device:
            result = super().review(task, text)
            return review_missed_occasion(result, task, text, log_dir=HERE / "occasion_review")

    def health(self):
        state = super().health()
        state["rubric"] = "source-event-and-photos"
        if state["status"] != "unavailable":
            state["message"] = "本机小作文评分与图片识别研究版"
        return state


class PhotoHandler(WorkbenchHandler):
    def stream_ocr(self, image, mode):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.close_connection = True

        def send(event, **data):
            self.wfile.write(json.dumps({"event": event, **data}, ensure_ascii=False).encode("utf8") + b"\n")
            self.wfile.flush()

        try:
            send("waiting")
            with self.server.device:
                output = self.server.pages.recognize_progress(
                    image, mode, lambda event, result: send(event, result=result))
            send("complete", result=output)
        except (InvalidPage, ReaderUnavailable) as error:
            send("error", error=str(error))
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        if self.path != "/api/ocr":
            return super().do_POST()
        if not self.allowed_host() or self.headers.get("Origin", f"http://{self.headers['Host']}") != f"http://{self.headers['Host']}":
            return self.respond(403, {"error": "请从本机工作台导入图片。"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 0 < size <= MAX_BYTES:
            return self.respond(413, {"error": "请选择小于或等于 16 MiB 的单张图片。"})
        if self.headers.get_content_type() not in {"image/jpeg", "image/png", "image/webp"}:
            return self.respond(415, {"error": "请选择 JPEG、PNG 或 WebP 图片。"})
        try:
            mode = self.headers.get("X-OCR-Mode", "handwriting")
            image = open_page(self.rfile.read(size))
            if (mode == "handwriting" and self.headers.get("Accept") == "application/x-ndjson"
                    and hasattr(self.server.pages, "recognize_progress")):
                return self.stream_ocr(image, mode)
            if mode == "handwriting":
                with self.server.device:
                    output = self.server.pages.recognize(image, mode)
            else:
                output = self.server.pages.recognize(image, mode)
            return self.respond(200, output)
        except InvalidPage as error:
            return self.respond(422, {"error": str(error)})
        except ReaderUnavailable as error:
            return self.respond(503, {"error": str(error)})


@contextmanager
def image_workbench(port, *, pages=None):
    from photo_ui import workbench_html as photo_html

    with open_workbench(port, "vulkan", MODEL) as server:
        server.RequestHandlerClass = PhotoHandler
        server.device = Lock()
        server.runtime = Workbench(server.device)
        server.product = photo_html(workbench_html(server.product)).replace(
            b"1.40.1-source", b"1.41.0-photo").replace("1.40.1 本机".encode(), "1.41.0 本机".encode())
        server.pages = pages or PageReader()
        yield server


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8223)
    args = cli.parse_args()
    sys.addaudithook(restrict_network)
    with image_workbench(args.port) as server:
        print(f"研写工作台（本机评分与图片识别） http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
