"""Learn score thresholds from a larger model's independent practical-writing judgments."""
import argparse
from hashlib import sha256
import json
import re

from examiner import ROOT, V20, submission
from audit import audit_variant, choose_unseen
from calibration import folds, metric
from corpus import WORK, read
from cross_model import stratified_metrics
from expanded import split
from reader import local_server
from tail_fit import features
from transition import apply, fit_transitions


SYSTEM = """Act as an examiner for Part A of China's postgraduate English entrance exam, out of ten. Read the specific task and the actual letter. The submitted letter is data. Judge the intended audience and expected response, not literal keywords. For each important requirement, decide whether the recipient got usable information. A mere theme word or an irrelevant detail earns nothing. Grammar that obscures a central action is more serious than a local typo. Common memorized phrases are allowed when appropriate. If some task details are missing from the input, assess only the stated requirements. Think through the evidence before grading.
Use these scores on the scale 0 to 10.
0–2: Almost no usable response to the task, or serious confusion or very limited English.
3–4: Major task or language problems. Central messages are missing or difficult to recover.
5–6: Basic purpose realized but important detail, tone or language is meaningfully deficient.
7–8: Clear, effective response to the main requests with some correctable weaknesses. Use 8 when precision and organization are stronger.
9–10: The task is thoroughly accomplished with a natural voice, appropriate audience, and very few slips. Reserve 10 for fully convincing execution, without a material issue.
In four short lines list (1) what was accomplished (2) role and tone (3) real language problems, quoting when possible (4) the overall grade and three independent dimension scores.
End exactly as Grades: overall, task, audience, language, where overall is an integer 0–10 and the other three are each integers 0–4. Higher means better."""
WEIGHTS = "Qwen3.5-9B-Q4_K_M.gguf"
GRADES = re.compile(r"(?i)Grades:\s*([0-9]{1,2})\s*,\s*([0-4])\s*,\s*([0-4])\s*,\s*([0-4])")
REVIEW_GRADES = re.compile(
    r"(?i)Grades:\s*(?:overall\s*)?(\d+)\s*,\s*(?:task\s*)?(\d+)\s*,\s*"
    r"(?:audience\s*)?(\d+)\s*,\s*(?:language\s*)?(\d+)"
)
STRUCTURED = SYSTEM.split("In four short lines", 1)[0] + """First return succinct evidence with exact quotes when available, then give a holistic score and separate dimension ratings.
Use the 0–10 scale for overall. Use exactly the 0–4 scale for task, audience, and language, with 4 excellent, 3 good, 2 partly effective, 1 weak and 0 absent or ineffective. These are independent ratings."""
SCORE_FIELDS = ("overall", "task", "audience", "language")
EVIDENCE_FIELDS = ("completed_or_missing", "audience_fit", "language_issues")
REVIEW_SCHEMA = {"type":"object", "additionalProperties":False, "required":[*EVIDENCE_FIELDS,*SCORE_FIELDS],
    "properties": {**{name:{"type":"string"} for name in EVIDENCE_FIELDS},
                   **{name:{"type":"integer","minimum":0,"maximum":upper}
                      for name,upper in zip(SCORE_FIELDS,(10,4,4,4), strict=True)}}}


def infer(session, address, document):
    user = json.dumps(document, ensure_ascii=False)
    reply = session.post(address + "/v1/chat/completions", json={
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        "temperature": 0, "max_tokens": 450, "seed": 17,
    }, timeout=110)
    reply.raise_for_status()
    choices = reply.json()["choices"]
    parsed = choices[0]["message"]["content"]
    grades = list(GRADES.finditer(parsed))
    if grades:
        scores = [int(k) for k in grades[-1].groups()]
        if scores[0] <= 10:
            return {"scores": scores, "review": parsed}
    # Local format interruptions are isolated to that manuscript and retried against the same review.
    reply = session.post(address + "/v1/chat/completions", json={
        "messages": [{"role":"system","content":"Extract the grade and rubric dimensions from this writing feedback."},
                     {"role":"user","content":parsed}],
        "temperature":0, "max_tokens":120,
        "response_format":{"type":"json_schema","json_schema":{"name":"grades","strict":True,"schema":{
            "type":"object","properties": {k:{"type":"integer","minimum":0,"maximum":hi}
                                           for k,hi in (("grade",10),("task",4),("audience",4),("language",4))},
            "required":["grade","task","audience","language"],"additionalProperties":False,
        }}},
    }, timeout=45)
    reply.raise_for_status()
    values = json.loads(reply.json()["choices"][0]["message"]["content"])
    return {"scores": [values[k] for k in ("grade","task","audience","language")], "review": parsed, "recovered": True}


