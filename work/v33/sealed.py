"""Bind the accepted v33 scorer to the existing private holdout protocol."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from upper_slot import HERE,score_files
sys.path.insert(0,str(HERE.parent/'v31'))
from holdout import check_packet,digest,historical_inputs,inspect,load,make_packets,put_new,verify_freeze
from freeze_candidate import digest_file

BASE=HERE.parent/'v32/freeze.json'
LOCK=HERE/'freeze.json'
FILES=('upper_slot.py','serve_v33.py','run_probe.py','report.json','sealed.py')


def binding():
    base=verify_freeze(BASE)
    report=load(HERE/'report.json')
    if not report['acceptance']['accepts_replacement']:
        raise ValueError('The v33 variant has not passed the development gate')
    return {'candidate':'v33-upper-slot','v32_dependency':base,
            'scope':'passed historical development gate; independent cohort not scored',
            'file_sha256':{name:digest_file(HERE/name) for name in FILES}}


def verified():
    manifest=load(LOCK)
    if manifest!=binding():
        raise ValueError('The v33 freeze or an inherited model dependency has changed')
    return digest(manifest)


def main():
    cli=ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest='command',required=True)
    sub.add_parser('freeze')
    lock=sub.add_parser('seal')
    for arg in ('intake','packet','private_key'):
        lock.add_argument(arg,type=Path)
    run=sub.add_parser('score')
    for arg in ('packet','predictions'):
        run.add_argument(arg,type=Path)
    args=cli.parse_args()
    if args.command=='freeze':
        data=binding()
        if not LOCK.is_file():
            put_new(LOCK,data)
        elif load(LOCK)!=data:
            raise ValueError('A different v33 freeze is already present')
        print('Frozen candidate:',digest(data))
        return
    frozen=verified()
    if args.command=='seal':
        if args.packet.resolve()==args.private_key.resolve() or args.packet.exists() or args.private_key.exists():
            cli.error('Choose separate, new file paths for private labels and blind inputs')
        intake=load(args.intake)
        coverage=inspect(intake,*historical_inputs())
        packet,key=make_packets(intake,coverage,frozen)
        put_new(args.private_key,key)
        put_new(args.packet,packet)
        return
    packet=load(args.packet)
    check_packet(packet)
    if packet['frozen_candidate']!=frozen or args.predictions.exists():
        cli.error('Use inputs committed to v33 and a new predictions path')
    with TemporaryDirectory() as directory:
        inputs=[]
        for i,row in enumerate(packet['records']):
            path=Path(directory)/f'{i}.json'
            put_new(path,row)
            inputs.append(path)
        forecasts=score_files(inputs)
    if verified()!=frozen:
        raise ValueError('The v33 scorer changed during the blind run')
    put_new(args.predictions,{'frozen_candidate':frozen,'packet_sha256':digest(packet),
                              'scores':[{'id':r['id'],'prediction':r['prediction']} for r in forecasts]})


if __name__=='__main__':
    main()
