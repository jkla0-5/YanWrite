"""Align explicit classroom annotations with the exact original letter tokens."""
from difflib import SequenceMatcher
import json
import re
import unicodedata

from corpus import HERE, WORK, load_corpus


TOKENS = re.compile(r"[a-z]+(?:'[a-z]+)?", re.I)
PARENTHETICAL = re.compile(r"\(([^()]*[\u4e00-\u9fff][^()]*)\)")
SECTION = re.compile(r"批改点评如下\s*[:：]?(?:\*\*)?")
SEVERITY = re.compile(r"不能理解|不知(?:所云|道你(?:想|要))|影响理解|意思不清|看不懂|句意不明")
FORM = re.compile(r"拼写|大写|小写|标点")
LANGUAGE = re.compile(r"改为|语法|时态|改成|搭配|用法|词性|应为|句型|冠词|介词|单复数|主谓|^加|^删")
TASK = re.compile(r"题目|题意|审题|要点|换个角度|写作目的|第一个问题的论据|应该再指出一个问题")


def tokens(text):
    return [match.group().lower() for match in TOKENS.finditer(text)]


def comment_kind(comment):
    for kind, pattern in (("comprehension", SEVERITY), ("task", TASK), ("mechanics", FORM), ("language", LANGUAGE)):
        if pattern.search(comment):
            return kind
    return None


def parse_annotations(block):
    words = []
    marks = []
    last = 0
    for match in PARENTHETICAL.finditer(block):
        words.extend(tokens(block[last:match.start()]))
        kind = comment_kind(match[1])
        if kind and words:
            marks.append((len(words) - 1, kind, match[1]))
        last = match.end()
    words.extend(tokens(block[last:]))
    return words, marks


def archive(record):
    if match := re.fullmatch(r"dio(\d+)(?:-\d+|a)?", record["key"]):
        return WORK / "v13" / f"dio{match[1]}.txt"
    if match := re.fullmatch(r"ch(\d+)", record["key"]):
        return WORK / "v14/series" / f"{match[1]}.txt"
    return None


def align(record, source):
    original = tokens(unicodedata.normalize("NFKC", record["text"]))
    published = unicodedata.normalize("NFKC", source.read_text(encoding="utf8"))
    chunks = SECTION.split(published)[1:]
    best = None
    for passage in chunks:
        graded = re.split(r"(?m)^\s*\*{0,2}\s*\d+(?:\.\d+)?\s*分\b", passage, maxsplit=1)[0]
        annotated, marks = parse_annotations(graded)
        matcher = SequenceMatcher(None, annotated, original, autojunk=False)
        positions = {a + j: b + j for a, b, n in matcher.get_matching_blocks() for j in range(n)}
        matched = len(positions) / max(1, len(original))
        if matched < 0.86:
            continue
        edits = [dict(index=positions[i], kind=kind, comment=comment) for i, kind, comment in marks if i in positions]
        if edits and (best is None or matched > best["token_coverage"]):
            best = {"id": record["key"], "group": record["group"], "role": record["role"],
                    "source_file": str(source.relative_to(WORK)), "token_coverage": round(matched, 4),
                    "tokens": original, "edits": edits}
    return best


if __name__ == "__main__":
    aligned = []
    for record in load_corpus():
        path = archive(record)
        if path and path.exists() and (result := align(record, path)):
            aligned.append(result)
    (HERE / "teacher-edits.json").write_text(json.dumps(aligned, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print("aligned teacher-comment manuscripts", len(aligned), "teacher annotations", sum(len(r["edits"]) for r in aligned))
