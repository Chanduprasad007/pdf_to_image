from pathlib import Path
from datetime import datetime
from collections import Counter
import gc
import os
import re
import zipfile
import time
import tempfile
import shutil

import pymupdf as fitz
import streamlit as st

# Keep each Tesseract subprocess small enough for Streamlit Community Cloud.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

GOOGLE_DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"
GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
DRIVE_ROOT_FOLDER_ID = "1R_fjJmLYUqLPsphGIy1saPo9vP9o7Cp4"
DRIVE_ROOT_FOLDER_URL = (
    "https://drive.google.com/drive/folders/"
    f"{DRIVE_ROOT_FOLDER_ID}"
)
APP_STATE_VERSION = 3

st.set_page_config(
    page_title="PDF Page Exporter",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
        :root {
            --app-bg: oklch(0.955 0.026 243);
            --glass: oklch(1 0 0 / 0.58);
            --glass-rim: oklch(1 0 0 / 0.92);
            --surface: oklch(0.991 0.009 237);
            --surface-subtle: oklch(0.951 0.028 241);
            --ink: oklch(0.245 0.051 251);
            --muted: oklch(0.415 0.052 249);
            --line: oklch(0.85 0.041 242);
            --line-strong: oklch(0.68 0.06 246);
            --primary: oklch(0.45 0.14 251);
            --primary-hover: oklch(0.39 0.13 252);
            --accent: oklch(0.49 0.15 251);
            --focus: var(--accent);
            --radius-sm: 0.65rem;
            --radius-md: 1.15rem;
            --shadow-sm: 0 0.45rem 1.5rem oklch(0.43 0.08 251 / 0.09),
                         inset 0 1px 0 var(--glass-rim);
        }

        html { color-scheme: light; }
        .stApp {
            background:
                radial-gradient(ellipse 50rem 34rem at 8% -5%, oklch(0.85 0.09 231), transparent),
                radial-gradient(ellipse 39rem 45rem at 100% 33rem, oklch(0.87 0.075 248), transparent),
                linear-gradient(150deg, var(--app-bg), oklch(0.985 0.013 228));
            color: var(--ink);
        }
        .block-container {
            max-width: 1080px;
            padding-top: 3rem;
            padding-bottom: 5rem;
        }
        header[data-testid="stHeader"] { background: transparent; }

        .app-hero {
            display: flex;
            align-items: center;
            gap: 1.15rem;
            padding: 1.65rem 1.8rem;
            border: 1px solid var(--glass-rim);
            border-radius: calc(var(--radius-md) + 0.35rem);
            background: linear-gradient(115deg, oklch(1 0 0 / 0.83), var(--glass));
            box-shadow: 0 1rem 3rem oklch(0.43 0.08 251 / 0.14), inset 0 1px var(--glass-rim);
            -webkit-backdrop-filter: blur(16px);
            backdrop-filter: blur(16px);
        }
        .app-mark {
            display: grid;
            place-items: center;
            width: 3.5rem;
            height: 3.5rem;
            flex: 0 0 auto;
            border-radius: var(--radius-md);
            border: 1px solid var(--glass-rim);
            background: linear-gradient(145deg, var(--surface), oklch(0.86 0.07 237));
            color: var(--primary);
            font-size: 0.72rem;
            font-weight: 750;
            letter-spacing: 0.04em;
            box-shadow: var(--shadow-sm);
        }
        .app-hero-copy { flex: 1; min-width: 0; }
        .app-hero h1 {
            margin: 0 0 0.25rem;
            color: var(--ink);
            font-size: 2.35rem;
            line-height: 1.15;
            letter-spacing: -0.025em;
            text-wrap: balance;
        }
        .app-hero p {
            max-width: 68ch;
            margin: 0;
            color: var(--muted);
            font-size: 1rem;
            line-height: 1.55;
            text-wrap: pretty;
        }
        .workflow-note {
            display: flex;
            flex-wrap: wrap;
            gap: 0.55rem 1.2rem;
            margin: 1rem 0 1.4rem;
            color: var(--muted);
            font-size: 0.875rem;
        }
        .workflow-note span {
            display: inline-flex;
            align-items: center;
            gap: 0.45rem;
            min-height: 2.15rem;
            white-space: nowrap;
        }
        .workflow-note strong {
            display: grid;
            place-items: center;
            width: 1.45rem;
            height: 1.45rem;
            border-radius: 999px;
            background: var(--glass);
            color: var(--primary);
            box-shadow: 0 0 0 1px var(--line);
            font-size: 0.75rem;
        }
        .conversion-note {
            margin: 0.25rem 0;
            color: var(--muted);
            font-size: 0.9rem;
            line-height: 1.55;
        }
        .conversion-note strong { color: var(--ink); }

        h2, h3 { color: var(--ink); letter-spacing: -0.015em; }
        [data-testid="stFileUploaderDropzone"] {
            min-height: 8rem;
            border: 1.5px dashed var(--line-strong) !important;
            border-radius: var(--radius-md);
            background: var(--surface) !important;
            color: var(--ink) !important;
            box-shadow: var(--shadow-sm);
            transition: border-color 180ms ease-out, background 180ms ease-out,
                        box-shadow 180ms ease-out;
        }
        [data-testid="stFileUploaderDropzone"]:is(:hover, :focus-within) {
            border-color: var(--primary) !important;
            background: var(--surface-subtle) !important;
            box-shadow: 0 0 0 3px oklch(0.55 0.14 244 / 0.15);
        }
        [data-testid="stFileUploaderDropzone"] button {
            border-color: var(--primary) !important;
            background: var(--primary) !important;
            color: oklch(1 0 0) !important;
            font-weight: 650;
        }
        [data-testid="stFileUploaderDropzone"] button:hover {
            border-color: var(--primary-hover) !important;
            background: var(--primary-hover) !important;
        }
        [data-testid="stFileUploaderDropzone"] button p,
        [data-testid="stFileUploaderDropzone"] button span {
            color: oklch(1 0 0) !important;
        }
        [data-testid="stFileUploaderDropzone"] button svg {
            fill: oklch(1 0 0) !important;
            color: oklch(1 0 0) !important;
        }
        [data-testid="stFileUploaderDropzone"] small {
            color: var(--muted) !important;
        }
        div[data-testid="stFileUploaderFile"] {
            border-radius: var(--radius-sm);
            background: var(--surface) !important;
            color: var(--ink) !important;
        }
        div[data-testid="stSlider"] label,
        div[data-testid="stSlider"] p {
            color: var(--ink) !important;
        }

        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"]) button[kind="primary"]:enabled,
        [data-testid="stDownloadButton"] > button:enabled {
            min-height: 2.8rem;
            border: 1px solid var(--primary);
            border-radius: var(--radius-sm);
            background: var(--primary);
            color: oklch(1 0 0);
            font-weight: 650;
            transition: background 180ms ease-out, border-color 180ms ease-out,
                        transform 180ms ease-out;
        }
        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"]) button[kind="primary"]:enabled:hover,
        [data-testid="stDownloadButton"] > button:enabled:hover {
            border-color: var(--primary-hover);
            background: var(--primary-hover);
            color: oklch(1 0 0);
            transform: translateY(-1px);
        }
        .stApp button:focus-visible {
            outline: 2px solid var(--focus);
            outline-offset: 3px;
        }
        div[data-testid="stButton"] > button:disabled {
            border-color: var(--line);
            background: var(--surface-subtle);
            color: var(--muted);
        }
        div[data-testid="stButton"] > button:not([kind="primary"]),
        div[data-testid="stPopover"] > button {
            min-height: 2.8rem;
            border-color: var(--line-strong);
            border-radius: var(--radius-sm);
            background: var(--surface);
            color: var(--ink);
            transition: border-color 180ms ease-out, background 180ms ease-out,
                        transform 180ms ease-out;
        }
        div[data-testid="stButton"] > button:not([kind="primary"]):enabled:hover,
        div[data-testid="stPopover"] > button:enabled:hover {
            border-color: var(--primary);
            background: var(--surface-subtle);
            color: var(--primary);
            transform: translateY(-1px);
        }
        div[data-baseweb="select"] > div,
        div[data-testid="stTextInput"] input {
            border-radius: var(--radius-sm);
            border-color: var(--line-strong);
            background: var(--surface);
        }
        div[data-baseweb="select"] > div:focus-within,
        div[data-testid="stTextInput"] input:focus {
            border-color: var(--focus);
            box-shadow: 0 0 0 3px oklch(0.58 0.13 235 / 0.16);
        }

        :is(.st-key-upload_panel, .st-key-drive_panel, [class*="st-key-report_card_"]) {
            border-color: var(--glass-rim) !important;
            border-radius: var(--radius-md) !important;
            background: var(--glass);
            box-shadow: var(--shadow-sm);
        }
        .st-key-upload_panel {
            padding: 1.35rem;
            border: 1px solid var(--glass-rim);
            -webkit-backdrop-filter: blur(12px);
            backdrop-filter: blur(12px);
        }
        div[data-testid="stAlert"] { border-radius: var(--radius-sm); }
        [data-testid="stExpander"] details {
            border-color: var(--line);
            border-radius: var(--radius-sm);
            background: var(--glass);
        }
        div[data-testid="stImage"] img { border-radius: 0.55rem; }
        div[data-testid="stText"] { overflow-wrap: anywhere; }

        @media (max-width: 640px) {
            .block-container { padding-top: 2rem; }
            .app-hero { gap: 0.8rem; padding: 1rem; align-items: flex-start; }
            .app-hero h1 { font-size: 1.65rem; }
            .app-mark { width: 2.8rem; height: 2.8rem; }
            .workflow-note { display: grid; }
            .workflow-note span { white-space: normal; }
            .st-key-upload_panel { padding: 0.85rem; }
        }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after {
                scroll-behavior: auto !important;
                transition-duration: 0.01ms !important;
            }
        }
    </style>
    """,
    unsafe_allow_html=True,
)


def safe_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|]+', '_', name)
    name = re.sub(r'\s+', ' ', name).strip()
    return name[:120] if name else 'page'


def safe_pdf_name(original_name: str) -> str:
    """Preserve the uploaded PDF name while keeping it filesystem-safe."""
    stem = safe_name(Path(original_name).stem)[:112]
    return f"{stem}.pdf"


def cleanup_batch_temp_dir(path_value: str | None):
    """Remove only a temp directory created by this app."""
    if not path_value:
        return
    path = Path(path_value).resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    if path.parent == temp_root and path.name.startswith("pdf_export_"):
        shutil.rmtree(path, ignore_errors=True)


def text_lines(page: fitz.Page, clip=None):
    """Extract positioned text without copying embedded images."""
    data = page.get_text("dict", clip=clip, flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            spans = [span for span in line["spans"] if span["text"].strip()]
            if spans:
                yield (line["bbox"], max(span["size"] for span in spans),
                       "".join(span["text"] for span in spans).strip())


def get_page_title(page: fitz.Page) -> str:
    rect = page.rect
    clip = fitz.Rect(0, 0, rect.width, rect.height * 0.44)
    lines = [(box, size, value) for box, size, value in text_lines(page, clip)
             if re.search(r"[A-Za-z]", value)]
    if not lines:
        return ""
    largest = max(size for _, size, _ in lines)
    _, _, title = min((line for line in lines if line[1] >= largest * 0.94),
                        key=lambda line: (line[0][1], line[0][0]))
    return title


LEGAL_ENTITY_SUFFIX = (
    r"(?:Private\s+(?:Limited|Ltd\.?)|Pvt\.?\s+Ltd\.?|"
    r"Limited|Ltd\.?|LLP|L\.L\.P\.?)"
)

MANAGER_LABEL = r"(?:research\s+analyst|investment\s+advis[eo]r)"
MANAGER_PROSE = r"(?:builds|provides|offers|manages|creates|is|speciali[sz]es)"
METADATA_LABEL = r"(?:SEBI(?:\s+Registered|\s+Registration)?|Experience|Holdings|Volatility|Rebalance|CAGR|Senior\s+Director)"


def trim_identity(value: str, manager: bool = False) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    labels = METADATA_LABEL if manager else r"(?:SEBI\s+Registered|About\s+(?:smallcase|Manager)|\d+Y\s+CAGR)"
    value = re.split(rf"\s*[|•]\s*|\s+(?={labels}\b)", value,
                     maxsplit=1, flags=re.IGNORECASE)[0].strip(" ,;:|")
    if not manager:
        return value
    value = re.split(rf"\s+{MANAGER_PROSE}\s+", value, maxsplit=1, flags=re.IGNORECASE)[0]
    value = re.sub(r"\s+(?:Private\s+(?:Limited|Ltd\.?)|Pvt\.?\s+(?:Limited|Ltd\.?))$",
                   "", value.strip(), flags=re.IGNORECASE)
    if (not re.search(r"[A-Za-z]", value) or len(value.split()) > 9
            or re.match(rf"^(?:{METADATA_LABEL}|{MANAGER_LABEL}|about|by|based|registered)\b", value, re.I)
            or re.search(r"\bIN[AHM]\d{6,}\b", value, re.I)):
        return ""
    return value.strip(" ,;:|")

OUTPUT_WIDTHS = {
    1.0: 900,
    1.5: 1200,
    2.0: 1500,
}


def extract_legal_entity_name(text: str) -> str:
    """Extract a company name ending in a common Indian legal suffix."""
    normalized = re.sub(r"\s+", " ", text).strip()
    normalized = re.sub(r"^[^A-Za-z0-9]+", "", normalized)
    normalized = re.sub(
        r"^(?:portfolio\s+manager|manager|managed\s+by)\s*[:\-]\s*",
        "",
        normalized,
        flags=re.IGNORECASE,
    )
    match = re.match(
        rf"^([A-Z][A-Za-z0-9&'().,\-]*(?:\s+[A-Za-z0-9&'().,\-]+){{0,10}}?"
        rf"\s+{LEGAL_ENTITY_SUFFIX})(?=\s|,|$)",
        normalized,
        re.IGNORECASE,
    )
    if not match:
        return ""
    manager_name = match.group(1).strip().rstrip(".,")
    manager_name = re.sub(
        r"\s+(?:Private\s+(?:Limited|Ltd\.?)|Pvt\.?\s+Ltd\.?)$",
        "",
        manager_name,
        flags=re.IGNORECASE,
    )
    return trim_identity(manager_name.strip().rstrip(".,"), manager=True)


def get_lower_right_legal_manager(page: fitz.Page) -> str:
    """Find the legal manager name beneath the SEBI area in the new layout."""
    width = page.rect.width
    height = page.rect.height
    candidate_blocks = []

    for block in page.get_text("blocks", sort=True):
        x0, y0, _x1, _y1, text = block[:5]
        if x0 < width * 0.38 or y0 < height * 0.78 or y0 > height * 0.94:
            continue
        candidate_blocks.append((y0, text))

    return extract_manager_from_ocr_text("\n".join(
        text for _, text in sorted(candidate_blocks)
    ))


def get_upper_left_title(page: fitz.Page) -> str:
    """Read the prominent multi-line smallcase title in the new left panel."""
    width = page.rect.width
    height = page.rect.height
    clip = fitz.Rect(0, height * 0.12, width * 0.36, height * 0.39)
    return join_heading_lines([
        (box[1], box[3], size, value)
        for box, size, value in text_lines(page, clip)
        if size >= 12 and re.search(r"[A-Za-z]", value)
    ])


def join_heading_lines(lines: list[tuple[float, float, float, str]]) -> str:
    """Join adjacent heading lines of similar size, stopping at body copy."""
    if not lines:
        return ""
    lines = sorted(lines)
    largest = max(line[2] for line in lines)
    start = next(index for index, line in enumerate(lines) if line[2] >= largest * 0.9)
    heading = [lines[start]]
    for line in lines[start + 1:]:
        if line[0] - heading[-1][1] > largest * 0.7 or line[2] < largest * 0.80:
            break
        heading.append(line)
    return trim_identity(" ".join(line[3] for line in heading))


def pixmap_to_pil_image(pix):
    """Convert a small OCR pixmap to a Pillow image."""
    from PIL import Image

    mode = "RGBA" if pix.alpha else "RGB"
    return Image.frombytes(mode, (pix.width, pix.height), pix.samples)


def render_ocr_crop(page: fitz.Page, clip: fitz.Rect, target_width: int = 950):
    """Render only a small page region at an OCR-friendly resolution."""
    scale = max(0.5, min(3.0, target_width / max(clip.width, 1)))
    pix = page.get_pixmap(
        matrix=fitz.Matrix(scale, scale),
        clip=clip,
        alpha=False,
    )
    try:
        return pixmap_to_pil_image(pix)
    finally:
        del pix


def get_ocr_region(
    page: fitz.Page,
    relative_box: tuple[float, float, float, float],
    target_width: int,
):
    """Render only the text band needed for OCR and enhance its contrast."""
    from PIL import ImageOps

    width = page.rect.width
    height = page.rect.height
    left, top, right, bottom = relative_box
    crop = render_ocr_crop(
        page,
        fitz.Rect(
            width * left,
            height * top,
            width * right,
            height * bottom,
        ),
        target_width=target_width,
    )

    enhanced = ImageOps.autocontrast(ImageOps.grayscale(crop), cutoff=1)
    crop.close()
    bordered = ImageOps.expand(enhanced, border=24, fill="white")
    enhanced.close()
    return bordered


def ensure_ocr_available():
    """Fail clearly when Streamlit did not install the OCR dependencies."""
    try:
        import pytesseract

        pytesseract.get_tesseract_version()
    except Exception as exc:
        raise RuntimeError(
            "This PDF contains image-only pages, but OCR is unavailable. "
            "Commit both requirements.txt and packages.txt to the repository "
            "root, then reboot the Streamlit app."
        ) from exc


def get_ocr_title(page: fitz.Page, region=(0.02, 0.12, 0.36, 0.35)) -> str:
    """OCR the heading region and join contiguous lines of similar size."""
    import pytesseract
    from pytesseract import Output

    image = get_ocr_region(
        page,
        region,
        target_width=900,
    )
    try:
        data = pytesseract.image_to_data(
            image,
            config="--oem 1 --psm 6",
            output_type=Output.DICT,
            timeout=15,
        )
    finally:
        image.close()

    grouped_lines = {}
    for index, word in enumerate(data.get("text", [])):
        word = word.strip()
        try:
            confidence = float(data["conf"][index])
        except (TypeError, ValueError):
            confidence = -1
        if not word or confidence < 20:
            continue
        key = (
            data["block_num"][index],
            data["par_num"][index],
            data["line_num"][index],
        )
        grouped_lines.setdefault(key, []).append({
            "text": word,
            "top": data["top"][index],
            "height": data["height"][index],
        })

    lines = []
    for words in grouped_lines.values():
        lines.append({
            "text": " ".join(word["text"] for word in words),
            "top": min(word["top"] for word in words),
            "height": max(word["height"] for word in words),
        })
    return join_heading_lines([
        (line["top"], line["top"] + line["height"], line["height"], line["text"])
        for line in lines
    ])


def extract_manager_from_ocr_text(text: str) -> str:
    """Extract a legal entity or company name from the manager description."""
    def company_before_description(value: str) -> str:
        value = re.sub(r"\s+", " ", value).strip()
        value = re.sub(r"^[^A-Za-z0-9]+", "", value)
        match = re.match(
            r"^([A-Z][A-Za-z0-9&'().,\-]*(?:\s+[A-Za-z0-9&'().,\-]+){0,7}?)"
            rf"\s+{MANAGER_PROSE}\b",
            value,
            re.IGNORECASE,
        )
        return trim_identity(match.group(1), manager=True) if match else ""

    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        manager = extract_legal_entity_name(line)
        if manager:
            return manager
        manager = company_before_description(line)
        if manager:
            return manager

    # Try adjacent lines when a legal suffix or opening verb wraps.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for first, second in zip(lines, lines[1:]):
        if re.match(rf"^(?:{LEGAL_ENTITY_SUFFIX}|{MANAGER_PROSE})\b", second, re.I):
            combined = f"{first} {second}"
            manager = extract_legal_entity_name(combined) or company_before_description(combined)
            if manager:
                return manager
    return ""


def get_ocr_manager(page: fitz.Page) -> str:
    """OCR the manager/company description beneath the lower-right SEBI area."""
    import pytesseract

    image = get_ocr_region(
        page,
        (0.40, 0.80, 0.97, 0.93),
        target_width=1300,
    )
    try:
        text = pytesseract.image_to_string(
            image,
            config="--oem 1 --psm 6",
            timeout=15,
        )
    finally:
        image.close()
    return extract_manager_from_ocr_text(text)


def get_ocr_page_identity(page: fitz.Page) -> tuple[str, str]:
    """Return OCR title and manager, degrading safely if OCR is unavailable."""
    try:
        title = get_ocr_title(page)
        if not title:
            title = get_ocr_title(page, (0.20, 0.01, 0.96, 0.13))
    except Exception:
        title = ""
    try:
        manager = get_ocr_manager(page)
    except Exception:
        manager = ""
    return title, manager


def get_manager_name(page: fitz.Page) -> str:
    """Return the value next to or below a supported manager label."""
    lines = sorted(text_lines(page), key=lambda line: (line[0][1], line[0][0]))
    for box, size, line in lines:
        match = re.match(
            rf'^{MANAGER_LABEL}\b\s*[:\-]?\s*(.*)$',
            line,
            re.IGNORECASE,
        )
        if not match:
            continue

        # Some PDFs place the value on the same line as the label.
        inline_value = trim_identity(match.group(1), manager=True)
        if inline_value:
            return inline_value

        nearby = [
            (other_box, value) for other_box, _, value in lines
            if 0 < other_box[1] - box[1] <= size * 2.7
            and abs(other_box[0] - box[0]) <= size * 1.7
        ]
        if nearby:
            return trim_identity(nearby[0][1], manager=True)

    return ""


def unique_png_name(stem: str, used_names: set[str]) -> str:
    candidate = f"{stem}.png"
    number = 2
    while candidate.casefold() in used_names:
        candidate = f"{stem} ({number}).png"
        number += 1
    return candidate


def naming_flags(item: dict, stem_counts: Counter) -> list[str]:
    if item.get("name_reviewed"):
        return []
    title = item.get("detected_title", item.get("title", ""))
    reasons = list(item.get("naming_reasons", ()))
    if re.fullmatch(r"page\s+\d+", title, re.I):
        reasons.append("Generic page name")
    if stem_counts[item.get("base_name", item["filename"]).casefold()] > 1:
        reasons.append("Duplicate suggestion")
    return reasons


def convert_pdf_bytes(
    pdf_bytes: bytes,
    original_name: str,
    output_dir: Path,
    zoom: float = 2.0,
    progress_callback=None,
):
    """Render every page to temporary disk to keep Streamlit memory bounded."""
    results = []
    used_filenames = set()
    pdf_stem = safe_name(Path(original_name).stem)
    output_dir.mkdir(parents=True, exist_ok=True)
    thumbnail_dir = output_dir / "thumbnails"
    thumbnail_dir.mkdir(parents=True, exist_ok=True)
    source_pdf_path = output_dir / safe_pdf_name(original_name)
    pdf_bytes.seek(0)
    with source_pdf_path.open("wb") as source_pdf:
        shutil.copyfileobj(pdf_bytes, source_pdf, length=1024 * 1024)
    doc = fitz.open(str(source_pdf_path))
    try:
        total_pages = len(doc)
        ocr_available = None
        for i, page in enumerate(doc, start=1):
            page_text = page.get_text("text", sort=True).strip()
            reasons = []
            portfolio = bool(re.search(rf"{MANAGER_LABEL}|SEBI\s+Registered|Holdings?\s+Distribution", page_text, re.I))
            if len(page_text) < 20:
                if ocr_available is None:
                    try:
                        ensure_ocr_available()
                        ocr_available = True
                    except RuntimeError:
                        ocr_available = False
                title_raw, manager_raw = get_ocr_page_identity(page) if ocr_available else ("", "")
                reasons.append("OCR name — check against the page" if ocr_available else "OCR unavailable")
            else:
                sidebar_layout = portfolio and bool(re.search(r"Subscription\s+Plan", page_text, re.I))
                title_raw = get_upper_left_title(page) if sidebar_layout else get_page_title(page)
                manager_raw = get_lower_right_legal_manager(page) if sidebar_layout else get_manager_name(page)
                if sidebar_layout and not title_raw:
                    reasons.append("Smallcase heading not found")
            title_raw = trim_identity(title_raw or get_page_title(page)) or f"Page {i:03d}"
            if not re.search(r"[A-Za-z]", title_raw):
                title_raw = f"Page {i:03d}"
            manager_raw = trim_identity(manager_raw, manager=True)
            if portfolio and not manager_raw:
                reasons.append("Manager missing")
            if len(title_raw.split()) > 9 or len(title_raw) > 72 or re.search(r"\d+(?:\.\d+)?%|[.!?]\s", title_raw):
                reasons.append("Title may include extra text")
            display_name = (
                f"{title_raw} by {manager_raw}" if manager_raw else title_raw
            )
            title = safe_name(display_name)
            filename = unique_png_name(title, used_filenames)
            used_filenames.add(filename.casefold())

            target_width = OUTPUT_WIDTHS.get(zoom, 900)
            render_scale = target_width / max(page.rect.width, 1)
            pix = page.get_pixmap(
                matrix=fitz.Matrix(render_scale, render_scale),
                alpha=False,
            )
            image_path = output_dir / filename
            pix.save(str(image_path))
            del pix
            thumbnail_scale = 280 / max(page.rect.width, 1)
            thumbnail_pix = page.get_pixmap(
                matrix=fitz.Matrix(thumbnail_scale, thumbnail_scale),
                alpha=False,
            )
            thumbnail_path = thumbnail_dir / filename
            thumbnail_pix.save(str(thumbnail_path))
            del thumbnail_pix
            results.append({
                "page": i,
                "title": title,
                "detected_title": title_raw,
                "detected_manager": manager_raw,
                "base_name": f"{title}.png",
                "naming_reasons": reasons,
                "folder": pdf_stem,
                "filename": filename,
                "image_path": str(image_path),
                "thumbnail_path": str(thumbnail_path),
            })
            if progress_callback is not None:
                progress_callback(i, total_pages)
            # Periodically reclaim cyclic buffers without slowing every page.
            if i % 4 == 0:
                gc.collect()
    finally:
        doc.close()

    return total_pages, results, str(source_pdf_path)


def format_file_size(size_bytes: int) -> str:
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def output_zip_name(original_name: str) -> str:
    return f"{safe_name(Path(original_name).stem)}_images.zip"


def build_output_zip(output: dict, results: list[dict]) -> str:
    """Build or reuse a ZIP containing the source PDF and selected pages."""
    signature = "pdf+|" + "|".join(
        f"{item['page']}:{item['filename']}" for item in results
    )
    zip_path = Path(output["working_dir"]) / "selected_images.zip"
    if output.get("zip_signature") == signature and zip_path.exists():
        return str(zip_path)

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as archive:
        package_folder = safe_name(Path(output["original_name"]).stem)
        archive.write(
            output["source_pdf_path"],
            f"{package_folder}/{safe_pdf_name(output['original_name'])}",
        )
        for item in results:
            archive.write(
                item["image_path"],
                f"{package_folder}/{item['filename']}",
            )
    output["zip_signature"] = signature
    return str(zip_path)


def page_selection_key(output: dict, output_index: int, page: int) -> str:
    batch_id = output.get("batch_id", "current")
    return f"keep_page_{batch_id}_{output_index}_{page}"


def save_page_name(output: dict, item: dict, title: str, manager: str):
    """Apply the reviewed title and manager to all exports."""
    requested = safe_name(f"{title} by {manager}" if manager else title)
    existing_names = {
        other["filename"].casefold()
        for other in output["results"]
        if other["page"] != item["page"]
    }
    item.update(
        filename=unique_png_name(requested, existing_names),
        title=requested, detected_title=title, detected_manager=manager,
        base_name=f"{requested}.png", name_reviewed=True,
    )
    output["zip_signature"] = None


def selected_output(output: dict, output_index: int) -> dict:
    """Return selected pages without eagerly building a download in memory."""
    if output["error"] is not None:
        return output

    kept_results = [
        item
        for item in output["results"]
        if st.session_state.get(
            page_selection_key(output, output_index, item["page"]),
            True,
        )
    ]
    filtered = dict(output)
    filtered["results"] = kept_results
    filtered["zip_path"] = None
    return filtered


def render_page_review(output: dict, output_index: int):
    """Review filenames in a compact list and open one readable preview."""
    batch_key = f"{output['batch_id']}_{output_index}"
    kept = selected_output(output, output_index)["results"]
    counts = report_name_counts(kept)
    flagged = [item for item in kept if naming_flags(item, counts)]
    show = st.radio(
        "Show pages", ["Needs review", "Kept", "Removed", "All"],
        index=0 if flagged else 1, horizontal=True, key=f"review_filter_{batch_key}",
    )
    kept_numbers = {item["page"] for item in kept}
    choices = {
        "Needs review": flagged,
        "Kept": kept,
        "Removed": [item for item in output["results"] if item["page"] not in kept_numbers],
        "All": output["results"],
    }[show]
    with st.popover("Bulk page actions"):
        if st.button("Restore all pages", key=f"restore_all_{batch_key}"):
            for item in output["results"]:
                st.session_state[page_selection_key(output, output_index, item["page"])] = True
            st.rerun()
        if st.button("Remove all PNGs", key=f"remove_all_{batch_key}"):
            for item in output["results"]:
                st.session_state[page_selection_key(output, output_index, item["page"])] = False
            st.rerun()
    if not choices:
        st.caption("No pages in this view.")
        return

    st.dataframe(
        [{"Page": item["page"], "Filename": item["filename"],
          "Check": ", ".join(naming_flags(item, counts)) if item["page"] in kept_numbers else "Removed"}
         for item in choices],
        hide_index=True, use_container_width=True, height=min(245, 36 * (len(choices) + 1)),
    )
    by_page = {item["page"]: item for item in choices}
    page_number = st.selectbox(
        "Page to preview", list(by_page),
        format_func=lambda number: f"Page {number} · {by_page[number]['filename']}",
        key=f"review_page_{batch_key}_{show}",
    )
    item = by_page[page_number]
    page_key = f"{batch_key}_{page_number}"
    keep_key = page_selection_key(output, output_index, page_number)
    preview_col, fields_col = st.columns([1.35, 1], gap="large")
    with preview_col:
        zoom_preview = st.checkbox("Show full-resolution page", value=True, key=f"zoom_{page_key}")
        st.image(item["image_path"] if zoom_preview else item["thumbnail_path"],
                 caption=f"Page {page_number}", use_container_width=True)
    with fields_col:
        if page_number not in kept_numbers:
            if st.button("Restore PNG", key=f"restore_{page_key}"):
                st.session_state[keep_key] = True
                st.rerun()
            return
        reasons = naming_flags(item, counts)
        if reasons:
            st.caption(" · ".join(reasons))
        st.text(item["filename"])
        with st.form(f"name_editor_{page_key}"):
            title = st.text_input("Smallcase or page title", value=item.get("detected_title", item["title"]))
            manager = st.text_input("Manager name", value=item.get("detected_manager", ""))
            save = st.form_submit_button("Save and mark reviewed", type="primary")
        if save:
            title = re.sub(r"\.png$", "", title.strip(), flags=re.I).strip()
            manager = manager.strip()
            if not title:
                st.error("Enter a page title.")
            else:
                save_page_name(output, item, title, manager)
                st.rerun()
        if st.button("Remove PNG", icon=":material/delete:", key=f"remove_{page_key}"):
            st.session_state[keep_key] = False
            st.rerun()


def report_name_counts(items: list[dict]) -> Counter:
    return Counter(item.get("base_name", item["filename"]).casefold() for item in items)


def create_batch_zip(outputs: list[dict]) -> str:
    """Bundle disk-backed per-PDF ZIPs without loading them into memory."""
    batch_dir = Path(outputs[0]["working_dir"]).parent
    batch_path = batch_dir / "all_pdf_image_zips.zip"
    signature = "|".join(
        f"{output['original_name']}:{output.get('zip_signature', '')}"
        for output in outputs
    )
    cache_key = f"batch_zip_signature_{outputs[0].get('batch_id', 'current')}"
    if st.session_state.get(cache_key) == signature and batch_path.exists():
        return str(batch_path)

    used_names = {}

    # The inner files are already compressed ZIPs, so storing them directly
    # avoids wasting time trying to compress the same bytes again.
    with zipfile.ZipFile(batch_path, "w", zipfile.ZIP_STORED) as archive:
        for output in outputs:
            if output["error"] is not None or not output["results"]:
                continue

            base_name = output_zip_name(output["original_name"])
            used_names[base_name] = used_names.get(base_name, 0) + 1
            occurrence = used_names[base_name]
            if occurrence == 1:
                archive_name = base_name
            else:
                zip_path = Path(base_name)
                archive_name = f"{zip_path.stem} ({occurrence}){zip_path.suffix}"

            archive.write(output["zip_path"], archive_name)

    st.session_state[cache_key] = signature
    return str(batch_path)


def get_google_drive_config():
    """Read optional OAuth settings without breaking the core converter."""
    try:
        config = st.secrets["google_drive"]
        required = ("client_id", "client_secret", "redirect_uri")
        if not all(config.get(key) for key in required):
            return None
        return config
    except (FileNotFoundError, KeyError):
        return None


def build_drive_service(token: dict, config):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    expiry = None
    if token.get("expires_at"):
        # google-auth compares expiry with a naive UTC datetime internally.
        expiry = datetime.utcfromtimestamp(float(token["expires_at"]))
    elif token.get("expires_in") and token.get("obtained_at"):
        expiry = datetime.utcfromtimestamp(
            float(token["obtained_at"]) + float(token["expires_in"])
        )

    credentials = Credentials(
        token=token.get("access_token"),
        refresh_token=token.get("refresh_token"),
        token_uri=GOOGLE_TOKEN_URL,
        client_id=config["client_id"],
        client_secret=config["client_secret"],
        scopes=[GOOGLE_DRIVE_SCOPE],
        expiry=expiry,
    )
    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def collect_report_files(outputs: list[dict]) -> list[tuple[str, str, str]]:
    """Return each source PDF and its selected PNGs without copying data."""
    files = []
    used_names = {}

    for output in outputs:
        if output["error"] is not None or not output["results"]:
            continue
        source_name = safe_pdf_name(output["original_name"])
        source_key = source_name.casefold()
        used_names[source_key] = used_names.get(source_key, 0) + 1
        source_occurrence = used_names[source_key]
        if source_occurrence > 1:
            source_path = Path(source_name)
            source_name = (
                f"{source_path.stem} ({source_occurrence}){source_path.suffix}"
            )
        files.append(
            (source_name, output["source_pdf_path"], "application/pdf")
        )
        for item in output["results"]:
            base_name = Path(item["filename"]).name
            name_key = base_name.casefold()
            used_names[name_key] = used_names.get(name_key, 0) + 1
            occurrence = used_names[name_key]
            if occurrence == 1:
                image_name = base_name
            else:
                image_path = Path(base_name)
                image_name = (
                    f"{image_path.stem} ({occurrence}){image_path.suffix}"
                )
            files.append((image_name, item["image_path"], "image/png"))

    return files


def list_folder_contents(service, folder_id: str) -> list[dict]:
    contents = []
    page_token = None
    while True:
        response = service.files().list(
            q=f"'{folder_id}' in parents and trashed = false",
            fields=(
                "nextPageToken, files(id, name, mimeType, version, "
                "capabilities(canTrash))"
            ),
            pageSize=1000,
            pageToken=page_token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        ).execute()
        contents.extend(response.get("files", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return contents


def list_child_folders(service, root_folder_id: str) -> tuple[dict, list[dict]]:
    """Return a Drive folder and its immediate, non-trashed child folders."""
    root_folder = service.files().get(
        fileId=root_folder_id,
        fields="id, name, mimeType",
        supportsAllDrives=True,
    ).execute()
    if root_folder.get("mimeType") != "application/vnd.google-apps.folder":
        raise ValueError("The configured Google Drive root is not a folder.")

    folders = []
    page_token = None
    while True:
        response = service.files().list(
            q=(
                f"'{root_folder_id}' in parents and trashed = false and "
                "mimeType = 'application/vnd.google-apps.folder'"
            ),
            fields=(
                "nextPageToken, files(id, name, "
                "capabilities(canAddChildren))"
            ),
            orderBy="name_natural",
            pageSize=1000,
            pageToken=page_token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        ).execute()
        folders.extend(response.get("files", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return root_folder, folders


def is_replaceable_drive_asset(item: dict) -> bool:
    """Identify direct PDF/PNG/JPG files, excluding folders and other files."""
    mime_type = (item.get("mimeType") or "").casefold()
    if mime_type.startswith("application/vnd.google-apps."):
        return False
    return mime_type in {"application/pdf", "image/png", "image/jpeg"} or Path(
        item.get("name", "")
    ).suffix.casefold() in {".pdf", ".png", ".jpg", ".jpeg"}


def inspect_drive_destination(service, folder_id: str):
    folder = service.files().get(
        fileId=folder_id,
        fields="id, name, mimeType, parents, trashed, capabilities(canAddChildren)",
        supportsAllDrives=True,
    ).execute()
    if (folder.get("mimeType") != "application/vnd.google-apps.folder"
            or folder.get("trashed") or DRIVE_ROOT_FOLDER_ID not in folder.get("parents", [])):
        raise ValueError("Choose a folder directly inside the configured Drive root.")
    if not folder.get("capabilities", {}).get("canAddChildren", False):
        raise PermissionError("You do not have permission to add files to this folder.")

    existing_items = [
        item
        for item in list_folder_contents(service, folder_id)
        if is_replaceable_drive_asset(item)
    ]
    blocked_items = [
        item["name"]
        for item in existing_items
        if not item.get("capabilities", {}).get("canTrash", False)
    ]
    if blocked_items:
        sample = ", ".join(blocked_items[:3])
        raise PermissionError(
            "The folder contains items you cannot move to Trash: " + sample
        )

    return folder, existing_items


def drive_snapshot(items: list[dict]) -> tuple:
    return tuple(sorted((item["id"], item["name"], item.get("version")) for item in items))


def replace_drive_folder(
    service, folder_id: str, report_files: list[tuple[str, str, str]],
    expected_folder: str, expected_items: tuple,
):
    """Replace only previewed files, with best-effort rollback on error."""
    from googleapiclient.http import MediaFileUpload

    folder, existing_items = inspect_drive_destination(service, folder_id)
    if folder["name"] != expected_folder or drive_snapshot(existing_items) != expected_items:
        raise ValueError("Drive changed since the preview. Preview the replacement again.")
    uploaded_ids = []
    trashed_ids = []
    try:
        # Upload first. If an upload fails, the old folder remains unchanged.
        for file_name, file_path, mime_type in report_files:
            media = MediaFileUpload(
                file_path,
                mimetype=mime_type,
                resumable=True,
                chunksize=4 * 1024 * 1024,
            )
            created = service.files().create(
                body={"name": file_name, "parents": [folder_id]},
                media_body=media,
                fields="id",
                supportsAllDrives=True,
            ).execute()
            uploaded_ids.append(created["id"])

        # All uploads succeeded; move previous direct report files to Trash.
        current_folder, current_items = inspect_drive_destination(service, folder_id)
        previous_items = [item for item in current_items if item["id"] not in uploaded_ids]
        if current_folder["name"] != expected_folder or drive_snapshot(previous_items) != expected_items:
            raise ValueError("Drive changed during upload. Preview the replacement again.")
        for item in existing_items:
            service.files().update(
                fileId=item["id"],
                body={"trashed": True},
                fields="id",
                supportsAllDrives=True,
            ).execute()
            trashed_ids.append(item["id"])
    except Exception as exc:
        # Restore any old items already moved, and remove partial new uploads.
        rollback_failed = False
        for file_id in trashed_ids:
            try:
                service.files().update(
                    fileId=file_id,
                    body={"trashed": False},
                    fields="id",
                    supportsAllDrives=True,
                ).execute()
            except Exception:
                rollback_failed = True
        for file_id in uploaded_ids:
            try:
                service.files().update(
                    fileId=file_id,
                    body={"trashed": True},
                    fields="id",
                    supportsAllDrives=True,
                ).execute()
            except Exception:
                rollback_failed = True
        if rollback_failed:
            raise RuntimeError(f"{exc} Drive cleanup was incomplete. Check the folder and Trash before retrying.") from exc
        raise

    return folder["name"], len(existing_items), len(uploaded_ids)


def render_drive_connection(outputs: list[dict]):
    with st.container(border=True, key="drive_panel"):
        st.markdown("#### Google Drive")
        if not any(output["error"] is None and output["results"] for output in outputs):
            st.caption("Keep at least one PNG to enable Drive sync.")
            return None, []

        config = get_google_drive_config()
        if config is None:
            st.warning(
                "Drive sync is not configured yet. Add the `[google_drive]` "
                "credentials in your Streamlit app secrets."
            )
            return None, []

        try:
            from streamlit_oauth import OAuth2Component
        except ImportError:
            st.error("Drive sync dependencies are not installed yet.")
            return None, []

        oauth = OAuth2Component(
            config["client_id"],
            config["client_secret"],
            GOOGLE_AUTHORIZE_URL,
            GOOGLE_TOKEN_URL,
            GOOGLE_TOKEN_URL,
            GOOGLE_REVOKE_URL,
        )

        if "google_drive_token" not in st.session_state:
            result = oauth.authorize_button(
                "Connect Google Drive",
                config["redirect_uri"],
                GOOGLE_DRIVE_SCOPE,
                key="google_drive_oauth",
                use_container_width=True,
                extras_params={
                    "access_type": "offline",
                    "prompt": "consent",
                    "include_granted_scopes": "true",
                },
            )
            if result and result.get("token"):
                token = dict(result["token"])
                token["obtained_at"] = time.time()
                st.session_state.pop("drive_folder_cache", None)
                st.session_state.google_drive_token = token
                st.rerun()
            return None, []

        status_col, disconnect_col = st.columns([1.7, 1], vertical_alignment="center")
        with status_col:
            st.success("Google Drive is connected.")
        with disconnect_col:
            if st.button("Disconnect Drive", use_container_width=True):
                try:
                    oauth.revoke_token(st.session_state.google_drive_token)
                except Exception:
                    pass
                st.session_state.pop("google_drive_token", None)
                st.session_state.pop("drive_folder_cache", None)
                st.rerun()

        try:
            service = build_drive_service(st.session_state.google_drive_token, config)
            if "drive_folder_cache" not in st.session_state:
                st.session_state.drive_folder_cache = list_child_folders(service, DRIVE_ROOT_FOLDER_ID)
            root_folder, broker_folders = st.session_state.drive_folder_cache
        except Exception as exc:
            st.error(f"Google Drive connection failed: {exc}")
            if st.button("Reconnect Drive", use_container_width=True):
                st.session_state.pop("google_drive_token", None)
                st.session_state.pop("drive_folder_cache", None)
                st.rerun()
            return None, []

        root_col, refresh_col = st.columns([1.7, 1], vertical_alignment="center")
        with root_col:
            st.markdown(
                f"**Root folder:** [{root_folder['name']}]({DRIVE_ROOT_FOLDER_URL})  "
                f"\n{len(broker_folders)} immediate broker subfolder"
                f"{'s' if len(broker_folders) != 1 else ''} found."
            )
        with refresh_col:
            if st.button("Refresh broker folders", use_container_width=True):
                st.session_state.pop("drive_folder_cache", None)
                st.rerun()

        if not broker_folders:
            st.warning(
                "No immediate subfolders are visible inside the configured root folder."
            )

        return service, broker_folders


def suggest_drive_folder(filename: str, folders: list[dict]) -> str | None:
    tokens = " ".join(re.findall(r"\w+", Path(filename).stem.replace("_", " ").casefold()))
    matches = []
    for folder in folders:
        name = " ".join(re.findall(r"\w+", folder["name"].replace("_", " ").casefold()))
        if name and f" {name} " in f" {tokens} ":
            matches.append(folder["id"])
    return matches[0] if len(matches) == 1 else None


def render_sync_preview(service, pending: list[dict], key: str, retrying: bool):
    """Preview a fixed set of reports and revalidate it before changing Drive."""
    if not pending:
        st.session_state.pop(key, None)
        return
    folder_counts = Counter(job["folder_id"] for job in pending)
    if any(count > 1 for count in folder_counts.values()):
        st.session_state.pop(key, None)
        st.warning("Choose a different folder for each selected report. Two reports targeting the same folder would replace each other.")
        return

    signature = tuple((job["index"], job["folder_id"], tuple(job["files"])) for job in pending)
    preview = st.session_state.get(key)
    if preview and preview["signature"] != signature:
        st.session_state.pop(key, None)
        preview = None
    label = "Preview retry" if retrying else "Preview Drive replacement"
    if st.button(label, key=f"{key}_build"):
        previews = []
        with st.spinner("Checking selected Drive folders…"):
            for job in pending:
                try:
                    folder, files = inspect_drive_destination(service, job["folder_id"])
                except Exception as exc:
                    job["source"]["sync_attempt"] = (job["folder_id"], tuple(job["files"]), False, str(exc))
                else:
                    previews.append((job["index"], folder["name"], files))
        if len(previews) != len(pending):
            st.session_state.pop(key, None)
            st.rerun()
        preview = {"signature": signature, "folders": previews}
        st.session_state[key] = preview
    if not preview:
        return

    st.markdown("#### Confirm Drive replacement")
    st.caption("The files listed below will move to Drive Trash after the new files are uploaded.")
    by_index = {job["index"]: job for job in pending}
    for index, folder_name, old_files in preview["folders"]:
        job = by_index[index]
        st.text(f"{folder_name}  ·  {job['files'][0][0]} + {len(job['files']) - 1} PNGs")
        with st.expander(f"Files to move to Trash ({len(old_files)})", expanded=True):
            if old_files:
                st.text("\n".join(item["name"] for item in old_files))
            else:
                st.caption("No existing report files.")
    if st.button("Sync selected reports", type="primary", key=f"{key}_confirm"):
        st.session_state.pop(key, None)
        progress = st.progress(0, text="Syncing reports…")
        for position, (index, folder_name, old_files) in enumerate(preview["folders"], start=1):
            job = by_index[index]
            progress.progress((position - 1) / len(pending), text=f"Syncing {position} of {len(pending)} · {folder_name}")
            try:
                _, removed, uploaded = replace_drive_folder(
                    service, job["folder_id"], job["files"], folder_name, drive_snapshot(old_files),
                )
            except Exception as exc:
                success, detail = False, str(exc)
            else:
                success, detail = True, f"{uploaded} uploaded · {removed} moved to Trash"
            job["source"]["sync_attempt"] = (job["folder_id"], tuple(job["files"]), success, detail)
        st.rerun()


def render_report_queue(service, folders: list[dict], sources: list[dict], outputs: list[dict]):
    batch_key = sources[0]["batch_id"]
    folder_by_id = {folder["id"]: folder for folder in folders
                    if folder.get("capabilities", {}).get("canAddChildren")}
    duplicate_names = Counter(folder["name"].casefold() for folder in folder_by_id.values())
    review_open_key = f"review_open_{batch_key}"
    review_report_key = f"review_report_{batch_key}"
    pending = []
    reviewable = {}
    retrying = False

    def folder_label(folder_id):
        if folder_id is None:
            return "Choose folder"
        name = folder_by_id[folder_id]["name"]
        return f"{name} · {folder_id[-6:]}" if duplicate_names[name.casefold()] > 1 else name

    for index, (source, output) in enumerate(zip(sources, outputs)):
        row_key = f"{batch_key}_{index}"
        with st.container(border=True, key=f"report_card_{row_key}"):
            if output["error"] is not None:
                st.text(output["original_name"])
                st.error(f"Conversion failed: {output['error']}")
                continue

            reviewable[index] = output["original_name"]
            kept = output["results"]
            counts = report_name_counts(kept)
            flagged = sum(bool(naming_flags(item, counts)) for item in kept)
            summary, destination, status = st.columns([2.1, 1.25, 1], vertical_alignment="center")
            with summary:
                st.text(output["original_name"])
                st.caption(f"{output['total_pages']} pages · {len(kept)} PNGs kept · {flagged} names to review")
                if st.button("Review pages", key=f"open_review_{row_key}"):
                    st.session_state[review_open_key] = True
                    st.session_state[review_report_key] = index
            with destination:
                options = [None, *folder_by_id]
                suggested = suggest_drive_folder(output["original_name"], folders)
                previous = source.get("drive_destination", suggested)
                destination_key = f"drive_dest_{row_key}"
                folder_id = st.selectbox(
                    "Drive destination", options, index=options.index(previous) if previous in options else 0,
                    format_func=folder_label, key=destination_key, disabled=not folder_by_id,
                    on_change=lambda report=source, key=destination_key: report.update(
                        drive_destination=st.session_state[key]
                    ),
                )
            with status:
                files = collect_report_files([output]) if kept else []
                attempt = source.get("sync_attempt")
                current = attempt and attempt[:2] == (folder_id, tuple(files))
                if current and attempt[2]:
                    st.success("Synced")
                    st.caption(attempt[3])
                elif not kept:
                    st.caption("No PNGs kept")
                elif not folder_id:
                    st.caption("Awaiting destination")
                else:
                    if current:
                        st.error("Sync failed")
                        st.caption(attempt[3])
                    elif attempt and attempt[2]:
                        st.caption("Changes ready to sync")
                    if st.checkbox("Include in retry" if current else "Include in sync", key=f"queue_sync_{row_key}"):
                        pending.append({"index": index, "folder_id": folder_id, "files": files, "source": source})
                        retrying = retrying or bool(current)

    if reviewable and st.toggle("Show page review", key=review_open_key):
        st.markdown("#### Review filenames and pages")
        report = st.selectbox(
            "Report to review", list(reviewable), format_func=reviewable.__getitem__,
            key=review_report_key,
        )
        render_page_review(sources[report], report)

    if service is not None:
        render_sync_preview(service, pending, f"sync_preview_{batch_key}", retrying)
    else:
        st.session_state.pop(f"sync_preview_{batch_key}", None)


st.markdown(
    """
    <div class="app-hero">
        <div class="app-mark" aria-hidden="true">PNG</div>
        <div class="app-hero-copy">
            <h1>PDF page exporter</h1>
            <p>Convert PDF pages to named PNGs. Keep the original PDF with your selected pages in ZIP downloads or Google Drive.</p>
        </div>
    </div>
    <div class="workflow-note" aria-label="Conversion steps">
        <span><strong>1.</strong> Select one or more PDFs</span>
        <span><strong>2.</strong> Review, rename, or delete images</span>
        <span><strong>3.</strong> Download or sync the pages you keep</span>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.container(key="upload_panel"):
    st.subheader("Upload PDFs")
    st.markdown(
        '<div class="conversion-note"><strong>Every page is converted.</strong> '
        'Portfolio pages use <code>Smallcase by Manager</code>. You can review names '
        'and remove PNGs before export.</div>',
        unsafe_allow_html=True,
    )
    uploaded_files = st.file_uploader(
        "Choose PDF files",
        type=["pdf"],
        accept_multiple_files=True,
        help="Drag and drop several PDF files here, or browse to select them.",
        label_visibility="collapsed",
    )

    control_col, action_col = st.columns([1.15, 1], vertical_alignment="bottom")
    with control_col:
        zoom = st.select_slider(
            "Image resolution",
            options=[1.0, 1.5, 2.0],
            value=1.0,
            format_func=lambda value: {
                1.0: "Standard",
                1.5: "Balanced",
                2.0: "High",
            }[value],
            help=(
                "Standard is recommended on Streamlit Community Cloud. Higher "
                "resolutions create sharper PNGs but use more memory."
            ),
        )

    file_count = len(uploaded_files) if uploaded_files else 0
    with action_col:
        process = st.button(
            f"Convert {file_count} PDF{'s' if file_count != 1 else ''}" if file_count else "Convert PDFs",
            type="primary",
            disabled=not uploaded_files,
            use_container_width=True,
        )

    if uploaded_files:
        total_upload_size = sum(uploaded.size for uploaded in uploaded_files)
        st.info(
            f"Ready to process {file_count} PDF{'s' if file_count != 1 else ''} "
            f"({format_file_size(total_upload_size)} total)."
        )

