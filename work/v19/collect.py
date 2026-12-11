"""Extract grammar evidence locally. The grammar engines only receive essay text."""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
from time import monotonic, sleep

import requests

from corpus import HERE, baseline_features, load_corpus


def body(text):
    text = re.sub(r"^\s*dear\b[^,:：，\n]{1,80}[,:：，\n]\s*", "", text, flags=re.I)
    return re.sub(r"\s*\n\s*(?:yours?(?:\s+\w+)?|sincerely|best regards|faithfully)\s*[,\.，]?\s*\n?\s*(?:li ming|zhang wei|eric)?\s*$", "", text, flags=re.I).strip()


def harper_check(records):
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        path = Path(temp) / "text.json"
        path.write_text(json.dumps(records), encoding="utf8")
        result = subprocess.run(["node", str(HERE / "harper.mjs"), str(path)], encoding="utf8", capture_output=True, check=True)
    return {record["key"]: record["issues"] for record in map(json.loads, result.stdout.splitlines())}


def languagetool_check(records, *, include_replacements=False):
    java = next((HERE / "tools").glob("*/bin/java.exe"))
    tool = next((HERE / "tools").glob("LanguageTool-*/languagetool-server.jar"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    address = f"http://127.0.0.1:{port}/v2"
    process = subprocess.Popen(
        [str(java), "-Xmx1300m", "-cp", str(tool), "org.languagetool.server.HTTPServer", "--port", str(port)],
        cwd=tool.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    session = requests.Session()
    session.trust_env = False
    try:
        deadline = monotonic() + 25
        while True:
            try:
                session.get(f"{address}/languages", timeout=1).raise_for_status()
                break
            except requests.RequestException as exc:
                if process.poll() is not None or monotonic() >= deadline:
                    raise RuntimeError("LanguageTool did not start on loopback.") from exc
                sleep(0.25)
        result = {}
        for row in records:
            r = session.post(f"{address}/check", data={"language": "en-US", "text": row["text"]}, timeout=20)
            r.raise_for_status()
            result[row["key"]] = [
                {"rule": x["rule"]["id"], "kind": x["rule"]["category"]["id"], "type": x["rule"]["issueType"],
                 "start": x["offset"], "end": x["offset"] + x["length"], "message": x["message"],
                 **({"replacements": [v["value"] for v in x["replacements"][:2]]} if include_replacements else {})}
                for x in r.json()["matches"]
            ]
        return result
    finally:
        session.close()
        process.terminate()
        process.wait(timeout=10)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--engine", required=True, choices=["harper", "languagetool", "baseline"])
    engine = args.parse_args().engine
    corpus = load_corpus()
    plain = [{"key": record["key"], "text": body(record["text"])} for record in corpus]
    if engine == "baseline":
        reports = {r["key"]: f for r, f in zip(corpus, baseline_features(corpus), strict=True)}
    else:
        check = harper_check if engine == "harper" else languagetool_check
        reports = check(plain)
    (HERE / f"{engine}-features.json").write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf8")
    print(engine, len(reports))
