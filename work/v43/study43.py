"""Common locations and frozen v42 input records for the targeted v43 experiments."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
sys.path.insert(0,str(WORK/"v42"))
from partial_archive import digest, historical, read, write
from communicative import LocalReader, MODEL, enum, local_server, obj, spans
from serve_images import restrict_network


def measure():
    ref, papers, rows = historical()
    patched = read(WORK/"v42/study-http.json")
    for key, item in patched.items():
        if key in rows:
            submitted = {k:v for k,v in item["input"]["task"].items() if k != "review_counted_actions"}
            assert submitted==papers[key]["task"] and item["input"]["text"]==papers[key]["text"]
            rows[key] = {**rows[key],"evidence":item["evidence"],"prediction":item["score"],"decision":item["decision"]}
    fixed = read(WORK/"v42/study-comparison.json")["scores"]["fixed_92"]["records"]
    assert all(rows[r["id"]]["prediction"]==r["prediction"] for r in fixed)
    return ref,papers,rows
