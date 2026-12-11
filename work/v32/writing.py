"""Apply the same v32 decision to the blind scorer and the HTTP workbench."""
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'v30'))
from live_score import score_files as original_score_files
from grade import BANDS, NAMES
from scope_and_band import revise
from credit_probe import verify_credit
from communicative import MODEL, ReadingError, local_server


def revise_result(result,text):
    estimate,evidence=revise(result['incumbent'],result['evidence'],text,result['grammar'])
    approved=None
    if estimate.score>result['incumbent']:
        try:
            with local_server('vulkan',MODEL,HERE/'live-credit.log',context_size=5120) as (session,address):
                approved=verify_credit(session,address,evidence,text)
        except (OSError,ValueError,RuntimeError) as error:
            raise ReadingError('本机档内复核未完成，可重新评分') from error
        if not approved['positive']:
            estimate,_=revise(result['incumbent'],evidence,text,result['grammar'],scope=False,credit=False)
    band=[estimate.low,estimate.high]
    index=BANDS.index(tuple(band))
    return {**result,'prediction':estimate.score,'evidence':evidence,'mode':'semantic','credit_details':approved,
            'band':f'{estimate.low}–{estimate.high}分 · {NAMES[index]}',
            'reasons':list(estimate.reasons),
            'decision':{'index':index,'range':band,'reasons':list(estimate.reasons) or
                        ['正文证据支持原估分所在档次']}}


def score_files(paths):
    texts={record['key']:record['text'] for record in (json.loads(p.read_text('utf8')) for p in paths)}
    return [revise_result(item,texts[item['id']]) for item in original_score_files(paths)]
