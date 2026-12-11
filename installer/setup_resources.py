"""Install the pinned runtime resources once, then keep daily use offline."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import file_digest, sha256
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import shutil
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
SPACE_BUFFER_BYTES = 512 * 1024 * 1024


def format_size(num_bytes):
    if num_bytes >= 1024 ** 3:
        return f"{num_bytes / 1024 ** 3:.2f} GB"
    if num_bytes >= 1024 ** 2:
        return f"{num_bytes / 1024 ** 2:.1f} MB"
    return f"{num_bytes / 1024:.0f} KB"


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def resource_path(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("运行资源的目标路径无效。")
    return path


def verified(path, item):
    return path.is_file() and path.stat().st_size == item["size"] and checksum(path) == item["sha256"]


def check_disk_space(root, pending_items):
    needed = 0
    for item in pending_items:
        final = resource_path(root, item["path"])
        if final.is_file() and final.stat().st_size == item["size"]:
            continue
        partial = final.with_name(final.name + ".part")
        existing = partial.stat().st_size if partial.is_file() else 0
        if 0 < existing <= item["size"]:
            needed += item["size"] - existing
        else:
            needed += item["size"]
    if needed <= 0:
        return
    required = needed + SPACE_BUFFER_BYTES
    free = shutil.disk_usage(root).free
    if free < required:
        raise RuntimeError(
            f"当前磁盘剩余空间不足（还需约 {format_size(required)}，当前剩余 {format_size(free)}）。"
            "请把整个 YanWrite 文件夹移到空间更大的磁盘后再双击启动。"
        )


def receive(url, partial, item, progress):
    offset = partial.stat().st_size if partial.exists() else 0
    if offset > item["size"]:
        partial.unlink()
        offset = 0
    if offset == item["size"]:
        return
    parsed = urlsplit(url)
    query = dict(parse_qsl(parsed.query))
    query.update(download="true", part=str(offset))
    url = urlunsplit(parsed._replace(query=urlencode(query)))
    request = Request(url, headers={
        "Range": f"bytes={offset}-", "Accept-Encoding": "identity",
        "User-Agent": "YanWrite-Installer/1.0",
    })
    with urlopen(request, timeout=30) as response:
        if response.status == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
            if (not match or int(match[1]) != offset or int(match[3]) != item["size"]
                    or not offset <= int(match[2]) < item["size"]):
                raise ValueError("下载位置不符，正在重试。")
        elif response.status == 200:
            offset = 0
        else:
            raise ValueError("下载服务暂不可用。")
        with partial.open("ab" if offset else "wb") as output:
            while block := response.read(1024 * 1024):
                offset += len(block)
                if offset > item["size"]:
                    raise ValueError("下载文件大小不符。")
                output.write(block)
                progress(offset, item["size"])
    if offset != item["size"]:
        raise ValueError("本次下载未完成，可重新启动继续。")


def install_resource(root, item, progress=lambda current, total: None, on_status=lambda message: None):
    final = resource_path(root, item["path"])
    if verified(final, item):
        return
    final.parent.mkdir(parents=True, exist_ok=True)
    partial = final.with_name(final.name + ".part")
    failure = None
    urls = item["urls"]
    url_index = 0
    for attempt in range(8):
        before = partial.stat().st_size if partial.exists() else 0
        try:
            if before < item["size"]:
                on_status(f"正在连接下载源 {url_index + 1}/{len(urls)}...")
            receive(urls[url_index], partial, item, progress)
            on_status("正在校验文件完整性...")
            if not verified(partial, item):
                partial.unlink(missing_ok=True)
                raise ValueError("文件校验未通过，正在切换下载源重试。")
            partial.replace(final)
            return
        except (OSError, ValueError, HTTPError, URLError, HTTPException) as error:
            failure = error
            after = partial.stat().st_size if partial.exists() else 0
            if after <= before:
                url_index = (url_index + 1) % len(urls)
            if attempt < 7:
                time.sleep(min(attempt + 1, 3))
    raise RuntimeError("运行资源下载未完成，请检查网络后重新双击启动，已有进度会继续保留。") from failure


@contextmanager
def installation_lock(root):
    import msvcrt
    with (root / ".setup.lock").open("a+b") as handle:
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("另一个窗口正在准备运行资源，请等待该窗口完成。") from None
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def prepare(root=ROOT, verify_only=False):
    manifest = root / "resources.json"
    raw = manifest.read_bytes()
    items = json.loads(raw)["resources"]
    receipt_file = root / ".resources-ready.json"
    try:
        receipt = json.loads(receipt_file.read_bytes())
    except (OSError, ValueError):
        receipt = {}
    manifest_hash = sha256(raw).hexdigest()
    states = {}
    if receipt.get("manifest_sha256") == manifest_hash:
        states = receipt.get("files", {})

    with installation_lock(root):
        ready = {}
        announced = False
        pending_items = []
        for item in items:
            path = resource_path(root, item["path"])
            prior = states.get(item["path"], {})
            stamp = path.stat() if path.is_file() else None
            unchanged = (not verify_only and stamp and stamp.st_size == item["size"] == prior.get("size")
                         and stamp.st_mtime_ns == prior.get("mtime_ns")
                         and prior.get("sha256") == item["sha256"])
            if not unchanged:
                pending_items.append(item)
        if not verify_only and pending_items:
            check_disk_space(root, pending_items)
        for index, item in enumerate(items, 1):
            path = resource_path(root, item["path"])
            prior = states.get(item["path"], {})
            stamp = path.stat() if path.is_file() else None
            unchanged = (not verify_only and stamp and stamp.st_size == item["size"] == prior.get("size")
                         and stamp.st_mtime_ns == prior.get("mtime_ns")
                         and prior.get("sha256") == item["sha256"])
            if not unchanged:
                if verify_only and not verified(path, item):
                    raise RuntimeError("运行资源尚未准备完整。")
                if not verify_only:
                    if not announced:
                        print("首次使用正在准备运行资源，完成后即可离线使用。中断后可重新双击继续。", flush=True)
                        announced = True
                    last_report = [0.0]
                    started = [time.monotonic(), None]

                    def progress(current, total):
                        now = time.monotonic()
                        if started[1] is None or current < started[1]:
                            started[0], started[1] = now, current
                        if now - last_report[0] >= 2 or current == total:
                            elapsed = now - started[0]
                            speed = (current - started[1]) / elapsed if elapsed > 0.2 else 0.0
                            rate = f" · {speed / 1048576:.1f} MB/s" if speed >= 10240 else ""
                            print(
                                f"运行资源 {index}/{len(items)} · {current / total:.0%} "
                                f"({format_size(current)} / {format_size(total)}{rate})",
                                flush=True,
                            )
                            last_report[0] = now

                    def status(message):
                        print(f"运行资源 {index}/{len(items)} · {message}", flush=True)

                    install_resource(root, item, progress, status)
            stamp = path.stat()
            ready[item["path"]] = {"size": stamp.st_size, "mtime_ns": stamp.st_mtime_ns,
                                   "sha256": item["sha256"]}
        temporary = receipt_file.with_suffix(".tmp")
        temporary.write_text(json.dumps({"manifest_sha256": manifest_hash, "files": ready}), "utf8")
        temporary.replace(receipt_file)
    if announced:
        print("运行资源已准备完成，正在打开工作台。", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    try:
        prepare(verify_only=args.verify_only)
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), flush=True)
        raise SystemExit(1)
