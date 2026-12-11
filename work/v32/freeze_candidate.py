"""Record the accepted development candidate and its local runtime dependencies."""
from argparse import ArgumentParser
from hashlib import file_digest
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys

from writing import HERE

ROOT=HERE.parents[1]


def environment_versions():
    node=subprocess.run(['node','--version'],check=True,capture_output=True,text=True,timeout=8).stdout.strip()
    return {'python':platform.python_version(),'node':node,
            'python_packages':{k:version(k) for k in ('numpy','scipy','scikit-learn','requests','onnxruntime','tokenizers')}}


def digest_file(path):
    with path.open('rb') as stream:
        return file_digest(stream,'sha256').hexdigest()


def lock():
    report=json.loads((HERE/'replay-report.json').read_text('utf8'))
    if not report['acceptance']['confirmed-credit']['accepts_replacement']:
        raise ValueError('The current check did not pass the frozen development gate')
    fixed=[
        'work/v32/writing.py','work/v32/scope_and_band.py','work/v32/serve_v32.py','work/v32/replay-report.json',
        'work/v32/credit_probe.py','work/v32/credit-probe.json',
        'work/v31/holdout.py','work/v30/freeze.json','work/v29/freeze.json',
        'work/v19/tools/Qwen3-4B-Instruct-2507-Q4_K_M.gguf','work/v20/tools/Qwen3.5-9B-Q4_K_M.gguf',
        'work/v15/epub-check/EPUB/book.js','work/v16/signals.js','work/v16/fluency.js','work/v16/lex.json',
        'work/v17/numeric.js','work/v19/harper.mjs','work/v19/tools/jdk-17.0.21.1+2-jre/lib/modules',
    ]
    files={ROOT/name for name in fixed}
    for module in tuple(sys.modules.values()):
        filename=getattr(module,'__file__',None)
        if filename:
            path=Path(filename).resolve()
            if path.is_file() and path.is_relative_to(ROOT) and path.suffix in ('.py','.pyd','.dll'):
                files.add(path)
    for folder,pattern in (
            ('work/v14/cola','*'),('work/v19/node_modules/harper.js','**/*'),
            ('work/v19/tools/LanguageTool-6.6','**/*'),('work/v19/tools/jdk-17.0.21.1+2-jre/bin','*'),
            ('work/v19/tools/llama','*.dll'),('work/v20/tools/llama-vulkan','*.dll'),
            ('work/v19/tools/llama','llama-server.exe'),('work/v20/tools/llama-vulkan','llama-server.exe')):
        files.update(p for p in (ROOT/folder).glob(pattern) if p.is_file())
    return {'candidate':'v32-scope-and-band','runtime':environment_versions(),
            'scope':'passed historical development gate; independent outcome unknown',
            'file_sha256':{path.relative_to(ROOT).as_posix():digest_file(path) for path in sorted(files)}}


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=HERE/'freeze.json')
    args=parser.parse_args()
    data=lock()
    if args.output.is_file():
        if json.loads(args.output.read_text('utf8'))!=data:
            raise ValueError('This path already contains a different frozen candidate')
    else:
        with args.output.open('x',encoding='utf8') as stream:
            stream.write(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    print(f"Verified {len(data['file_sha256'])} local runtime files in {args.output}")


if __name__=='__main__':
    main()
