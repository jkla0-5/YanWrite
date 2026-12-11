"""Package the current workbench while downloading the large resources on first run."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
SOURCE = HERE.parent / "verification-enhanced/YanWrite-Offline"
STAGE = HERE.parent / "installer-stage/YanWrite"
OUTPUT = PROJECT / "outputs/YanWrite-最新版安装包.zip"
SEVENZIP = Path("C:/Program Files/7-Zip/7z.exe")
UNUSED_HARPER = {
    "slimBinary.js", "slimBinaryInlined.js", "harper_wasm_slim_bg.wasm",
    "harper_wasm_bg.wasm", "binary.js",
}


def include(relative):
    if relative.suffix in {".gguf", ".log", ".pyc", ".jsonl", ".ndjson"}:
        return False
    if "__pycache__" in relative.parts or relative.name.startswith((".resources", ".setup")):
        return False
    if relative.suffix in {".pyi", ".ts"}:
        return False
    if "harper.js" in relative.parts and relative.name in UNUSED_HARPER:
        return False
    return relative.name != "opencv_videoio_ffmpeg510_64.dll"


def stage(rebuild=False):
    if rebuild and STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True, exist_ok=False)
    app = STAGE / "app"
    for path in sorted(SOURCE.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(SOURCE)
        if relative.parts[0] not in {"work", "runtime"} and relative.name not in {"offline_entry.py", "验证本机.py"}:
            continue
        if not include(relative):
            continue
        target = app / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    for name in ("setup_resources.py", "resources.json"):
        shutil.copy2(HERE / name, app / name)
    unzip_guard = (
        'if not exist "%~dp0app\\runtime\\python\\python.exe" (\n'
        '  echo 请先将整个压缩包完整解压到电脑文件夹，再双击本文件。\n'
        '  pause\n'
        '  exit /b 1\n'
        ')\n'
    )
    for name, backend, extra in (
        ("Start-YanWrite.cmd", "auto", "--open-browser --reuse-existing"),
        ("Start-CPU.cmd", "cpu", "--open-browser"),
    ):
        code = (
            '@echo off\nchcp 65001 >nul\ntitle 研写 YanWrite\nsetlocal\n'
            + unzip_guard
            + 'pushd "%~dp0app" || exit /b 1\n'
            '"runtime\\python\\python.exe" -B -X utf8 setup_resources.py\n'
            'set "YANWRITE_EXIT=%ERRORLEVEL%"\nif not "%YANWRITE_EXIT%"=="0" goto finish\n'
            f'set "YANWRITE_BACKEND={backend}"\n'
            f'"runtime\\python\\python.exe" -B -X utf8 offline_entry.py workbench {extra} %*\n'
            'set "YANWRITE_EXIT=%ERRORLEVEL%"\n:finish\npopd\n'
            'if not "%YANWRITE_EXIT%"=="0" pause\nexit /b %YANWRITE_EXIT%\n'
        )
        (STAGE / name).write_text(code, "utf8", newline="\r\n")
    phone = (
        '@echo off\nchcp 65001 >nul\ntitle 研写 YanWrite 手机连接\nsetlocal\n'
        + unzip_guard
        + 'pushd "%~dp0app" || exit /b 1\n'
        '"runtime\\python\\python.exe" -B -X utf8 offline_entry.py phone %*\n'
        'set "YANWRITE_EXIT=%ERRORLEVEL%"\npopd\n'
        'if not "%YANWRITE_EXIT%"=="0" pause\nexit /b %YANWRITE_EXIT%\n'
    )
    (STAGE / "Pair-Phone.cmd").write_text(phone, "utf8", newline="\r\n")
    (STAGE / "使用说明.txt").write_text(
        "研写 YanWrite 使用说明\n\n"
        "1. 先完整解压\n"
        "   请把整个压缩包解压到普通文件夹（不要在压缩包预览窗口里直接双击），所在磁盘建议预留至少 12 GB 剩余空间。\n\n"
        "2. 首次启动（自动下载运行资源）\n"
        "   双击 Start-YanWrite.cmd。首次使用会自动从国内源下载约 9.1 GB 运行资源，支持中断后继续。\n"
        "   准备完成后会自动打开工作台，以后可完全离线使用。\n\n"
        "3. 如果启动遇到问题\n"
        "   - 显卡不兼容或识别较慢/报错：改双击 Start-CPU.cmd（纯 CPU 模式）。\n"
        "   - 提示缺少系统组件（DLL）：先双击 app\\runtime\\VC_redist.x64.exe 安装一次，再重新启动。\n\n"
        "4. 手机拍照传电脑\n"
        "   手机与电脑连接同一 Wi-Fi，先启动工作台，再双击 Pair-Phone.cmd，用手机浏览器打开显示的链接。\n\n"
        "5. 更换设备前先备份\n"
        "   在工作台「我的 → 导出备份」保存记录和照片，在新设备同一位置导入即可。\n",
        "utf8",
        newline="\r\n",
    )
    files = [p for p in STAGE.rglob("*") if p.is_file()]
    print(json.dumps({"stage": str(STAGE), "files": len(files),
                      "bytes": sum(p.stat().st_size for p in files)}, ensure_ascii=False), flush=True)


def archive():
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    pending = OUTPUT.with_name(OUTPUT.stem + ".pending.zip")
    pending.unlink(missing_ok=True)
    files = sorted(p.relative_to(STAGE.parent).as_posix() for p in STAGE.rglob("*")
                   if p.is_file() and include(p.relative_to(STAGE)))
    listing = HERE.parent / "installer-stage/files.txt"
    listing.write_text("\n".join(files) + "\n", "utf8")
    subprocess.run([str(SEVENZIP), "a", "-tzip", "-mm=Deflate", "-mx=7", "-mmt=4",
                    "-scsUTF-8", "-bsp0", "-bso0", str(pending), "@" + str(listing)],
                   cwd=STAGE.parent, check=True)
    subprocess.run([str(SEVENZIP), "t", "-bsp0", "-bso0", str(pending)], check=True)
    pending.replace(OUTPUT)
    with OUTPUT.open("rb") as stream:
        from hashlib import file_digest
        digest = file_digest(stream, "sha256").hexdigest()
    OUTPUT.with_suffix(".zip.sha256").write_text(digest + "\n", "ascii")
    print(json.dumps({"archive": str(OUTPUT), "bytes": OUTPUT.stat().st_size,
                      "sha256": digest, "files": len(files)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("operation", choices=("stage", "archive"))
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    if args.operation == "stage":
        stage(rebuild=args.rebuild)
    else:
        archive()
