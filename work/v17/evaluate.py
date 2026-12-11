"""Keep teacher labels out of prediction. Freeze writes model and feature-code fingerprints."""
import argparse
from hashlib import sha256
from pathlib import Path
from blind_gate import fingerprint,read,write,split_check,predictions_check
from trial import features,score

p=Path(__file__).resolve().parent
inputs=['trial.py','numeric.js','blind_gate.py','evaluate.py','numeric-fit.json','training-manifest.json',
        'development.json','../v16/context_check.py','../v16/lex.json','../v16/signals.js','../v16/fluency.js','../v15/epub-check/EPUB/book.js']
def version():
    return {n:sha256((p/n).read_bytes()).hexdigest() for n in inputs}

def verify(inputs_path,labels_path,output_path):
    if output_path.exists():
        raise SystemExit('Choose a fresh path to preserve past test results.')
    assert version()==read(p/'frozen.json'),'Code, training set or model changed after freeze'
    train=read(p/'training-manifest.json')
    student=read(inputs_path)
    keys={r['key'] for r in student}
    if len(keys)!=len(student) or any(set(r)-{'key','id','task','text'} for r in student):
        raise SystemExit('Provide unique keys and raw exam inputs only.')
    model=read(p/'numeric-fit.json')
    estimates=[{'id':r['key'],'prediction':score(x,model)} for r,x in zip(student,features(student))]
    write(output_path,estimates)
    references=read(labels_path)
    pairs={r['key']:fingerprint(r['text']) for r in student}
    if {r['id'] for r in references}!=keys or any(pairs[r['id']]!=r['digest'] for r in references):
        raise SystemExit('The reference application and evaluated scripts differ.')
    errors, n=split_check(train,references)
    control={r['id']:r['prediction'] for r in read(p/'development.json') if r['id'] in {'ch180128','dio45584-0'}}
    errors+=predictions_check(references,estimates,control)
    write(output_path.with_name(output_path.stem+'-verdict.json'),{'ready':not errors,'n':n,'errors':errors,'model':version()['numeric-fit.json']})
    return not errors

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    sub=cli.add_subparsers(required=True,dest='mode')
    sub.add_parser('freeze')
    check=sub.add_parser('verify')
    for path in ['inputs','teachers','output']:check.add_argument(path,type=Path)
    args=cli.parse_args()
    if args.mode=='freeze':write(p/'frozen.json',version())
    elif not verify(args.inputs,args.teachers,args.output):raise SystemExit(1)
