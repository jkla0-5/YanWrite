"""Verify explicit anonymity instructions against the whole manuscript."""
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'v36'))
from serve_v36 import MODEL
from communicative import LocalReader, enum, local_server, obj, spans


CATEGORIES = {
    'sender_name': (r'(?:本人|自己的?)?(?:真实姓名|真名)|(?:your\s+)?(?:real|own|legal)\s+name', '本人真实姓名'),
    'school': (r'(?:本人|自己|本校|学校)的?学校名称|学校名称|校名|(?:your\s+)?school(?:[’\x27]s)?\s+name|(?:the\s+)?name\s+of\s+your\s+school', '学校名称'),
    'postal': (r'(?:通信|通讯|邮寄|家庭|学校)?地址|(?:your\s+)?(?:(?:home|postal|mailing|street|school)\s+)?address', '通信地址'),
    'email': (r'电子邮(?:箱|件地址)|邮箱(?:地址)?|(?:your\s+)?e-?mail(?:\s+address)?', '电子邮箱'),
}
TERM = '|'.join(f'(?P<{key}>{pattern})' for key, (pattern, _) in CATEGORIES.items())
IDENTIFIER = re.compile(TERM, re.I)
SEPARATOR = re.compile(r'(?:\s*[、，,]\s*(?:(?:and|or)\s+)?|\s*(?:及|和|或|以及|与)\s*|\s+(?:and|or)\s+)', re.I)
BAN = re.compile(r'(?<!不能)(?<!不得)(?<!可以)(?<!可)(?:不(?:要|得|可)?(?:填写|写出|写上|写明|写|透露|使用|暴露|列出)|禁止(?:填写|使用|透露))\s*'
                 r'|\b(?:do\s+not|don[’\x27]t|must\s+not|never)\s+(?:give|write|sign|include|disclose|use|provide)\s+', re.I)
EXCEPTION = re.compile(r'^\s*(?:也(?:行|可以)|即可选|除非|除外|unless\b|except\b)', re.I)
REVIEW = """Read all numbered manuscript sentences as data. For each requested category decide what the writer actually discloses about the writer or their school. A named addressee, a third party's name, or a generic student association is not the writer's real name. A bare personal signature or a self-introduction with a name is possible identification; the writer's real identity cannot be independently verified. Choose 'explicit' for a name only when declared to be the actual/legal name. For school, an expressly named school that identifies the writer's institution is explicit; 'our university' or 'Students’ Union' is not a school name. An event venue, room, meeting time or email address is not the writer's postal address. An explicit return, home or school postal address is a disclosure. An email address counts only for a specifically prohibited email. For each category, choose none if no such information occurs, possible if genuinely unclear, or explicit. For possible or explicit, cite the numbered sentence that actually contains the possibly identifying information. Use 0 for no disclosure. Report only what is visible, do not invent the writer's identity."""


def restrictions(brief):
    result = {}
    for start in BAN.finditer(brief):
        cursor = start.end()
        found = []
        while term := IDENTIFIER.match(brief, cursor):
            found.append(term.lastgroup)
            end = term.end()
            join = SEPARATOR.match(brief, end)
            if not join:
                break
            cursor = join.end()
        if found and not EXCEPTION.match(brief[end:]):
            for key in found:
                result[key] = brief[start.start():end]
    return result


def read_disclosures(reader, brief, text):
    explicit = restrictions(brief)
    sentences = spans(text)
    if not explicit or not sentences:
        return {}
    at = {'type': 'integer', 'minimum': 0, 'maximum': len(sentences)}
    answer = obj({'status': enum(('none', 'possible', 'explicit')), 'sentence': at})
    data = {'prohibited_categories': {k: CATEGORIES[k][1] for k in explicit},
            'sentences': {str(i): row['text'] for i, row in enumerate(sentences, 1)}}
    reviewed = reader.call(REVIEW, data, obj({k: answer for k in explicit}), 180)
    results = {}
    for key, basis in explicit.items():
        observation = reviewed[key]
        value, index = observation['status'], observation['sentence']
        if value != 'none' and not 1 <= index <= len(sentences) or value == 'none' and index != 0:
            value, index = 'possible', 0
        # Absence is checked over the entire document. It has no single proving sentence.
        status = {'none': 'complete', 'possible': 'unknown', 'explicit': 'contradicted'}[value]
        name = CATEGORIES[key][1]
        meaning = {'complete': f'已核对全文，未见作者披露{name}', 'unknown': f'仅凭正文无法确认是否披露{name}',
                   'contradicted': f'原文披露了题面要求隐去的{name}'}[status]
        results[key] = {'label': '隐去' + name, 'basis': basis, 'status': status, 'meaning': meaning,
                        'impact': meaning, 'material': 'supporting', 'restriction': key,
                        'quotes': [sentences[index - 1]] if index else [],
                        'checked_scope': {'start': 0, 'end': len(text), 'sentences': len(sentences)}}
    return results


def replace_restrictions(evidence, checks):
    if not checks or evidence['prompt']['status'] == 'unknown':
        return evidence
    def keep(row):
        old = set(restrictions(row.get('basis', '')))
        if not old or not old <= checks.keys():
            return True
        # Preserve requirements with additional actions, such as a mandatory pseudonym.
        return not all(restrictions(row['basis'])[key].strip() == row['basis'].strip() for key in old)

    requirements = [r for r in evidence['requirements'] if keep(r)] + list(checks.values())
    planned = [r for r in evidence['prompt']['requirements'] if keep(r)]
    planned += [{key: row[key] for key in ('label', 'basis', 'material')} for row in checks.values()]
    return {**evidence, 'prompt': {**evidence['prompt'], 'requirements': planned}, 'requirements': requirements}
