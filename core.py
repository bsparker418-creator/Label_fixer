"""
core.py - Shared label extraction / rendering / printing logic used by
both the CLI (label_print.py) and the GUI (gui.py).

Kept dependency-light and importable on any OS: the PyMuPDF/Pillow based
functions (find_ink_bbox, correct_page, render_page) work everywhere. The
pywin32-based functions (get_printers, get_printer_dpi, print_image) only
work on Windows and import pywin32 lazily so this module still imports
cleanly elsewhere (e.g. for --preview / --save-pdf only usage, or running
the GUI's preview pane on a dev machine).
"""

from __future__ import annotations

import fitz  # PyMuPDF
from PIL import Image

ROTATE_MAP = {"none": 0, "cw": 90, "ccw": 270, "180": 180}

LABEL_SIZE_IN = (4.0, 6.0)  # the label stock everything is fitted onto

# What counts as "shaped like a 4x6 label" when auto-detecting.
LABEL_RATIO_RANGE = (1.38, 1.65)  # long side / short side (4x6 is 1.5)
LABEL_MIN_SHORT_PT = 3.0 * 72
LABEL_MIN_LONG_PT = 4.5 * 72
LABEL_MAX_PAGE_PT = 6.5 * 72  # a page no longer than this can be the label


# --------------------------------------------------------------------------
# Label extraction (pure vector work -- no printer needed, runs anywhere)
# --------------------------------------------------------------------------

def _label_shaped(rect: fitz.Rect) -> bool:
    short, long = sorted((rect.width, rect.height))
    if short < LABEL_MIN_SHORT_PT or long < LABEL_MIN_LONG_PT:
        return False
    return LABEL_RATIO_RANGE[0] <= long / short <= LABEL_RATIO_RANGE[1]


def find_label_rect(page: fitz.Page) -> fitz.Rect | None:
    """Look for a 4x6-shaped picture, or failing that a 4x6-shaped frame,
    on the page. This is what picks the label out of pages that also carry
    instructions, return slips, etc. (e.g. Amazon's return PDFs). Returns
    the rectangle in on-screen page coordinates, or None if nothing on the
    page looks like a label."""
    # The page is already a label (letter and A4 are too long to qualify).
    if _label_shaped(page.rect) and max(page.rect.width, page.rect.height) <= LABEL_MAX_PAGE_PT:
        return fitz.Rect(page.rect)
    images = [fitz.Rect(info["bbox"]) for info in page.get_image_info()]
    frames = [drawing["rect"] for drawing in page.get_drawings()]
    for candidates in (images, frames):
        found = []
        for rect in candidates:
            # PDF objects are reported in unrotated coordinates.
            shown = (rect * page.rotation_matrix) & page.rect
            if shown.is_empty or not _label_shaped(shown):
                continue
            # Something covering the whole sheet is a background or a scan.
            if shown.get_area() > 0.9 * page.rect.get_area():
                continue
            found.append(shown)
        if found:
            return max(found, key=lambda r: r.get_area())
    return None


def find_label_page(doc: fitz.Document) -> int:
    """Index of the first page with a detectable label, else 0."""
    for index in range(len(doc)):
        if find_label_rect(doc[index]) is not None:
            return index
    return 0


def find_ink_bbox(
    page: fitz.Page, region: fitz.Rect | None = None,
    scan_dpi: int = 150, ink_threshold: int = 250,
) -> fitz.Rect:
    """Render the page (or just `region` of it) at a low DPI to find the
    bounding box of non-white content, then convert that box back into PDF
    point coordinates. Returns the whole region if it is blank."""
    clip = fitz.Rect(page.rect if region is None else region) & page.rect
    pix = page.get_pixmap(dpi=scan_dpi, clip=clip)
    mode = "RGB" if pix.n < 4 else "RGBA"
    img = Image.frombytes(mode, (pix.width, pix.height), pix.samples).convert("L")
    # Invert so ink (dark, below threshold) becomes non-zero and the
    # background (light) becomes zero, then getbbox() finds the bounding
    # box of non-zero pixels -- no numpy needed.
    mask = img.point(lambda p: 255 if p < ink_threshold else 0)
    bbox = mask.getbbox()
    if bbox is None:
        return clip
    x0px, y0px, x1px, y1px = bbox
    scale = 72 / scan_dpi
    pad = 3  # points of padding so we don't clip anti-aliased edges
    x0 = max(clip.x0, (pix.x + x0px) * scale - pad)
    x1 = min(clip.x1, (pix.x + x1px) * scale + pad)
    y0 = max(clip.y0, (pix.y + y0px) * scale - pad)
    y1 = min(clip.y1, (pix.y + y1px) * scale + pad)
    return fitz.Rect(x0, y0, x1, y1)


def _crop_to(page: fitz.Page, shown: fitz.Rect) -> None:
    """Set the crop box from a rectangle in on-screen coordinates.
    set_cropbox() wants unrotated coordinates measured from the full page,
    so undo the page's rotation and any crop it arrived with."""
    rect = shown * page.derotation_matrix
    offset = page.cropbox_position
    rect = fitz.Rect(rect.x0 + offset.x, rect.y0 + offset.y, rect.x1 + offset.x, rect.y1 + offset.y)
    media = page.mediabox
    page.set_cropbox(rect & fitz.Rect(media.x0, 0, media.x1, media.height))


