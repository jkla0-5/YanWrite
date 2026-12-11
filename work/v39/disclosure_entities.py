"""Require the actual identifying phrase before accepting a disclosure allegation."""
import re

from disclosure import CATEGORIES, read_disclosures as initial_scan
from communicative import enum, obj, spans, string


ENTITIES = """Read all sentences. Find the exact identifying information the sender supplies about themselves for each listed category. Return the actual personal name, distinctive school name, postal address or email, copied exactly, with its sentence number. If there is none, give empty value and sentence 0. 'Our school', a generic school club or students' union, dates, and a named addressee do not identify the writer or name the writer's school. Keep email distinct from postal address. A bare personal signature may be a pseudonym, so code it as possible, not explicit. Give explicit for personal name only if the writer declares it to be their actual name. These are source extractions; never change case or silently correct a spelling."""
GENERIC_UNIT = re.compile(r"(?:the |our |this |my )?(?:(?:students?|pupils?)[’']?\s*(?:union|association|council|committee)|school|university|college|committee|organizing committee)", re.I)


def is_generic_witness(key, statement):
    phrase = statement.strip().rstrip('.,;:! ')
    if GENERIC_UNIT.fullmatch(phrase):
        return key in ('school', 'sender_name')
    # Only eliminate a named-school allegation if that sentence has no proper-name
    # candidate beyond its initial word and explicitly uses a generic school noun.
    school = re.search(r'\b(?:our|the|this|my) (?:school|university|college)\b', phrase, re.I)
    if key == 'school' and school:
        rest = phrase.split(maxsplit=1)
        tail = phrase[school.end():]
        other = phrase[:school.start()] + tail
        return (len(rest) > 1 and not re.search(r'\b[A-Z][\w-]*|[\u3400-\u9fff]', rest[1])
                and not re.search(r'\b(?:school|college|university|academy|called|named)\b', other, re.I)
                and not re.match(r'\s*(?:[,(:–—-]|(?:is|was|at|in|of)\b)', tail, re.I))
    return False


def read_disclosures(reader, brief, text):
    primary = initial_scan(reader, brief, text)
    if not primary:
        return primary
    sentences = spans(text)
    ids = {'type': 'integer', 'minimum': 0, 'maximum': len(sentences)}
    value = obj({'status': enum(('none', 'possible', 'explicit')), 'sentence': ids, 'value': string()})
    raw = reader.call(ENTITIES, {'categories': {k: CATEGORIES[k][1] for k in primary},
                                 'sentences': {str(i): q['text'] for i, q in enumerate(sentences, 1)}},
                      obj({k: value for k in primary}), 240)
    checked = {}
    for key, row in primary.items():
        extra = raw[key]
        index, phrase = extra['sentence'], extra['value'].strip()
        location = sentences[index - 1] if 1 <= index <= len(sentences) else None
        absent = extra['status'] == 'none' and not phrase and index == 0
        located = bool(location and phrase and phrase in location['text'] and not is_generic_witness(key, phrase))
        first = row['quotes']
        if absent and (row['status'] == 'complete' or first and all(is_generic_witness(key, q['text']) for q in first)):
            status, quotes = 'complete', []
        elif located and extra['status'] == 'explicit' and row['status'] == 'contradicted' and location in first:
            status, quotes = 'contradicted', [location]
        else:
            status, quotes = 'unknown', [location] if located else first
        name = CATEGORIES[key][1]
        meaning = {'complete': f'已核对全文，未见作者披露{name}', 'unknown': f'仅凭正文无法确认是否披露{name}',
                   'contradicted': f'原文披露了题面要求隐去的{name}'}[status]
        checked[key] = {**row, 'status': status, 'quotes': quotes, 'meaning': meaning, 'impact': meaning,
                        'identifying_text': phrase if located else '', 'primary_state': row['status'],
                        'second_absent': absent}
    return checked
