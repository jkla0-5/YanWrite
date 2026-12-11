"""Resolve a quote returned as both a referral and a purported way to reach the helper."""
from attendance import clock_mentions
from attendance_proof import locate_phrase, with_source_facts
from communicative import enum, obj, spans, string


CONTACT = """Interpret this one sentence in the context of the entire message. It mentions a person or group to ask about joining. Does the quoted phrase also give a concrete way for this reader to find the helper or the event? A telephone number, a named venue or counter, an address, a particular familiar contact or a known group chat is a concrete route. If it only repeats the direction to find, consult, ask, or get help from a person/group and adds no information about how or where to do so, choose repeats_referral. If there is explicit or shared contact information anywhere in the message choose available. If unsure, choose unclear. For available, provide the exact phrase indicating the usable route. Ignore whether a reader could in principle reply to any email: look for what this author arranged or explicitly offered."""


def resolve(reader, finding, text):
    check = finding.get("route_fact",{})
    if finding["state"]!="unconfirmed" or check.get("classification")!="referral_only" or not check.get("method_quote"):
        return finding
    source = spans(text)
    referral = locate_phrase(text,finding["access_reading"]["referral"])
    claimed = locate_phrase(text,check["method_quote"])
    if not referral or not claimed:
        return finding
    line = next((s for s in source if s["start"]<=min(referral["start"],claimed["start"]) and
                 max(referral["end"],claimed["end"])<=s["end"]),None)
    if line is None:
        return finding
    judged = reader.call(CONTACT,{"full_message":text,"sentence":line["text"],"phrase":claimed["text"]},
                         obj({"kind":enum(("repeats_referral","available","unclear")),"concrete_route":string()}),160)
    finding = {**finding, "contact_review":judged}
    # The schema requires a string even on the negative branch. The reader
    # sometimes writes "None" there instead of an empty string.
    no_quote = judged["concrete_route"].strip().casefold() in {"", "no", "none", "n/a", "null"}
    if judged["kind"]!="repeats_referral" or not no_quote:
        return finding
    when = source[finding["clock_reading"]["sentence"]-1]
    assert clock_mentions(when["text"])
    return {**finding,"state":"confirmed","quotes":[when,line],"reading":{
        "meaning":"信中给出钟点但未交代早晚。原文让收件人另找人询问，却未提供找到对方的方式。"}}


def assess(reader, brief, text, cache=None):
    return resolve(reader,with_source_facts(reader,brief,text,cache),text)
