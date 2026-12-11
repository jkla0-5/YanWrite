"""Read a ban on signing the writer's own name at the place where it applies."""
import re


ALTERNATIVE = re.compile(
    r"""^[ \t]*(?:at the end of (?:the|your) (?:letter|notice|email|message))?\s*[.;]\s*"""
    r"""(?:please\s+)?use\s+["“‘'](?P<name>[^"”’'\r\n]{1,60})["”’']\s+instead\b""", re.I)


def apply_signed_name(brief, text, checks):
    row = checks.get('sender_name')
    if not row or not re.search(r"\bsign\s+(?:your\s+)?(?:own|real|legal)\s+name\b", row['basis'], re.I):
        return checks
    end = brief.find(row['basis']) + len(row['basis'])
    approved = ALTERNATIVE.match(brief[end:])
    # A separate whole-letter ban takes precedence if both really apply.
    if not approved or re.search(r'\b(?:do not|must not)\s+(?:use|include|give|disclose|write)\s+your\s+(?:own|real|legal) name', brief, re.I):
        return checks
    stripped = text.rstrip()
    last = stripped.splitlines()[-1].strip() if stripped else ''
    final = len(stripped)
    start = final - len(last)
    quote = {'start':start, 'end':final, 'text':last}
    allowed = approved.group('name')
    same = bool(last and ' '.join(last.split()).casefold() == ' '.join(allowed.split()).casefold())
    meaning = '落款使用题面指定的署名' if same else '落款与指定署名不一致，仅凭姓名无法判断是否为真名'
    return {**checks, 'sender_name':{**row, 'basis':brief[brief.find(row['basis']):end+approved.end()],
            'status':'complete' if same else 'unknown', 'meaning':meaning,'impact':meaning,
            'quotes':[quote] if last else [], 'scope_kind':'signature',
            'checked_scope':{'start':start,'end':final,'sentences':int(bool(last))}}}