if st.session_state.get("app_state_version") != APP_STATE_VERSION:
    cleanup_batch_temp_dir(st.session_state.get("batch_temp_dir"))
    st.session_state.pop("batch_temp_dir", None)
    st.session_state.conversion_outputs = []
    st.session_state.app_state_version = APP_STATE_VERSION
elif "conversion_outputs" not in st.session_state:
    st.session_state.conversion_outputs = []
elif any(
    output.get("results")
    and "image_path" not in output["results"][0]
    for output in st.session_state.conversion_outputs
):
    # Results created by an older in-memory app version cannot be reused.
    cleanup_batch_temp_dir(st.session_state.get("batch_temp_dir"))
    st.session_state.pop("batch_temp_dir", None)
    st.session_state.conversion_outputs = []

if process and uploaded_files:
    cleanup_batch_temp_dir(st.session_state.get("batch_temp_dir"))
    batch_temp_dir = tempfile.mkdtemp(prefix="pdf_export_")
    st.session_state.batch_temp_dir = batch_temp_dir
    batch_root = Path(batch_temp_dir)
    batch_outputs = []
    batch_id = time.time_ns()
    progress_bar = st.progress(0)
    progress_text = st.empty()

    for index, uploaded in enumerate(uploaded_files, start=1):
        progress_text.caption(f"Opening {index} of {file_count}: {uploaded.name}")
        working_dir = batch_root / f"{index}_{safe_name(Path(uploaded.name).stem)}"

        def update_page_progress(page_number, total_pages):
            overall_progress = (
                (index - 1) + (page_number / max(total_pages, 1))
            ) / file_count
            progress_bar.progress(min(overall_progress, 1.0))
            progress_text.caption(
                f"Processing {index} of {file_count}: {uploaded.name} — "
                f"page {page_number} of {total_pages}"
            )

        try:
            uploaded.seek(0)
            total_pages, results, source_pdf_path = convert_pdf_bytes(
                uploaded,
                uploaded.name,
                working_dir,
                zoom=zoom,
                progress_callback=update_page_progress,
            )
            batch_outputs.append({
                "batch_id": batch_id,
                "original_name": uploaded.name,
                "total_pages": total_pages,
                "results": results,
                "working_dir": str(working_dir),
                "source_pdf_path": source_pdf_path,
                "zip_signature": None,
                "error": None,
            })
        except Exception as exc:
            batch_outputs.append({
                "batch_id": batch_id,
                "original_name": uploaded.name,
                "total_pages": 0,
                "results": [],
                "working_dir": str(working_dir),
                "source_pdf_path": None,
                "zip_signature": None,
                "error": str(exc),
            })
        progress_bar.progress(index / file_count)

    st.session_state.conversion_outputs = batch_outputs
    progress_bar.empty()
    progress_text.empty()

