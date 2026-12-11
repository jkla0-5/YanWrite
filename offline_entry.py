"""Run YanWrite using only runtime paths relative to this extracted directory."""

from pathlib import Path
import os
import re
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
APPS = {"workbench": "serve_ocr.py", "phone": "phone_bridge.py"}


def configure():
    # Prefer app-local VC DLLs and Node. Remove ambient developer tooling and Python package paths.
    windows = Path(os.environ.get("SystemRoot", "C:/Windows"))
    directories = [ROOT / "runtime/node", ROOT / "runtime/python", windows / "System32", windows]
    os.environ["PATH"] = os.pathsep.join(map(str, directories))
    for key in tuple(os.environ):
        if key.upper().startswith("LLAMA_") or key.upper() in {
            "NODE_OPTIONS", "NODE_PATH", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS"
        }:
            os.environ.pop(key)
    if hasattr(os, "add_dll_directory"):
        dll_path = os.add_dll_directory(str(ROOT / "runtime/python"))
    else:
        dll_path = None
    sys.path.insert(0, str(WORK / "ocr46"))
    return dll_path


def select_backend():
    backend = os.environ.get("YANWRITE_BACKEND", "auto").lower()
    if backend not in ("cpu", "vulkan", "auto"):
        raise ValueError("YANWRITE_BACKEND must be cpu, vulkan, or auto")
    if backend != "auto":
        return backend
    server = WORK / "v20/tools/llama-vulkan/llama-server.exe"
    try:
        probe = subprocess.run([server, "--list-devices"], cwd=server.parent, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=12,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return "cpu"
    gpu = re.search(r"^\s*Vulkan\d+:\s+", probe.stdout, re.MULTILINE)
    return "vulkan" if probe.returncode == 0 and gpu else "cpu"


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in APPS:
        raise SystemExit("Usage: offline_entry.py workbench|phone [arguments]")
    mode = sys.argv.pop(1)
    dll_dir = configure()
    if mode == "workbench" and "--help" not in sys.argv:
        os.environ["YANWRITE_BACKEND"] = select_backend()
        print(f'Inference: {os.environ["YANWRITE_BACKEND"]}', flush=True)
    try:
        runpy.run_path(str(WORK / "ocr46" / APPS[mode]), run_name="__main__")
    finally:
        if dll_dir is not None:
            dll_dir.close()


if __name__ == "__main__":
    main()