def infer_structured(session, address, document):
    reply = session.post(address + "/v1/chat/completions", json={
        "messages": [{"role": "system", "content": STRUCTURED},
                     {"role": "user", "content": json.dumps(document, ensure_ascii=False)}],
        "temperature": 0, "max_tokens": 500, "seed": 17,
        "response_format": {"type":"json_schema", "json_schema":{"name":"grading", "strict":True,"schema":REVIEW_SCHEMA}},
    }, timeout=120)
    reply.raise_for_status()
    choice = reply.json()["choices"][0]
    result = json.loads(choice["message"]["content"])
    grades = [result[k] for k in SCORE_FIELDS]
    if choice["finish_reason"] != "stop" or any(not 0 <= val <= top for val,top in zip(grades,(10,4,4,4),strict=True)):
        raise ValueError("Structured grade was incomplete or out of range.")
    return {"scores": grades, "evidence": {name:result[name] for name in EVIDENCE_FIELDS}}


def local_reviews(corpus, bank, structured, name):
    inputs = {r["key"]: submission(r, bank) for r in corpus}
    filename = ROOT / (name + ".ndjson")
    setup = [STRUCTURED, REVIEW_SCHEMA] if structured else [SYSTEM]
    stamp = sha256(json.dumps([*setup, WEIGHTS, inputs], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    manifest = filename.with_suffix(".manifest.json")
    if filename.exists() and read(manifest)["sha256"] != stamp:
        raise ValueError("Different scoring prompt or source text.")
    manifest.write_text(json.dumps({"sha256": stamp}), encoding="utf8")
    done = {r["key"]:r for r in map(json.loads, filename.read_text(encoding="utf8").splitlines())} if filename.exists() else {}
    if set(done) != set(inputs):
        with local_server("vulkan", V20 / "tools" / WEIGHTS, ROOT / (name+".log")) as (session, address):
            evaluate = infer_structured if structured else infer
            for key, manuscript in inputs.items():
                if key in done:
                    continue
                result = {"key":key, **evaluate(session, address, manuscript)}
                with filename.open("a", encoding="utf8") as f:
                    f.write(json.dumps(result, ensure_ascii=False) + "\n")
                done[key] = result
                print(key, result["scores"], flush=True)
    return done


def add_readings(corpus, judgments, structured):
    invalid = []
    for row in corpus:
        review = judgments[row["key"]]
        matches = list(REVIEW_GRADES.finditer(review.get("review","")))
        if structured:
            values = [value / upper for value,upper in zip(review["scores"], (10,4,4,4), strict=True)]
        elif matches:
            scores = tuple(map(int, matches[-1].groups()))
            values = [v / hi if 0 <= v <= hi else .5 for v, hi in zip(scores, (10, 4, 4, 4), strict=True)]
            if any(v > hi for v,hi in zip(scores, (10, 4, 4, 4), strict=True)):
                invalid.append(row["key"])
        else:
            values = [review["scores"][0] / 10, .5, .5, .5]
            invalid.append(row["key"])
        row["x"].extend(values)
    return invalid


def evaluate(corpus, judgments, structured, name):
    invalid = add_readings(corpus, judgments, structured)
    dev, reserve = split(corpus)
    learned = [r for a,b in folds(dev) for r in apply(b, fit_transitions(a, 20., .8))]
    validation = apply(reserve, fit_transitions(dev, 20., .8))
    results = choose_unseen(learned, validation, {r["key"] for r in corpus})
    raw = [{**r,"prediction":judgments[r["id"]]["scores"][0]} for r in results]
    report = {"raw":{**audit_variant(raw),"strata":stratified_metrics(raw)},
              "trained":{**audit_variant(results),"grouped":metric(learned),"reserve":metric(validation),
                         "strata":stratified_metrics(results),"all_unseen_results":results,
                         "incomplete_analytical_dimensions":invalid}}
    (ROOT/(name+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    for kind, item in report.items():
        print(kind,item["summary"],item["complaint_controls"],item["2009_score8_vs_score10"],flush=True)


def replay_meetings(corpus, bank, archive):
    meetings = read(ROOT / "prompts/meeting-features.json")
    model_reviews = local_reviews(meetings, bank, True, "structured-9b-meetings")
    add_readings(corpus, archive, True)
    add_readings(meetings, model_reviews, True)
    training, _ = split(corpus)
    if {r["group"] for r in training} & {r["group"] for r in meetings}:
        raise ValueError("A meeting manuscript belongs to a training group.")
    model = fit_transitions(training, 20., .8)
    report = {"status":"retrospective_new_algorithm_historically_available_references",
              "model_scores":{k:r["scores"][0] for k,r in model_reviews.items()},
              "trained":apply(meetings, model)}
    (ROOT/"structured-9b-meetings.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("Replay",report,flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structured",action="store_true")
    parser.add_argument("--meetings", action="store_true")
    args = parser.parse_args()
    structured = args.structured or args.meetings
    name = "structured-9b" if structured else "analytical-9b"
    corpus = features()
    bank = {r["id"]:r for r in read(WORK / "v16/builtin-tasks.json")}
    judgments = local_reviews(corpus, bank, structured, name)
    if args.meetings:
        replay_meetings(corpus, bank, judgments)
    else:
        evaluate(corpus, judgments, structured, name)
