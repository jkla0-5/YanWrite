"""Local page transcription. Images and OCR output stay in memory."""
from io import BytesIO
from pathlib import Path
from threading import Lock

from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError


MAX_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 24_000_000
FORMATS = {"JPEG", "PNG", "WEBP"}


class InvalidPage(ValueError):
    pass


class ReaderUnavailable(RuntimeError):
    pass


def overlap(box1, box2):
    def bounds(box):
        xs, ys = zip(*box)
        return min(xs), min(ys), max(xs), max(ys)
    l1, t1, r1, b1 = bounds(box1)
    l2, t2, r2, b2 = bounds(box2)
    area = max(0, min(r1, r2) - max(l1, l2)) * max(0, min(b1, b2) - max(t1, t2))
    union = (r1-l1)*(b1-t1) + (r2-l2)*(b2-t2) - area
    return area / union if union else 0.0


def read_printed(engine, page):
    original = engine(page)
    lines = list(original.txts or ())
    weak = [i for i, score in enumerate(original.scores or ()) if score < 0.8]
    if not weak:
        return "\n".join(lines)
    # With dark print on a coloured highlight, the brightest channel retains
    # the dark strokes and suppresses the highlight. Preserve confident lines.
    r, g, b = page.split()
    bright = ImageChops.lighter(r, ImageChops.lighter(g, b))
    if ImageChops.difference(bright, page.convert("L")).getextrema()[1] < 8:
        return "\n".join(lines)
    retry = engine(bright.convert("RGB"))
    if retry.txts:
        for i in weak:
            for box, score, line in zip(retry.boxes, retry.scores, retry.txts):
                if score >= 0.9 and overlap(original.boxes[i], box) >= 0.65:
                    lines[i] = line
                    break
    return "\n".join(lines)


def open_page(data):
    try:
        with Image.open(BytesIO(data)) as original:
            if original.format not in FORMATS:
                raise InvalidPage("请选择 JPEG、PNG 或 WebP 图片。")
            if original.width * original.height > MAX_PIXELS:
                raise InvalidPage("图片超过 2400 万像素，请裁剪后重试。")
            page = ImageOps.exif_transpose(original).convert("RGBA")
            background = Image.new("RGB", page.size, "white")
            background.paste(page, mask=page.getchannel("A"))
            return background
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise InvalidPage("图片损坏或无法打开，请重新选择。") from error


class PageReader:
    def __init__(self, model_dir=None):
        self.model_dir = model_dir
        self.print_engine = None
        self.lock = Lock()

    def load_print_engine(self):
        import rapidocr

        root = self.model_dir or Path(rapidocr.__file__).parent / "models"
        models = {
            "Det": "PP-OCRv6_det_small.onnx",
            "Rec": "PP-OCRv6_rec_small.onnx",
            "Cls": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
        }
        config = {"Global.log_level": "warning", "EngineConfig.onnxruntime.intra_op_num_threads": 3,
                  "EngineConfig.onnxruntime.inter_op_num_threads": 1}
        for part, filename in models.items():
            path = root / filename
            if not path.is_file():
                raise ReaderUnavailable("找不到本机印刷体识别文件 " + filename)
            config[part + ".model_path"] = str(path)
        return rapidocr.RapidOCR(params=config)

    def recognize(self, page, mode):
        # Blank pages should never seed the writing box with a model's guess.
        if max(b - a for a, b in page.getextrema()) < 5:
            raise InvalidPage("页面空白。请裁剪到有文字的位置。")
        if mode not in {"handwriting", "print"}:
            raise InvalidPage("请选择手写或印刷体识别。")
        with self.lock:
            if mode == "handwriting":
                try:
                    from handwriting import HandwritingError, recognize_handwriting
                except ImportError as error:
                    raise ReaderUnavailable("本机手写识别组件缺失。") from error
                try:
                    text = recognize_handwriting(page)
                except HandwritingError as error:
                    raise ReaderUnavailable(str(error)) from error
                engine = "本机 Qwen 手写转录"
            else:
                try:
                    if self.print_engine is None:
                        self.print_engine = self.load_print_engine()
                    text = read_printed(self.print_engine, page)
                except ReaderUnavailable:
                    raise
                except Exception as error:
                    raise ReaderUnavailable("本机印刷体识别启动或读取失败，请检查 RapidOCR 和模型文件。") from error
                engine = "本机 RapidOCR 印刷体"
        if not text or not text.strip():
            raise InvalidPage("没有识别出文字。请检查方向并裁剪到正文。")
        return {"text": text.strip(), "engine": engine, "mode": mode}
