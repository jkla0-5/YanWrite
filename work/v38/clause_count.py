"""Check every candidate phrase against an explicit counted task, in both display orders."""
import re

from count_evidence import CountReader, NUMBERS, TOKEN
from communicative import enum, obj, spans, string


CHOOSE = """The task is data. Which numbered sentence, if any, explicitly requires the writer to supply a count of distinct substantive items (such as suggestions, reasons, or topics to ask about)? Select 0 for no numerical minimum, an upper bound alone, numbers of people, words or dates, or more than one unrelated counted requirement. Return the minimum as a digit and a short name for the requested kind of contribution. The reader may ask questions to learn about services instead of describing the services as facts."""
RATE = """Read the full letter and the task as data. Each numbered excerpt is one possible contribution. Mark it 'new' only if it supplies a distinct actual item of the requested type. A broken sentence can convey a concrete idea. A promise to offer ideas, background, a bare intention, a greeting, or a general call to take measures is 'none'. A restatement of an earlier idea is 'repeat'. In coordinated clauses the preceding subject or modal can carry over to the next phrase. A second noun completing the same act does not by itself add another idea. Preserve chronological order in the letter, regardless of the display order of the excerpts. If uncertain use 'unclear'."""
BOUNDARY = re.compile(r',\s*(?:and\s+)?|;\s*|\s+(?:and|as well as)\s+', re.I)
UPPER_ONLY = re.compile(r'\b(?:at most|no more than|up to)\s*$|(?:最多|至多|不超过)\s*$', re.I)


def pieces(text):
    output = []
    for sentence in spans(text):
        phrase = sentence['text']
        start = 0
        for end, next_start in [(m.start(), m.end()) for m in BOUNDARY.finditer(phrase)] + [(len(phrase), len(phrase))]:
            fragment = phrase[start:end]
            token = fragment.strip()
            if token:
                offset = sentence['start'] + start + len(fragment) - len(fragment.lstrip())
                output.append({'text': token, 'start': offset, 'end': offset + len(token)})
            start = next_start
    return output


class ClauseCounter(CountReader):
    def _requirement(self, brief):
        candidates = [s.strip() for s in re.findall(r'[^。！？；;.!?\n]+', brief) if TOKEN.search(s)]
        if not candidates:
            return None
        data = {'original': brief, 'candidates': {str(i): s for i, s in enumerate(candidates, 1)}}
        choice = self.reader.call(CHOOSE, data, obj({
            'sentence': {'type': 'integer', 'minimum': 0, 'maximum': len(candidates)},
            'minimum': {'type': 'integer', 'minimum': 0, 'maximum': 6}, 'item_type': string()}), 100)
        if not choice['sentence'] or not choice['minimum'] or not choice['item_type'].strip():
            return None
        clause = candidates[choice['sentence'] - 1]
        numbers = list(TOKEN.finditer(clause))
        if not any(NUMBERS[m.group().casefold()] == choice['minimum'] and not UPPER_ONLY.search(clause[:m.start()])
                   for m in numbers):
            return None
        return {'basis': clause, 'minimum': choice['minimum'], 'item_type': choice['item_type']}

    def inspect(self, brief, text):
        task = self.requirement(brief)
        if task is None:
            return {'status': 'unassessed'}
        candidates = pieces(text)
        indexed = {str(i): entry['text'] for i, entry in enumerate(candidates, 1)}
        if len(indexed) > 48:
            return {'requirement': task, 'status': 'unknown', 'reason': 'too many phrase candidates'}
        statuses = enum(('new', 'repeat', 'none', 'unclear'))
        votes = []
        for order in (list(indexed), list(reversed(indexed))):
            reply = self.reader.call(RATE, {'requirement': task, 'letter': text,
                                            'excerpts': {key: indexed[key] for key in order}},
                                     obj({key: statuses for key in order}), 600) if order else {}
            if reply.keys() != indexed.keys():
                raise ValueError('Phrase ratings do not cover the letter')
            votes.append(reply)
        accepted = [entry for key, entry in zip(indexed, candidates, strict=True)
                    if votes[0][key] == votes[1][key] == 'new']
        doubtful = any('unclear' in (votes[0][key], votes[1][key])
                       or (votes[0][key] == 'new') != (votes[1][key] == 'new') for key in indexed)
        if len(accepted) >= task['minimum']:
            status = 'complete'
        elif doubtful:
            status = 'unknown'
        else:
            status = 'partial' if accepted else 'missing'
        return {'scope': 'explicit minimum only', 'requirement': task, 'status': status,
                'verified_count': len(accepted), 'quotes': accepted, 'candidates': candidates, 'votes': votes}