def correct_page(
    page: fitz.Page, rotate: str = "auto", extra_rotation: int = 0,
    region: fitz.Rect | None = None,
    scan_dpi: int = 150, ink_threshold: int = 250,
) -> int:
    """Crop the page to just the label, and rotate it upright. Mutates the
    page in place (crop box + /Rotate), keeping everything vector.

    `region` is a hand-picked area in on-screen page coordinates; without
    it the label is auto-detected. Either way, white space around the ink
    inside that area is trimmed. `extra_rotation` (0/90/180/270) is added
    on top of whatever `rotate` resolves to -- this is what backs the GUI's
    rotate-left/rotate-right nudge buttons. Returns the page rotation that
    was applied."""
    if region is None:
        region = find_label_rect(page)
    bbox = find_ink_bbox(page, region=region, scan_dpi=scan_dpi, ink_threshold=ink_threshold)

    if rotate == "auto":
        # Most shipping-label PDFs embed a 4x6 label rotated 90 deg into
        # a Letter/A4 page. If the cropped content is wider than it is
        # tall, it needs to be rotated back to portrait.
        degrees = 90 if bbox.width > bbox.height else 0
    else:
        degrees = ROTATE_MAP[rotate]

    # Turn relative to how the page is already displayed.
    degrees = (page.rotation + degrees + extra_rotation) % 360
    _crop_to(page, bbox)
    page.set_rotation(degrees)
    return degrees


def open_corrected_page(
    pdf_path: str, page_index: int = 0, rotate: str = "auto", extra_rotation: int = 0,
    region: fitz.Rect | None = None,
) -> tuple[fitz.Document, fitz.Page]:
    """Open a fresh document and apply correct_page to the requested
    page. Returns (doc, page) -- caller should keep doc alive as long as
    page is used, and close it when done."""
    doc = fitz.open(pdf_path)
    page = doc[page_index]
    correct_page(page, rotate=rotate, extra_rotation=extra_rotation, region=region)
    return doc, page


# --------------------------------------------------------------------------
# Rasterization at an exact target DPI (done once, at the last moment)
# --------------------------------------------------------------------------

def render_page(page: fitz.Page, dpi_x: float, dpi_y: float, bilevel: bool = True, bilevel_threshold: int = 180) -> Image.Image:
    """Rasterize the (already cropped) page, sized to fit a 4x6 label with
    its proportions kept."""
    fit = min(LABEL_SIZE_IN[0] * 72 / page.rect.width, LABEL_SIZE_IN[1] * 72 / page.rect.height)
    mat = fitz.Matrix(dpi_x / 72 * fit, dpi_y / 72 * fit)
    pix = page.get_pixmap(matrix=mat)
    mode = "RGB" if pix.n < 4 else "RGBA"
    img = Image.frombytes(mode, (pix.width, pix.height), pix.samples).convert("L")
    if bilevel:
        # Hard threshold instead of dithering: keeps barcode bar edges
        # crisp instead of speckled, which matters for scan reliability.
        img = img.point(lambda p: 255 if p > bilevel_threshold else 0).convert("1")
    return img


# --------------------------------------------------------------------------
# Windows printing (GDI) -- pywin32 imported lazily, Windows only
# --------------------------------------------------------------------------

def get_printers() -> tuple[list[str], str | None]:
    """Return (all printer names, default printer name). Empty list /
    None if pywin32 isn't available (e.g. not on Windows)."""
    import win32print

    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    names = [name for _, _, name, _ in win32print.EnumPrinters(flags)]
    try:
        default = win32print.GetDefaultPrinter()
    except Exception:
        default = names[0] if names else None
    return names, default


def get_printer_dpi(printer_name: str) -> tuple[int, int]:
    import win32ui

    hdc = win32ui.CreateDC()
    hdc.CreatePrinterDC(printer_name)
    LOGPIXELSX, LOGPIXELSY = 88, 90
    dpi_x = hdc.GetDeviceCaps(LOGPIXELSX)
    dpi_y = hdc.GetDeviceCaps(LOGPIXELSY)
    hdc.DeleteDC()
    return dpi_x, dpi_y


def print_image(img: Image.Image, printer_name: str, copies: int = 1, job_name: str = "Shipping Label") -> None:
    import win32ui
    from PIL import ImageWin

    hdc = win32ui.CreateDC()
    hdc.CreatePrinterDC(printer_name)
    w, h = img.size
    try:
        for _ in range(copies):
            hdc.StartDoc(job_name)
            hdc.StartPage()
            dib = ImageWin.Dib(img)
            # Draw 1:1 -- img was already rendered at this printer's own
            # DPI, so no extra scaling happens here.
            dib.draw(hdc.GetHandleOutput(), (0, 0, w, h))
            hdc.EndPage()
            hdc.EndDoc()
    finally:
        hdc.DeleteDC()
