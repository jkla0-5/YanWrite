"""Extract observable task details that a recipient can act on."""
import re
import unicodedata


OPINION_REQUIRED = re.compile(r"征求.{0,8}(?:意见|看法)|询问.{0,7}(?:意见|看法)")
OPINION_OBJECT = r"(?:opinions?|suggestions?|ideas?|thoughts?|views?|feedback|advice|input)"
OPINION_REQUEST = re.compile(
    rf"\b(?:what do you think|tell me what you think|how do you feel)\b"
    rf"|\b(?:could|would|can) you (?:please )?(?:give|share|send|offer|tell)\b[^.!?]{{0,38}}\b{OPINION_OBJECT}\b"
    rf"|\b(?:i hope you (?:can|could|will)|please) (?:give|share|send|offer|tell)\b[^.!?]{{0,42}}\b{OPINION_OBJECT}\b"
    rf"|\b(?:i would (?:welcome|appreciate)|i would like to hear)\b[^.!?]{{0,22}}\byour {OPINION_OBJECT}\b",
    re.I,
)
INVITATION = re.compile(r"邀请|应邀|\binvit", re.I)
COMPLAINT = re.compile(r"投诉|\bcomplaint\b", re.I)
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DAY = r"(?:0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?"
DATE = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|tonight)\b"
                  rf"|\b(?:{MONTH}\.?\s*{DAY}|{DAY}\s+(?:of\s+)?{MONTH})\b", re.I)
HOUR = re.compile(r"\b(?:\d{1,2}[:.]\d{2}|(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
                  r"\s*(?:[ap]\.?m\.?|o'?clock)|morning|afternoon|evening|noon|midnight)\b", re.I)
VENUE = re.compile(r"\b(?:at|in|outside|near)\s+[^,.!?;\n]{0,46}\b(?:hall|home|room|auditorium|center|centre|theat(?:er|re)|"
                   r"building|museum|cafe|cafeteria|library|park|gate|garden|gym|square|corner|office)\b", re.I)
PLANNED_EVENT = re.compile(r"\b(?:be held|take place|will (?:start|begin|end|be|follow)|be followed by|schedule[ds]? (?:for|to)|"
                           r"(?:event|occasion|ceremony|party|festival|banquet|meeting|conference|session|dinner)\b)", re.I)
REPLY = re.compile(r"\b(?:please (?:reply|respond|confirm|let me know)|rsvp|confirmation deadline)\b", re.I)
PROBLEM = re.compile(r"\b(?:broke|broken|fault|defect|fails?|did not work|does not work|didn't work|"
                     r"won't work|refused|not received|delayed|dissatisf|torn|overcharged|stopped|wrong|dirty|"
                     r"needs? recharg|cannot be|can not be|cannot accept|not be able|too (?:small|slow|noisy))", re.I)
NEW_FACT = re.compile(r"\b(?:after|before|when|despite|because|since|within|hours?|days?|weeks?|months?|"
                      r"last|yesterday|first|twice|three|another)\b|\d", re.I)
REPAIR = re.compile(r"\b(?:refund|repair|replace|exchange|look into|look at|investigate|send a replacement|return|money back|"
                    r"clear explanation|respond to|take action|arrange a)\b", re.I)
REQUEST = re.compile(r"\b(?:i (?:would like|request|expect|hope|ask)|(?:can|could|would) you|please|it if)\b", re.I)


def find_invitation_details(text):
    text = re.sub(r"\b([ap])\.\s*m\.(?=\s+[A-Z]|\s*$)", r"\1m.", text)
    text = re.sub(r"\b([ap])\.\s*m\.", r"\1m", text, flags=re.I)
    text = re.sub(rf"\b({MONTH})\.(?=\s*{DAY}\b)", r"\1 ", text, flags=re.I)
    sentences = re.split(r"[!?]+|\.(?!\d)|\n\s*\n", text)
    event_clauses = [clause for clause in sentences if PLANNED_EVENT.search(clause) and not REPLY.search(clause)]
    event = " ".join(event_clauses)
    return {"day": bool(DATE.search(event)), "time": bool(HOUR.search(event)), "venue": bool(VENUE.search(event))}


def notice_explicit_opinion_request(record, task, text):
    flag = record["flag"]
    prompt = " ".join(str(task.get(name) or "") for name in ("title", "brief"))
    match = OPINION_REQUEST.search(text)
    # Clear only the single missing-purpose flag when every task check found a match.
    if flag["missingIntent"] == 1 and flag["required"] and flag["covered"] == flag["required"] and OPINION_REQUIRED.search(prompt) and match:
        flag["missingIntent"] = 0
        record["x"][9] = float(bool(flag["wrongPerson"] or flag["conflict"]))
        return match[0]
    return ""


def collect(record, task):
    text = unicodedata.normalize("NFKC", record["text"]).replace("’", "'")
    purpose = " ".join(str(task.get(name) or "") for name in ("title", "genre", "brief"))
    fixed = notice_explicit_opinion_request(record, task, text)
    invite = find_invitation_details(text) if INVITATION.search(purpose) else None
    complaint = None
    if COMPLAINT.search(purpose):
        clauses = re.split(r"[.!?;\n]+", text)
        diagnosed = record["flag"].get("complaintEvidence") or {}
        complaint = {"explained_incident": any(PROBLEM.search(c) and NEW_FACT.search(c) for c in clauses),
                     "actionable_request": any(REPAIR.search(c) and REQUEST.search(c) for c in clauses)
                     and not (diagnosed.get("damagedRequest") and not diagnosed.get("requestedAction"))}
    return {"recovered_opinion_request": fixed, "invitation": invite, "complaint": complaint}


def features(evidence):
    invitation, complaint = evidence["invitation"], evidence["complaint"]
    return [sum(invitation.values()) / 3 if invitation else 0.5,
            sum(complaint.values()) / 2 if complaint else 0.5]