if st.session_state.conversion_outputs:
    st.divider()
    st.subheader("Report queue")
    st.caption(
        "Review suggested filenames, choose a Drive folder, then preview the replacement."
    )

    selected_conversion_outputs = [
        selected_output(output, output_index)
        for output_index, output in enumerate(st.session_state.conversion_outputs)
    ]

    drive_service, broker_folders = render_drive_connection(
        selected_conversion_outputs
    )

    render_report_queue(
        drive_service, broker_folders, st.session_state.conversion_outputs,
        selected_conversion_outputs,
    )
    downloadable_outputs = [
        output
        for output in selected_conversion_outputs
        if output["error"] is None and output["results"]
    ]

    # Streamlit keeps download payloads in memory. Offer one selected payload
    # at a time instead of preloading every report ZIP plus the master ZIP.
    if downloadable_outputs:
        st.subheader("Download ZIPs")
        st.caption("Each report ZIP includes its original PDF and the PNGs you kept.")
        download_options = [
            f"report:{index}" for index, output in enumerate(
                selected_conversion_outputs
            )
            if output["error"] is None and output["results"]
        ]
        if len(downloadable_outputs) > 1:
            download_options.append("all")

        def download_label(option: str) -> str:
            if option == "all":
                return f"All {len(downloadable_outputs)} report ZIPs"
            output_index = int(option.split(":", 1)[1])
            return selected_conversion_outputs[output_index]["original_name"]

        selector_col, button_col = st.columns(
            [1.7, 1],
            vertical_alignment="bottom",
        )
        with selector_col:
            download_choice = st.selectbox(
                "Choose a download",
                options=download_options,
                format_func=download_label,
                key="download_choice",
            )

        if download_choice == "all":
            prepared_outputs = []
            for output_index, output in enumerate(selected_conversion_outputs):
                if output["error"] is not None or not output["results"]:
                    continue
                source_output = st.session_state.conversion_outputs[output_index]
                prepared = dict(output)
                prepared["zip_path"] = build_output_zip(
                    source_output,
                    output["results"],
                )
                prepared["zip_signature"] = source_output["zip_signature"]
                prepared_outputs.append(prepared)
            download_path = create_batch_zip(prepared_outputs)
            download_name = "all_pdf_image_zips.zip"
            download_text = f"Download all {len(prepared_outputs)} ZIPs"
        else:
            chosen_index = int(download_choice.split(":", 1)[1])
            chosen_output = selected_conversion_outputs[chosen_index]
            source_output = st.session_state.conversion_outputs[chosen_index]
            download_path = build_output_zip(
                source_output,
                chosen_output["results"],
            )
            download_name = output_zip_name(chosen_output["original_name"])
            download_text = "Download selected ZIP"

        with button_col:
            with open(download_path, "rb") as selected_zip_file:
                st.download_button(
                    label=download_text,
                    data=selected_zip_file,
                    file_name=download_name,
                    mime="application/zip",
                    key=f"download_selected_{download_choice}",
                    use_container_width=True,
                )

