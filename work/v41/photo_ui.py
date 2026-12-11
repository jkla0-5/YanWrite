"""Add photo recognition to the existing editor in the generated workbench."""

from pathlib import Path


def workbench_html(html: bytes) -> bytes:
    start = b"function Gi({onConfirm:e}){"
    end = b"function Ba(e){"
    if html.count(start) != 1 or html.count(end) != 1:
        raise ValueError("Unsupported workbench photo dialog markup")
    before, existing = html.split(start, 1)
    if end not in existing:
        raise ValueError("Unsupported workbench photo dialog placement")
    _, after = existing.split(end, 1)
    source = Path(__file__).with_name("photo_ui.js").read_bytes()
    if b"</script" in source.lower():
        raise ValueError("Invalid inline workbench photo script")
    return before + b"\n" + source + b"\n" + end + after
