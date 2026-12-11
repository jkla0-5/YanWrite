"""Resolve uncertain identification using independent, source-located mentions."""
from disclosure_entities import read_disclosures as paired_review
from disclosure import CATEGORIES
from communicative import arr, enum, obj, spans, string


MENTIONS = """Read the whole letter for the ONE requested kind of identifying information. List actual qualifying mentions only, as exact phrases. Return an empty list if the writer gives none. An addressee's or another person's identity does not identify the sender. For the writer's real name, an expressly declared legal/real name is explicit, a personal signature or self-introduction is possible, and a group signature identifies no individual. For the writer's school name, report the actual specific institution of the writer; 'our school' and general references to school are not names. For postal address, report an address for the writer, not the meeting venue or an email. Distinguish possible from explicitly supplied information. Each quotation must be copied from its numbered sentence; do not conjecture an identity."""


def read_disclosures(reader, brief, text):
    checks = paired_review(reader, brief, text)
    sentences = spans(text)
    source = {str(i): row['text'] for i, row in enumerate(sentences, 1)}
    item = obj({'phrase': string(), 'sentence': {'type': 'integer', 'minimum': 1, 'maximum': len(sentences)},
                'kind': enum(('possible', 'explicit'))})
    for key, row in list(checks.items()):
        if row['status'] != 'unknown':
            continue
        mentions = reader.call(MENTIONS, {'category': CATEGORIES[key][1], 'sentences': source},
                               obj({'mentions': arr(item, 4)}), 180)['mentions']
        if mentions:
            # A new allegation alone is insufficient; uncertainty is already visible.
            continue
        # A located identity, or two consistent allegations, still needs manual review.
        if row.get('identifying_text') or row.get('primary_state') != 'complete' and not row.get('second_absent'):
            continue
        meaning = '已核对全文，未见作者披露' + CATEGORIES[key][1]
        checks[key] = {**row, 'status': 'complete', 'quotes': [], 'meaning': meaning, 'impact': meaning}
    return checks
