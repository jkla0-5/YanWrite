"""Search each sentence separately for a usable way in, including an established shared channel."""
from attendance_resolution import assess
from communicative import enum, obj, spans


SYSTEM = """Read the assignment and original letter. For EACH numbered sentence, check whether it contributes a usable way of reaching the planned event or finding joining instructions. 'route' includes an established group or usual space, an identifiable venue or contact method, a usable link, a stated future delivery of access details, or permission to reply directly for directions. 'referral' only tells the recipient to consult unnamed helpers without saying where or how. 'other' is a time, topic, announcement, salutation, general request to participate, or other information without a way to reach the event. Use 'uncertain' if a sentence might provide a usable route that requires interpreting other sentences. A clock or the word online only tells when or the medium and does not name an access route. Assess each sentence independently; a clear route in any one sentence suffices even if another sentence is vague."""


def check_other_routes(reader,finding,brief,text):
    if finding["state"]!="confirmed":
        return finding
    sentences = spans(text)
    indexed = {str(i):s["text"] for i,s in enumerate(sentences,1)}
    schema = obj({n:enum(("route","referral","other","uncertain")) for n in indexed})
    verdicts = reader.call(SYSTEM,{"assignment":brief,"original_sentences":indexed},schema,350)
    if set(verdicts)!=set(indexed):
        raise ValueError("Incomplete sentence review")
    possible = [sentences[int(n)-1] for n,v in verdicts.items() if v in ("route","uncertain")]
    return {**finding,"state":"unconfirmed" if possible else "confirmed",
            "route_witnesses":possible,"sentence_checks":verdicts}


def inspect_arrangements(reader,brief,text,cache=None):
    return check_other_routes(reader,assess(reader,brief,text,cache),brief,text)
