"""Label detection / cropping tests, using synthetic PDFs built on the fly."""

import io

import fitz
import pytest
from PIL import Image, ImageDraw

import core

# Where the fake label sits on a Letter page: a 4x6 area, in points.
LABEL = fitz.Rect(162, 30, 450, 462)
INK = 40  # white margin around the black block inside the label picture, px


def label_picture() -> bytes:
    """A 4x6-shaped "label": white, with a black block inset from the edges."""
    img = Image.new("L", (400, 600), 255)
    ImageDraw.Draw(img).rectangle((INK, INK, 399 - INK, 599 - INK), fill=0)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def return_page_doc() -> fitz.Document:
    """Like a retailer's return PDF: instructions, then label plus slip."""
    doc = fitz.open()
    doc.new_page().insert_text((40, 60), "Instructions for mailing your package")
    page = doc.new_page()
    page.insert_image(LABEL, stream=label_picture())
    page.insert_text((40, 560), "Return Authorization Slip")
    page.insert_text((40, 770), "https://example.invalid/returns")
    return doc


def printed_size_in(page: fitz.Page) -> tuple[float, float]:
    img = core.render_page(page, 200, 200)
    return img.width / 200, img.height / 200


def black_fraction(page: fitz.Page) -> float:
    img = core.render_page(page, 100, 100).convert("L")
    return img.histogram()[0] / (img.width * img.height)


def test_finds_label_page_and_area() -> None:
    doc = return_page_doc()
    assert core.find_label_page(doc) == 1
    found = core.find_label_rect(doc[1])
    assert found is not None
    assert [found.x0, found.y0, found.x1, found.y1] == pytest.approx([LABEL.x0, LABEL.y0, LABEL.x1, LABEL.y1], abs=1)


def test_crop_keeps_only_the_label() -> None:
    page = return_page_doc()[1]
    core.correct_page(page)
    # The crop is the black block, not the slip or URL further down.
    assert black_fraction(page) > 0.9
    assert page.rect.height < LABEL.height


def test_output_is_fitted_to_4x6() -> None:
    page = return_page_doc()[1]
    core.correct_page(page)
    width, height = printed_size_in(page)
    assert width <= 4.01 and height <= 6.01
    assert width == pytest.approx(4, abs=0.02) or height == pytest.approx(6, abs=0.02)


def test_frame_drawn_as_lines_is_detected() -> None:
    page = fitz.open().new_page()
    page.draw_rect(LABEL)
    page.insert_text((200, 200), "SHIP TO")
    page.insert_text((40, 700), "unrelated footer")
    found = core.find_label_rect(page)
    assert found is not None
    assert [found.x0, found.y0, found.x1, found.y1] == pytest.approx([LABEL.x0, LABEL.y0, LABEL.x1, LABEL.y1], abs=2)


def test_falls_back_to_trimming_margins() -> None:
    page = fitz.open().new_page()
    page.draw_rect(fitz.Rect(100, 100, 200, 250), fill=(0, 0, 0))
    assert core.find_label_rect(page) is None
    core.correct_page(page)
    assert page.rect.width == pytest.approx(106, abs=3)
    assert page.rect.height == pytest.approx(156, abs=3)


def test_manual_area_wins_over_detection() -> None:
    page = return_page_doc()[1]
    page.draw_rect(fitz.Rect(50, 600, 90, 700), fill=(0, 0, 0))
    core.correct_page(page, region=fitz.Rect(30, 580, 130, 720))
    assert page.rect.width == pytest.approx(46, abs=3)
    assert page.rect.height == pytest.approx(106, abs=3)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_source_page_rotation(rotation: int) -> None:
    page = return_page_doc()[1]
    page.set_rotation(rotation)
    core.correct_page(page)
    assert black_fraction(page) > 0.9
    assert page.rect.height > page.rect.width  # upright portrait


@pytest.mark.parametrize("rotation", [0, 90])
def test_source_page_already_cropped(rotation: int) -> None:
    page = return_page_doc()[1]
    page.set_cropbox(fitz.Rect(100, 10, 550, 700))
    page.set_rotation(rotation)
    core.correct_page(page)
    assert black_fraction(page) > 0.9


def test_page_that_is_already_a_label() -> None:
    page = fitz.open().new_page(width=288, height=432)
    page.insert_text((40, 60), "SHIP TO")
    found = core.find_label_rect(page)
    assert found is not None
    assert (found.width, found.height) == (288, 432)


def test_a4_page_is_not_mistaken_for_a_label() -> None:
    page = fitz.open().new_page(width=595, height=842)
    page.insert_text((40, 60), "Just a letter")
    assert core.find_label_rect(page) is None
