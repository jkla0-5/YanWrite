"""Serve the offline image workbench with a closer reading of actions and event arrangements."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
import sys

from partial_archive import HERE, WORK
from serve_images import Workbench as PreviousWorkbench, image_workbench, restrict_network
from communicative import MODEL, LocalReader, ReadingError, local_server
from attendance import apply as bands, clock_mentions
from attendance_proof import SCHEDULE
from route_witness import inspect_arrangements

sys.path.insert(0,str(WORK/"v38"))
sys.path.insert(0,str(HERE/"reading"))
from counted_actions import counted_action_candidate, read_counted_actions


def route(task, text, evidence):
    brief = task.get("brief") or ""
    dated = bool(evidence["prompt"]["status"]!="unknown" and SCHEDULE.search(brief) and clock_mentions(text))
    return dated, bool(counted_action_candidate(brief,evidence))


def apply_arrangements(result, finding):
    if finding["state"]!="confirmed":
        return result
    revised = bands(result,finding)
    evidence = revised["evidence"]
    *prior, card = evidence["requirements"]
    basis = card["basis"]
    # This is one assessment of the explicitly requested arrangements. Preserve
    # the separate invitation and other completed actions as the reader found them.
    matched = [i for i,r in enumerate(prior) if r.get("basis") and
               (basis in r["basis"] or r["basis"] in basis) and SCHEDULE.search(r["basis"])]
    if len(matched)==1:
        i, = matched
        prior[i] = {**prior[i], **{k:card[k] for k in ("status","meaning","impact","quotes","checked_scope")},
                    "verified_by":"逐项核对钟点及获取参加指引的途径"}
        evidence = {**evidence,"requirements":prior}
    else:
        finding_card = {**card,"kind":"安排的可用性","scope":"core"}
        evidence = {**evidence,"requirements":prior, "observations":[*evidence["observations"],finding_card]}
    return {**revised,"evidence":evidence}


def show_actions(result, card):
    if not card:
        return result
    evidence = result["evidence"]
    observation = {"kind":"可核对的实质答复","scope":"supporting","basis":card["basis"],"quotes":card["quotes"],
                   "meaning":f"题目要求“{card['basis']}”。以下 {len(card['quotes'])} 处分别表达不同的实际答复。",
                   "impact":"用于核对正文写了哪些行动，本项未单独加分。"}
    return {**result,"evidence":{**evidence,"observations":[*evidence["observations"],observation]},
            "counted_actions":card}


class Workbench(PreviousWorkbench):
    def review(self, task, text):
        include_actions = task.get("review_counted_actions") is True
        task = {k:v for k,v in task.items() if k != "review_counted_actions"}
        result = super().review(task,text)
        date_check, action_check = route(task,text,result["evidence"])
        action_check = action_check and include_actions
        if not date_check and not action_check:
            return result
        brief = task["brief"]
        checking_actions = not date_check
        try:
            with self.device, local_server("cpu",MODEL,HERE/"additional-reader.log",context_size=5120) as (session,address):
                reader = LocalReader(session,address)
                if date_check:
                    result = apply_arrangements(result,inspect_arrangements(reader,brief,text))
                if action_check:
                    checking_actions = True
                    result = show_actions(result, read_counted_actions(reader,brief,text,result["evidence"]))
            return result
        except (ValueError,TypeError,KeyError,OSError,RuntimeError) as error:
            if checking_actions:
                evidence = result["evidence"]
                notice = {"kind":"答复条数复核","scope":"supporting","meaning":"附加复核未完成，本次未确认答复条数。","quotes":[]}
                return {**result,"evidence":{**evidence,"observations":[*evidence["observations"],notice]}}
            raise ReadingError("本机未能完成正文及安排复核。可重新提交本次评分。") from error

    def health(self):
        status = super().health()
        status["rubric"] = "practical-arrangements"
        if status["status"]!="unavailable":
            status["message"] = "本机小作文评分、实质答复复核与图片识别研究版"
        return status


@contextmanager
def study_server(port):
    with image_workbench(port) as server:
        server.runtime = Workbench(server.device)
        server.product=server.product.replace(b"1.41.0-photo",b"1.42.0-arrangements").replace(
            "1.41.0 本机".encode(),"1.42.0 本机".encode())
        insert = b"""+ '<p id="short-score-status" """
        request = b"body: JSON.stringify({task, text}),"
        if server.product.count(insert)!=1 or server.product.count(request)!=1:
            raise ValueError("无法定位工作台的语义评分选项")
        checkbox = """+ '<label><input id="review-counted-actions" type="checkbox"> 另行核对题目要求的答复条数（较慢）</label>'\n    """.encode()
        server.product = server.product.replace(insert,checkbox+insert).replace(request,
            b'body: JSON.stringify({task: {...task, review_counted_actions: document.getElementById("review-counted-actions")?.checked === true}, text}),')
        yield server


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8223)
    args=parser.parse_args()
    sys.addaudithook(restrict_network)
    with study_server(args.port) as server:
        print(f"研写工作台（本机研究版） http://127.0.0.1:{server.server_port}/",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
