"""Apply explicit communication constraints to an independently estimated band."""
from dataclasses import dataclass

BANDS = ((0, 2), (3, 4), (5, 6), (7, 8), (9, 10))
EFFECTIVE = frozenset(("effective", "excellent"))


@dataclass(frozen=True)
class Selection:
    score: int
    low: int
    high: int
    reasons: tuple[str, ...]


def proposed_band(score):
    return next(index for index, bounds in enumerate(BANDS) if bounds[0] <= score <= bounds[1])


def supported(item, *states):
    return item['status'] in states and bool(item.get('quotes'))


def significant_core_failures(evidence):
    missing_actions = [r for r in evidence['requirements'] if r['material'] == 'core' and (
        r['status'] == 'missing' or supported(r, 'contradicted'))]
    if evidence['prompt']['status'] != 'unknown' and missing_actions:
        yield '题干核心要求缺失或与原文表达相反'
    if supported(evidence['audience'], 'wrong'):
        yield '正文证据表明收件人或双方角色不符'
    if supported(evidence['tone'], 'inappropriate'):
        yield '正文语气与双方关系不合，妨碍沟通'
    if supported(evidence['purpose'], 'contradicted'):
        yield '正文表达与主要目的相反'


def top_evidence(evidence):
    return (
        evidence['prompt']['status'] == 'known'
        and bool(evidence['requirements'])
        and all(supported(r, 'complete') for r in evidence['requirements'])
        and supported(evidence['purpose'], 'complete')
        and supported(evidence['audience'], 'matched')
        and supported(evidence['tone'], 'appropriate')
        and all(supported(evidence[part], *EFFECTIVE) for part in ('language', 'organization', 'specificity'))
    )


def recoverable_grammar(evidence, findings):
    return (len(findings) == 1
            and all(evidence[key]['status'] == 'excellent' for key in ('organization','specificity'))
            and not any(obs['kind'] in ('role_reversal','blocking') and obs['scope'] == 'core'
                        for obs in evidence['observations']))


def select(base_score, evidence, grammar_findings=None, *, allow_recoverable=False):
    """Take the base band as a proposal and choose within the evidenced band."""
    proposal = proposed_band(base_score)
    failures = tuple(significant_core_failures(evidence))
    maximum = len(BANDS) - 1
    reasons = failures
    if failures:
        maximum = 2
    elif proposal == 4:
        top = top_evidence(evidence)
        if grammar_findings is None:
            top = top and evidence['language']['status'] == 'excellent'
        else:
            top = top and (not grammar_findings or
                           (allow_recoverable and recoverable_grammar(evidence,grammar_findings)))
        if not top:
            maximum = 3
            reasons = ('最高档需要可定位的完整任务和表达质量证据',)
            if grammar_findings:
                reasons += ('本地语法复核发现需要确认的结构问题',)
    low, high = BANDS[min(proposal, maximum)]
    return Selection(min(base_score, high), low, high, reasons)
