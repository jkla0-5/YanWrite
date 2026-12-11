"""Check the extracted package without a browser or a connection beyond loopback."""

from argparse import ArgumentParser
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Thread
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from offline_entry import configure


def post(client, origin, route, data, mime, **headers):
    request = Request(origin + route, data=data, headers={"Content-Type": mime, **headers})
    with client.open(request, timeout=720) as response:
        assert response.status == 200
        return json.load(response)


def photograph():
    from PIL import Image, ImageDraw, ImageFont
    canvas = Image.new("RGB", (1060, 235), "white")
    drawer = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=48)
    drawer.text((45, 40), "Please bring the book on Friday.", fill="black", font=font)
    drawer.text((45, 120), "The meeting starts at four.", fill="black", font=font)
    result = io.BytesIO()
    canvas.save(result, format="PNG")
    return result.getvalue()


def verify_assets():
    from handwriting import _model_paths
    from score_inputs import digest, read
    from analytical import V20, WEIGHTS

    text_model, vision_model = _model_paths()
    local_paths = [text_model, vision_model, ROOT / "work/v19/tools/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"]
    assert text_model.resolve() == (V20 / "tools" / WEIGHTS).resolve()
    for path in local_paths:
        with path.open("rb") as model:
            assert model.read(4) == b"GGUF" and path.stat().st_size > 500_000_000
    policy = read(ROOT / "work/v22/intake/locked-marked-only.json")
    upper = read(ROOT / "work/v22/intake/locked-upper-band.json")
    assert digest(policy) == upper["base_digest"]
    assert policy["calibration_x"] and len(upper["slope"]) == 11
    node = ROOT / "runtime/node/node.exe"
    node_version = subprocess.check_output([node, "--version"], text=True, timeout=15).strip()
    assert node_version.startswith("v24.")
    cpu = ROOT / "work/v19/tools/llama/llama-server.exe"
    check = subprocess.run([cpu, "--version"], cwd=cpu.parent, capture_output=True,
                           text=True, timeout=20, check=True)
    assert "12887" in check.stdout + check.stderr
    return {"gguf_bytes": {p.name: p.stat().st_size for p in local_paths}, "node": node_version,
            "llama_cpu": (check.stdout or check.stderr).splitlines()[0]}


def verify_components():
    from acceptability import assess_sentences
    from collect import harper_check, languagetool_check
    from format_features import with_context

    text = "This is a special meeting. She have a list of topics. Please arrive at eight this evening."
    task = {"id": "portable-test", "type": "small", "title": "Test letter", "brief": "",
            "format": "letter", "genre": "书信", "points": []}
    examples = [{"key": "portable-probe", "text": text, "id": task["id"], "task": task}]
    harper = harper_check(examples)
    tool = languagetool_check(examples)
    cola = assess_sentences(examples)
    features = with_context(examples)
    assert len(cola["portable-probe"]) == 3 and len(features) == 1 and features[0]["x"]
    assert harper["portable-probe"] and tool["portable-probe"]
    return {"harper_issues": len(harper["portable-probe"]), "language_tool_issues": len(tool["portable-probe"]),
            "cola_sentences": len(cola["portable-probe"]), "numeric_features": len(features[0]["x"])}


def verify_http(short_score):
    from serve_ocr import workbench

    client = build_opener(ProxyHandler({}))
    with workbench(0) as app:
        runner = Thread(target=app.serve_forever, daemon=True)
        runner.start()
        try:
            origin = f"http://127.0.0.1:{app.server_port}"
            with client.open(origin + "/health", timeout=10) as response:
                health = json.load(response)
            assert health["mode"] == "semantic" and health["status"] != "unavailable"
            with client.open(origin + "/", timeout=10) as response:
                html = response.read()
            script, = re.findall(rb"<script>([\s\S]*?)</script>", html)
            subprocess.run([ROOT / "runtime/node/node.exe", "--check"], input=script, check=True, timeout=20)
            assert b"yanwrite-ocr46-local" in html and b"/api/ocr-region" in html
            started = perf_counter()
            printed = post(client, origin, "/api/ocr", photograph(), "image/png", **{"X-OCR-Mode": "print"})
            assert printed["mode"] == "print" and "please bring the book on friday" in printed["text"].lower()
            assert "meeting starts at four" in printed["text"].lower()
            result = {"health": health, "html_bytes": len(html), "printed_ocr": printed,
                      "printed_seconds": round(perf_counter() - started, 3),
                      "pairing_loopback": verify_pairing(client, app.server_port)}
            if short_score:
                task = {"type": "small", "genre": "邀请信", "format": "letter", "points": [],
                        "brief": "Write to your neighbor to invite them to a book club and give the date."}
                essay = ("Dear neighbor,\n\nWould you like to join our book club on Saturday at two? "
                         "We will meet in the public library to discuss a short story.\n\nBest wishes,\nLi Ming")
                raw = json.dumps({"task": task, "text": essay}).encode("utf-8")
                started = perf_counter()
                grade = post(client, origin, "/api/score-short", raw, "application/json")
                assert grade["mode"] == "semantic" and type(grade["prediction"]) is int
                result["optional_cpu_score"] = {"value": grade["prediction"],
                                                "seconds": round(perf_counter() - started, 3)}
            return result
        finally:
            app.shutdown()
            runner.join()


def verify_pairing(client, host_port):
    from phone_bridge import gateway
    with gateway("127.0.0.1", 0, host_port, test_loopback=True) as bridge:
        runner = Thread(target=bridge.serve_forever, daemon=True)
        runner.start()
        origin = f"http://127.0.0.1:{bridge.server_port}"
        try:
            try:
                client.open(origin + "/health", timeout=8)
            except HTTPError as error:
                assert error.code == 403
            else:
                raise AssertionError("The local phone test gateway accepted an unpaired client")
            with client.open(Request(origin + "/pair", data=bridge.pairing.encode("ascii")), timeout=8) as response:
                cookie = response.headers["Set-Cookie"].split(";", 1)[0]
            with client.open(Request(origin + "/health", headers={"Cookie": cookie}), timeout=8) as response:
                state = json.load(response)
            assert state["mode"] == "semantic"
            return "unpaired rejected, paired proxy returned local health"
        finally:
            bridge.shutdown()
            runner.join()


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--short-score", action="store_true", help="also run the actual CPU scoring model")
    opts = cli.parse_args()
    assert all(Path(entry).resolve().is_relative_to(ROOT) for entry in sys.path)
    dll_path = configure()
    os.environ["YANWRITE_BACKEND"] = "cpu"
    try:
        from serve_ocr import restrict_network
        sys.addaudithook(restrict_network)
        result = {"assets": verify_assets(), "components": verify_components(), "http": verify_http(opts.short_score)}
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    finally:
        dll_path.close()


if __name__ == "__main__":
    main()
