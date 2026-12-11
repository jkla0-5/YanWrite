"""Check whether sentence-level grammatical acceptability helps the letter grader."""
import json
from hashlib import sha256
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

import numpy as np
import onnxruntime as ort

from calibration import HERE, evidence_corpus, fit, folds, metric, score_set
from collect import body
from expanded import split

MODULES = HERE.parent / "v14/libs"
MODEL = HERE.parent / "v14/cola"
EXTRACTOR_VERSION = "cola-per-manuscript-v2"
sys.path.insert(0, str(MODULES))
from tokenizers import BertWordPieceTokenizer


def manuscript_sentences(text):
    units = re.split(r"(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bProf)[.!?]+(?:\s+|(?=[A-Z]))|\n+", body(text))
    return [s.strip() for s in units if len(re.findall(r"[A-Za-z]+", s)) >= 5]


def summary_features(probabilities):
    p = np.asarray(probabilities if len(probabilities) else [.5], dtype=float)
    return [float(p.mean()), float(np.quantile(p, .25)), float((p >= .5).mean())]


def assess_sentences(corpus):
    groups = [(record["key"], manuscript_sentences(record["text"])) for record in corpus]
    if not any(sentences for _, sentences in groups):
        return {key: [] for key, _ in groups}

    tokenizer = BertWordPieceTokenizer(str(MODEL / "vocab.txt"), lowercase=False)
    tokenizer.enable_padding()
    tokenizer.enable_truncation(192)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(MODEL / "model_quantized.onnx"), opts, providers=["CPUExecutionProvider"])

    def run(strings):
        encoded = tokenizer.encode_batch(strings)
        feed = {name: np.array([getattr(item, attr) for item in encoded], dtype=np.int64)
                for name, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"))}
        logits = session.run(None, feed)[0]
        return 1 / (1 + np.exp(logits[:, 0] - logits[:, 1]))

    good, bad = run(["She gave me some good advice.", "She have give me some good advices."])
    if good <= bad:
        raise ValueError("Acceptability label orientation failed its sanity check.")
    # The quantized model's activation ranges depend on the other sentences in
    # its batch. Keep every batch within one manuscript to reproduce single-input
    # scoring regardless of the other essays, their lengths, or their order.
    response = {}
    for key, sentences in groups:
        values = []
        for start in range(0, len(sentences), 32):
            values.extend(run(sentences[start:start + 32]).tolist())
        response[key] = values
    return response


def cached_sentences(records, path):
    """Keep historical unversioned measurements separate from per-manuscript scores."""
    path = Path(path)
    records = list(records)
    texts = {r["key"]: sha256(r["text"].encode("utf8")).hexdigest() for r in records}
    if path.exists():
        stored = json.loads(path.read_text(encoding="utf8"))
        if (stored.get("extractor_version") == EXTRACTOR_VERSION and stored.get("text_sha256") == texts
                and set(stored.get("sentences", {})) == set(texts)):
            return stored["sentences"]
    sentences = assess_sentences(records)
    record = {"extractor_version": EXTRACTOR_VERSION, "text_sha256": texts, "sentences": sentences}
    # Atomic replacement also keeps an interrupted run from leaving a partial cache.
    tmp = NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False)
    tmp_path = Path(tmp.name)
    try:
        with tmp:
            json.dump(record, tmp, ensure_ascii=False, indent=2, allow_nan=False)
            tmp.write("\n")
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return sentences


if __name__ == "__main__":
    corpus = evidence_corpus()
    per_sentence = cached_sentences(corpus, HERE / f"acceptability-sentences-{EXTRACTOR_VERSION}.json")
    for record in corpus:
        record["x"] += summary_features(per_sentence[record["key"]])
    train, test = split(corpus)
    option = (21, 2.0, 0.0, True, True)
    grouped = []
    for training, testing in folds(train):
        grouped.extend(score_set(testing, fit(training, *option)))
    reserved = score_set(test, fit(train, *option))
    report = {"extractor_version": EXTRACTOR_VERSION, "grouped_expanded": metric(grouped), "reserve": metric(reserved),
              "grouped_results": grouped, "reserve_results": reserved, "sentences": per_sentence}
    (HERE / f"acceptability-result-{EXTRACTOR_VERSION}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    for k in ("grouped_expanded", "reserve"):
        print(k, report[k])
