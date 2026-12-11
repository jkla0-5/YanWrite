"""Correct a duplicated prohibition before choosing the band and check explicit signature instructions."""
from argparse import ArgumentParser
import re
import sys

from serve_recipient import Workbench as PriorWorkbench, workbench_html as prior_html
from serve_v39 import HERE, MODEL, finish_scores, open_workbench, restrict_network, review_disclosures
from disclosure import restrictions
from signing_scope import ALTERNATIVE


def source_clause(value):
    return value.strip().rstrip('。.!！;；').rstrip()


def duplicate(row, checks):
    basis = source_clause(row.get('basis',''))
    for check in checks.values():
        span = source_clause(check['basis'])
        if basis and basis.casefold()==span.casefold():
            return True
        if check.get('scope_kind')=='signature' and basis and basis in span and restrictions(basis).get('sender_name'):
            return 'instead' not in basis.casefold()
    return False


def fix_duplicate(result, task, text):
    evidence = result['evidence']
    rows = evidence['requirements']
    checks = {r['restriction']:r for r in rows if r.get('restriction')}
    if not checks or not any(duplicate(r,checks) for r in rows if not r.get('restriction')):
        return result
    new = [r for r in rows if not r.get('restriction') and not duplicate(r,checks)]
    # Reuse the original submission's model readings and base mark.
    prompt = evidence['prompt']
    original = {**result,'evidence':{**evidence,'requirements':new,'prompt':{**prompt,'requirements':[
        r for r in prompt['requirements'] if not duplicate(r,checks) and r['label'] not in {x['label'] for x in checks.values()}
    ]}}}
    fixed=review_disclosures(original,task,text,checks)
    fixed['duplicate_source_review']={'before':result['prediction'],'after':fixed['prediction']}
    return fixed


def named_signature(brief):
    # Only literal instructions in the supplied assignment are accepted.
    name = r"[A-Z][A-Za-z’'\-]+(?:[ \t]+[A-Z][A-Za-z’'\-]+){0,3}"
    explicit = re.search(rf'(?:^|(?<=[，,。.!！；;\n]))\s*(?:请|须|应|必须)?(?:署名|签名)(?:为|用)?\s*[“"]?(?P<name>{name})[”"]?\s*(?:[。.!！；;]|$)',brief)
    if explicit:
        return explicit.group('name'), explicit.group().strip()
    bans = restrictions(brief)
    ban = bans.get('sender_name','')
    if ban and re.search(r'\bsign\s+',ban,re.I):
        start=brief.index(ban)
        end=start+len(ban)
        alternate=ALTERNATIVE.match(brief[end:])
        if alternate:
            return alternate['name'],brief[start:end+alternate.end()]
    return None


PERSONAL_LINE=re.compile(r"[A-Z][A-Za-z’'\-]{1,30}(?:[ \t]+[A-Z][A-Za-z’'\-]{1,30}){0,3}")
CLOSING=re.compile(r"(?:yours(?:\s+(?:sincerely|faithfully|truly))?|your sincerely|sincerely|(?:best|kind|warm) regards|regards|best wishes|respectfully|with gratitude)[,!. ]*",re.I)


def fix_signature(result,task,text):
    required = named_signature(task.get('brief',''))
    evidence=result['evidence']
    if not required or evidence['prompt']['status']=='unknown':
        return result
    lines = [s.strip() for s in text.rstrip().splitlines() if s.strip()]
    if len(lines)<2 or not CLOSING.fullmatch(lines[-2]) or not PERSONAL_LINE.fullmatch(lines[-1]):
        return result
    name,basis=required
    actual=lines[-1]
    normalize=lambda s:' '.join(s.split()).casefold()
    if normalize(actual)==normalize(name):
        return result
    end=len(text.rstrip())
    quote={'text':actual,'start':end-len(actual),'end':end}
    selected={'label':'使用题目指定的署名','material':'supporting','basis':basis,
              'status':'contradicted','quotes':[quote],'meaning':f'题面要求署名 {name}，原稿落款为 {actual}',
              'impact':'落款与指定署名不一致','verified_by':'题干与文末署名逐字核对'}
    previous=evidence['requirements']
    def rest(rows):
        alias = rf'use\s+["“‘\x27]?{re.escape(name)}["”’\x27]?\s+instead'
        return [r for r in rows if not ((source_clause(r.get('basis','')) in (source_clause(basis),name)
                                        or re.fullmatch(alias,source_clause(r.get('basis','')),re.I))
                                       and not r.get('restriction'))]
    active=rest(previous)+[selected]
    # Personal identity and using the prescribed alias concern the same signature. Only the explicit mismatch is scored.
    excluded=[r for r in active if r.get('restriction') and (r['status']=='complete' or r.get('scope_kind')=='signature')]
    prompt=evidence['prompt']
    revised={**evidence,'prompt':{**prompt,'requirements':rest(prompt['requirements'])+
             [{k:selected[k] for k in ('label','material','basis')}]},'requirements':[r for r in active if r not in excluded]}
    key=result['id']
    updated,=finish_scores({key:{'key':key,'task':{**task,'type':'small','points':task.get('points') or []},'text':text}},
                           {key:revised},{key:result['incumbent']})
    updated['evidence']['requirements'].extend(excluded)
    updated['signature_mismatch']={'initial':result['prediction'],'actual':actual,'prescribed':name}
    return updated


class Workbench(PriorWorkbench):
    def initial_review(self,task,text):
        result=super().initial_review(task,text)
        return fix_signature(fix_duplicate(result,task,text),task,text)

    def health(self):
        value=super().health()
        value['rubric']='checked-basis'
        if value['status']!='unavailable':
            value['message']='v40.1 题干与署名复核试验入口'
        return value


def workbench_html(source):
    return prior_html(source).replace(b'1.40.0-recipient',b'1.40.1-source').replace('1.40.0 本机'.encode(),'1.40.1 本机'.encode())


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('--port',type=int,default=8223)
    sys.addaudithook(restrict_network)
    with open_workbench(cli.parse_args().port,'vulkan',MODEL) as server:
        server.runtime=Workbench()
        server.product=workbench_html(server.product)
        print(f'研写工作台研究入口 http://127.0.0.1:{server.server_port}/',flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=='__main__':
    main()
