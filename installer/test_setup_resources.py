"""Exercise interrupted transfers, validation and offline launches on local HTTP."""
from contextlib import redirect_stdout
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler

from setup_resources import install_resource, prepare, resource_path

DATA = b"GGUF" + bytes(range(256)) * 128


class DownloadHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        offset = int(self.headers["Range"].split("=")[1].split("-")[0])
        mode = self.path.split("?", 1)[0]
        self.server.offsets.append((mode, offset))
        data = b"x" * len(DATA) if mode == "/corrupt" else DATA
        if mode == "/ignore":
            offset = 0
            self.send_response(200)
        else:
            self.send_response(206)
            reported = 0 if mode == "/wrong-range" else offset
            self.send_header("Content-Range", f"bytes {reported}-{len(data)-1}/{len(data)}")
        self.send_header("Content-Length", str(len(data) - offset))
        self.end_headers()
        if mode == "/cut" and offset == 0:
            self.wfile.write(data[:len(data)//2])
            self.close_connection = True
            return
        self.wfile.write(data[offset:])


class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), DownloadHandler)
        cls.server.offsets = []
        cls.worker = Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.server.offsets.clear()
        self.item = {"path": "resource.gguf", "size": len(DATA),
                     "sha256": sha256(DATA).hexdigest(), "urls": [self.origin + "/ok"]}
        opener = build_opener(ProxyHandler({}))
        self.patch_open = patch("setup_resources.urlopen", opener.open)
        self.patch_open.start()
        self.addCleanup(self.patch_open.stop)
        self.pause = patch("setup_resources.time.sleep")
        self.pause.start()
        self.addCleanup(self.pause.stop)

    def test_interrupted_transfer_resumes(self):
        self.item["urls"] = [self.origin + "/cut"]
        install_resource(self.root, self.item)
        self.assertEqual((self.root / self.item["path"]).read_bytes(), DATA)
        self.assertEqual(self.server.offsets, [("/cut", 0), ("/cut", len(DATA)//2)])

    def test_server_ignoring_range_restarts_instead_of_appending(self):
        (self.root / "resource.gguf.part").write_bytes(DATA[:100])
        self.item["urls"] = [self.origin + "/ignore"]
        install_resource(self.root, self.item)
        self.assertEqual((self.root / "resource.gguf").read_bytes(), DATA)

    def test_wrong_range_and_corruption_use_the_next_source(self):
        for mode in ("/wrong-range", "/corrupt"):
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "resource.gguf.part").write_bytes(DATA[:100])
                self.item["urls"] = [self.origin + mode, self.origin + "/ok"]
                install_resource(root, self.item)
                self.assertEqual((root / "resource.gguf").read_bytes(), DATA)

    def test_ready_installation_starts_offline(self):
        (self.root / "resources.json").write_text(json.dumps({"resources": [self.item]}), "utf8")
        with redirect_stdout(io.StringIO()):
            prepare(self.root)
        with patch("setup_resources.urlopen", side_effect=AssertionError("unexpected network")), \
                patch("setup_resources.checksum", side_effect=AssertionError("unnecessary rehash")):
            prepare(self.root)
        (self.root / "resource.gguf").write_bytes(b"bad")
        with redirect_stdout(io.StringIO()):
            prepare(self.root)
        self.assertEqual((self.root / "resource.gguf").read_bytes(), DATA)

    def test_target_stays_inside_the_installation_folder(self):
        with self.assertRaises(ValueError):
            resource_path(self.root, "../another-folder/resource.gguf")

    def test_working_mirror_resumes_before_switching(self):
        self.item["urls"] = [self.origin + "/cut", self.origin + "/ok"]
        install_resource(self.root, self.item)
        self.assertEqual((self.root / self.item["path"]).read_bytes(), DATA)
        self.assertEqual(self.server.offsets, [("/cut", 0), ("/cut", len(DATA)//2)])

    def test_low_disk_space_fails_before_download(self):
        (self.root / "resources.json").write_text(json.dumps({"resources": [self.item]}), "utf8")
        low = type("Usage", (), {"total": 1000, "used": 900, "free": 100})()
        with patch("setup_resources.shutil.disk_usage", return_value=low), \
                patch("setup_resources.urlopen", side_effect=AssertionError("unexpected network")):
            with self.assertRaisesRegex(RuntimeError, "空间不足"):
                prepare(self.root)


if __name__ == "__main__":
    unittest.main()
