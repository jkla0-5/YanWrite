"""Verify a specified closing signature without clearing a whole-letter name ban."""

import re


ASSIGNED_NAME = re.compile(
    r"(?<!\w)(?P<ban>do\s+not\s+use\s+your\s+own\s+name)\s*\.\s*"
    r"(?:please\s+)?use\s+(?:\"(?P<straight_double>[^\"\r\n]{1,60})\"|"
    r"'(?P<straight_single>[^'\r\n]{1,60})'|“(?P<curly_double>[^”\r\n]{1,60})”|"
    r"‘(?P<curly_single>[^’\r\n]{1,60})’)\s+instead\b",
    re.IGNORECASE,
)


def assignment(brief):
    """Locate one unambiguous adjacent instruction and its quoted alias."""
    matches = list(ASSIGNED_NAME.finditer(brief))
    if len(matches) != 1:
        return None
    match = matches[0]
    name = next(value for key, value in match.groupdict().items() if key != 'ban' and value)
    return (match, name.strip()) if name.strip() else None


def assigned_signature(brief, text):
    """Return exact evidence for a unique alias on the last nonblank line."""
    instruction = assignment(brief)
    if instruction is None:
        return None
    match, name = instruction
    pattern = re.compile(r'(?<!\w)' + r'\s+'.join(map(re.escape, name.split())) + r'(?!\w)', re.IGNORECASE)
    mentions = list(pattern.finditer(text))
    if len(mentions) != 1:
        return None
    mention = mentions[0]
    lines = text.rstrip().splitlines(keepends=True)
    if not lines or mention.end() != len(text.rstrip()) or lines[-1].strip() != mention.group():
        return None
    return {'basis': match.group(), 'basis_start': match.start(), 'basis_end': match.end(),
            'ban': match.group('ban'),
            'name': name, 'status': 'complete', 'scope_kind': 'signature',
            'quotes': [{'start': mention.start(), 'end': mention.end(), 'text': mention.group()}]}


def review_assigned_signature(brief, text, requirements):
    """Return a display-only correction for v39 sender_name evidence, or None."""
    signature = assigned_signature(brief, text)
    if signature is None:
        return None
    candidates = [(idx, item) for idx, item in enumerate(requirements)
                  if item.get('restriction') == 'sender_name']
    if len(candidates) != 1:
        return None
    index, row = candidates[0]
    if row.get('status') != 'contradicted' or row.get('scope_kind') == 'signature':
        return None
    ban = signature['ban']
    if ' '.join(row.get('basis', '').rstrip('.').split()).casefold() != ' '.join(ban.split()).casefold():
        return None
    (witness,) = signature['quotes']
    quotes = row.get('quotes') or []
    if len(quotes) != 1 or any(quotes[0].get(key) != value for key, value in witness.items()):
        return None
    if row.get('identifying_text') != witness['text']:
        return None
    meaning = '结尾符合题面指定署名要求，全文是否另披露本人真实姓名仍待核。'
    disclosure = {'label': row['label'], 'basis': row['basis'], 'material': row['material'],
                  'restriction': 'sender_name', 'status': 'unknown', 'meaning': meaning,
                  'impact': meaning, 'quotes': []}
    return {'index': index, 'signature': signature, 'disclosure': disclosure}
