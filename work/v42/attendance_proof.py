"""Verify purported time and access evidence instead of accepting a bare 'usable' verdict."""
import re

from attendance import PLAN, clock_mentions
from communicative import enum, obj, spans, string


SCHEDULE = re.compile(r"时间|地点|安排|细节|详情|参加方式|如何参加|日期|报名|"
                      r"\b(?:arrangements?|details?|when|where|how|times?|dates?|venues?|logistics)\b", re.I)

TIME = """Extract evidence; do not grade. Identify which numbered sentence states when the recipient should attend the event. An earlier anecdote is not the intended appointment. Does the writing establish whether that hour is before or after noon? If yes, return an exact phrase that distinguishes the two (not just the bare clock or calendar date), or a stated shared schedule the recipient already knows. If the clock has no such evidence, use unspecified and leave the phrase empty. Do not assume an hour from what is usual for the kind of event. A stated ordinary workday schedule, daytime activity or a meal can be evidence when it actually establishes the hour in context. Return no_event_time if the bare clock refers to another event. Use unknown when unsure which hour is the intended one."""

ACCESS = """Extract what the guest is told to do to reach or join the intended event. If the writer directs the guest to another person or group for joining instructions, copy one exact phrase which identifies that referral. Else leave referral empty. Next, independently look anywhere in the text, including later sentences, for a concrete way to reach either the event or the source of directions. E.g. name of room, existing shared online group, actual phone/email, an explicit invitation to reply to the author, a named contact the recipient actually knows, or a promise to send instructions. Merely saying that some staff can help does not locate those staff. A generic remote event or a calendar date by itself is not an access route. Return the shortest exact phrase providing the way, or an empty string if there is none. Do not invent a requirement to name any particular online platform. Use unclear when evidence conflicts."""

REVIEW = """Two different readers want to follow this assignment and message without guessing. Review only the referred person or group. A response that requests the reader to consult a person or group for arrival or joining instructions establishes a referral. Does the message also supply a genuine source of directions that the recipient can reach? Examples include a room, a contact address, a known member of their own group, the organizer explicitly asking the recipient to reply for details, the known meeting place, or arrangements that will be sent. A generic suggestion to find unspecified helpers gives no contact path by itself. Return a literal quote for any reachable path, otherwise return an empty string. Mark uncertain if the sender relies on an unexplained arrangement which might already be shared. Do not penalize being polite or merely mentioning volunteers."""

ROUTE_FACT = """Audit the facts printed on the page. Copy the words giving an event venue, meeting channel, direct contact instructions, or promised delivery of directions. A specific contact that the recipient already has (their own supervisor, for example) counts as an available contact. A generic 'ask staff how to join' identifies whom to ask but does not identify how to reach them. If no method appears, give an empty quote and classify the text as referral_only only if there is an explicit direction to consult an intermediary for participation instructions. Give unknown if the writer relies on shared knowledge, or your reading cannot establish this. Use other for anything else. Inspect the complete message, not only the cited line. The assessment concerns what the author actually communicated."""
PERIOD_CONTEXT = re.compile(r"\b(?:morning|afternoon|evening|night|midnight|noon|breakfast|lunch|dinner|sunrise|sunset)\b"
                            r"|\b\d{1,2}(?::\d\d)?\s*[ap]\.?\s*m\b|\b[ap]\.m\.",re.I)

def locate_phrase(text, phrase):
    phrase = phrase.strip()
    if not phrase or text.count(phrase) != 1:
        return None
    start = text.index(phrase)
    return {"text":phrase,"start":start,"end":start+len(phrase)}


def inspect(reader, brief, text, plan_cache=None, *, corroborate=False, facts=False):
    times = clock_mentions(text)
    if not times or not SCHEDULE.search(brief):
        return {"state":"not_applicable"}
    cache = {} if plan_cache is None else plan_cache
    if brief not in cache:
        cache[brief] = reader.call(PLAN,{"assignment":brief},obj({"basis":string()}),120)["basis"].strip()
    basis = cache[brief]
    if not basis or basis not in brief or not SCHEDULE.search(basis):
        return {"state":"not_applicable"}
    source = spans(text)
    request = {"assignment":brief,"sentences":{str(i):s["text"] for i,s in enumerate(source,1)}}
    clock = reader.call(TIME, request, obj({"sentence":{"type":"integer","minimum":0,"maximum":len(source)},
                          "period":enum(("specified","unspecified","no_event_time","unknown")),
                          "period_phrase":string()}),180)
    result = {"basis":basis,"state":"unconfirmed","clock_reading":clock,
              "checked_scope":{"start":0,"end":len(text),"sentences":len(source)}}
    idx = clock["sentence"]
    if clock["period"]!="unspecified" or clock["period_phrase"].strip() or not idx:
        return result
    when = source[idx-1]
    if not any(when["start"]<=t["start"]<when["end"] for t in times):
        return result
    if corroborate and PERIOD_CONTEXT.search(text):
        result["hold"] = "正文另有时段线索，保留原档。"
        return result
    reach = reader.call(ACCESS,request,obj({"referral":string(),"access_route":string(),
                         "certainty":enum(("clear","unclear"))}),200)
    result["access_reading"] = reach
    where = locate_phrase(text,reach["referral"])
    if not where or reach["access_route"].strip() or (not corroborate and reach["certainty"]!="clear"):
        return result
    if facts:
        independent = reader.call(ROUTE_FACT,{"assignment":brief,"full_message":text},
                                  obj({"classification":enum(("available","referral_only","other","unknown")),
                                       "method_quote":string()}),160)
        result["route_fact"] = independent
        if independent["classification"]=="referral_only" and not independent["method_quote"].strip():
            return {**result,"state":"confirmed","quotes":[when,where],"reading":{
                "meaning":"收件人知道钟点。原文没有交代是早上还是晚上，也没有说怎样联系提供参加指引的人。"}}
        return result
    second = reader.call(REVIEW,{"message":text,"assignment":brief,"proposed_referral":where["text"]},
                         obj({"referral_for_directions":enum(("yes","no","uncertain")),
                              "reachable_path_quote":string(),"certainty":enum(("clear","uncertain"))}),160)
    result["access_review"] = second
    if second["referral_for_directions"]=="yes" and second["certainty"]=="clear" and not second["reachable_path_quote"].strip():
        result.update(state="confirmed",quotes=[when,where],reading={
            "meaning":"给出了钟点，但未明确早晚；让收件人另找人了解参加方式，全文未说明怎样找到对方。"})
    return result


def with_corroboration(reader, brief, text, plan_cache=None):
    return inspect(reader, brief, text, plan_cache, corroborate=True)


def with_source_facts(reader, brief, text, plan_cache=None):
    return inspect(reader, brief, text, plan_cache, corroborate=True, facts=True)
