"""Require direct evidence before retaining the upper mark of the 7–8 band."""
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'v32'))
from writing import score_files as v32_score_files
from credit_probe import verify_credit
from communicative import MODEL, ReadingError, local_server

MAX_GENERIC_SUPPORT=.20


def generic(vote):
    return max(vote['from_first_order'],vote['from_reversed_order'])<=MAX_GENERIC_SUPPORT


def apply(result,text):
    credit=result.get('credit_details') or {}
    if result['prediction']!=8 or credit.get('positive'):
        return result
    evidence=result['evidence']
    try:
        with local_server('vulkan',MODEL,HERE/'upper-slot.log',context_size=5120) as (s,url):
            vote=verify_credit(s,url,evidence,text)
    except (OSError,ValueError,RuntimeError) as error:
        raise ReadingError('本地档内事实核对未完成，可重新评分') from error
    choice={**result,'upper_slot_check':vote}
    if generic(vote):
        choice.update(prediction=7,decision={**result['decision'],'reasons':[
            '原文已经传达写作目的，正文支撑多为概括性表达，本档取7分']})
    return choice


def score_files(paths):
    texts={record['key']:record['text'] for record in (json.loads(p.read_text('utf8')) for p in paths)}
    return [apply(row,texts[row['id']]) for row in v32_score_files(paths)]
