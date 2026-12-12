"""Offline OCR. Orientation is chosen by word confidence, never by a supplier name."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field

import pytesseract
from PIL import Image, ImageFilter, ImageOps

from ingester.schema import Refuse

import pymupdf


@dataclass
class Word:
    text: str
    conf: float
    left: int
    top: int
    width: int
    height: int


@dataclass
class Page:
    text: str
    words: list[Word] = field(default_factory=list)
    image: Image.Image | None = None
    mean_conf: float = 0.0


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def _require() -> None:
    if not tesseract_available():
        raise Refuse("tesseract is not available")


def _mean(words: list[Word]) -> float:
    scored = [word.conf for word in words if word.conf >= 0 and word.text.strip()]
    if not scored:
        return 0.0
    return sum(scored) / len(scored)


def _read(image: Image.Image, psm: int) -> tuple[str, list[Word]]:
    data = pytesseract.image_to_data(
        image, output_type=pytesseract.Output.DICT, config=f"--psm {psm}"
    )
    words: list[Word] = []
    parts: list[str] = []
    last_line = None
    for i, raw in enumerate(data["text"]):
        text = (raw or "").strip()
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1
        if not text:
            continue
        word = Word(text, conf, int(data["left"][i]), int(data["top"][i]), int(data["width"][i]), int(data["height"][i]))
        words.append(word)
        line_id = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if last_line is None or line_id == last_line:
            parts.append(text)
        else:
            parts.append("\n" + text)
        last_line = line_id
    return " ".join(parts).replace(" \n ", "\n"), words


def preprocess(image: Image.Image, scale: int = 2) -> Image.Image:
    gray = ImageOps.grayscale(image)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = deskew(gray)
    if scale > 1:
        gray = gray.resize((gray.width * scale, gray.height * scale), Image.Resampling.LANCZOS)
    return gray.filter(ImageFilter.SHARPEN)


def deskew(image: Image.Image) -> Image.Image:
    probe = image
    if max(image.size) > 900:
        ratio = 900 / max(image.size)
        probe = image.resize((max(1, int(image.width * ratio)), max(1, int(image.height * ratio))))

    def score(im: Image.Image) -> float:
        small = im.resize((max(1, im.width // 3), max(1, im.height // 3)))
        raw = small.tobytes()
        width, height = small.size
        total = 0.0
        prev = 0
        for y in range(height):
            ink = sum(1 for value in raw[y * width:(y + 1) * width] if value < 140)
            total += (ink - prev) ** 2
            prev = ink
        return total

    best_angle, best = 0, score(probe)
    for angle in range(-4, 5):
        if angle == 0:
            continue
        tilted = probe.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
        got = score(tilted)
        if got > best:
            best, best_angle = got, angle
    if best_angle == 0:
        return image
    return image.rotate(best_angle, resample=Image.Resampling.BICUBIC, fillcolor=255, expand=True)


def _quick(image: Image.Image) -> float:
    longest = max(image.size)
    if longest > 1400:
        ratio = 1400 / longest
        image = image.resize((max(1, int(image.width * ratio)), max(1, int(image.height * ratio))))
    prepared = ImageOps.autocontrast(ImageOps.grayscale(image))
    _text, words = _read(prepared, 6)
    return _mean(words)


def orient(image: Image.Image) -> Image.Image:
    scores = []
    for turns in range(4):
        rotated = image.rotate(-90 * turns, expand=True) if turns else image
        scores.append((_quick(rotated), turns, rotated))
    scores.sort(key=lambda item: item[0], reverse=True)
    best, second = scores[0], scores[1]
    if best[0] < 45:
        raise Refuse("unreadable page")
    if best[0] - second[0] < 12 and not (best[0] >= 75 and second[0] < 55):
        raise Refuse("ambiguous page orientation")
    return best[2]


def ocr_pil(image: Image.Image, scale: int = 2) -> Page:
    _require()
    upright = orient(image.convert("RGB"))
    prepared = preprocess(upright, scale=scale)
    text, words = _read(prepared, 6)
    page = Page(text=text, words=words, image=prepared, mean_conf=_mean(words))
    if page.mean_conf < 40 or len(page.words) < 8:
        raise Refuse("unreadable page")
    return page


def ocr_path(path: str) -> list[Page]:
    suffix = path.lower().rsplit(".", 1)[-1]
    if suffix == "pdf":
        try:
            doc = pymupdf.open(path)
        except Exception as exc:
            raise Refuse("unreadable pdf") from exc
        if doc.page_count == 0:
            raise Refuse("empty pdf")
        pages: list[Page] = []
        for page in doc:
            text = page.get_text("text").strip()
            if len(text) >= 40:
                pages.append(Page(text=text, words=[], image=None, mean_conf=100.0))
                continue
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            pages.append(ocr_pil(image, scale=2))
        return pages
    try:
        image = Image.open(path)
        image.load()
    except Exception as exc:
        raise Refuse("unreadable image") from exc
    return [ocr_pil(image, scale=2)]


def reread_crop(image: Image.Image, box: tuple[int, int, int, int]) -> str | None:
    """Re-OCR one cell. Accept only a high-confidence A, E, or R."""
    left, top, right, bottom = box
    pad = 6
    crop = image.crop((
        max(0, left - pad),
        max(0, top - pad),
        min(image.width, right + pad),
        min(image.height, bottom + pad),
    ))
    if crop.width < 2 or crop.height < 2:
        return None
    best: tuple[float, str] | None = None
    for threshold in (None, 120, 150, 180):
        sample = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.LANCZOS)
        sample = ImageOps.autocontrast(sample)
        if threshold is not None:
            sample = sample.point(lambda value, t=threshold: 255 if value > t else 0)
        for psm in (10, 8, 7):
            _text, words = _read(sample, psm)
            for word in words:
                token = word.text.strip().upper().strip(".,;:|")
                if token in {"A", "E", "R"} and word.conf >= 65:
                    if best is None or word.conf > best[0]:
                        best = (word.conf, token)
    return None if best is None else best[1]
