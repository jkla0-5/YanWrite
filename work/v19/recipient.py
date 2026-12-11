"""Identify explicit role, name, or register conflicts with a letter's addressee."""
import re
import unicodedata


GREETING = re.compile(r"^\s*(?:dear|hello|hi)\s+([^,，:：\n.!?]{1,100})", re.I)
NAMED_TITLE = re.compile(r"\b(?:prof(?:essor)?\.?|dr\.?|mr\.?|mrs\.?|ms\.?)\s+([A-Z][a-z]+)\b", re.I)
ROLES = {
    "student": re.compile(r"\bstudents?\b|学生|留学生", re.I),
    "expert": re.compile(r"\b(?:experts?|specialists?)\b|专家", re.I),
    "staff": re.compile(r"\b(?:faculty|teachers?|professors?|lecturers?)\b|导师|教授|教师|老师", re.I),
    "editor": re.compile(r"\beditors?\b|编辑|主编", re.I),
    "president": re.compile(r"\b(?:president|principal|chancellor)\b|校长", re.I),
    "retailer": re.compile(r"\b(?:customer service|sales manager|store manager)\b|网店|客服|店长|售后", re.I),
}
INTERNATIONAL = re.compile(r"国际|留学|\b(?:international|overseas|foreign|exchange)\b", re.I)
LOCAL = re.compile(r"本国|国内|\b(?:chinese|domestic|local)\s+students?\b", re.I)
DIRECT_INSULT = re.compile(r"\b(?:you (?:are|are such) (?:an? )?(?:idiot|moron|stupid|incompetent)|you (?:idiots|morons)|shut up)\b", re.I)


def assess_recipient(text, task):
    normal = unicodedata.normalize("NFKC", text).replace("’", "'")
    audience = task.get("audience") or ""
    match = GREETING.search(normal)
    greeting = match[1].strip() if match else ""
    expected = {role for role, pattern in ROLES.items() if pattern.search(audience)}
    addressed = {role for role, pattern in ROLES.items() if pattern.search(greeting)}
    conflict = ""
    if expected and addressed and not expected & addressed:
        conflict = greeting
    if "student" in expected and INTERNATIONAL.search(audience) and LOCAL.search(greeting):
        if not INTERNATIONAL.search(greeting):
            conflict = greeting
    names_expected = {name.casefold() for name in NAMED_TITLE.findall(audience) if name.lower() not in {"and", "who", "from", "of"}}
    names_written = {name.casefold() for name in NAMED_TITLE.findall(greeting)}
    if names_expected and names_written and not names_expected & names_written:
        conflict = greeting
    hostile = DIRECT_INSULT.search(normal)
    return {"conflicting_greeting": conflict, "insult": hostile[0] if hostile else ""}


def apply_recipient_evidence(record, task):
    result = assess_recipient(record["text"], task)
    if result["conflicting_greeting"]:
        record["flag"]["wrongPerson"] = True
        record["x"][9] = 1
    if result["insult"]:
        record["flag"]["tone"] = max(2, record["flag"]["tone"])
        record["x"][10] = 1
    return result
