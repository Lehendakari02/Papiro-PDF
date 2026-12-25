"""Tests for the links to webs, e-mails and pages of the same document (H.1)."""

import pymupdf
import pytest

from app.core.page_links import address_of, page_links

BOX = pymupdf.Rect(72, 120, 300, 150)


@pytest.mark.parametrize(
    "written, address, blocked",
    [
        ("https://www.boe.es/a?x=1&y=2", "https://www.boe.es/a?x=1&y=2", False),
        ("HTTP://boe.es", "HTTP://boe.es", False),
        ("www.boe.es/buscar", "http://www.boe.es/buscar", False),
        ("mailto:ana@example.com?subject=Hola", "mailto:ana@example.com?subject=Hola", False),
        ("ana@example.com", "mailto:ana@example.com", False),
        ("java\nscript:alert(1)", "javascript:alert(1)", True),
        ("file:///C:/Windows/calc.exe", "file:///C:/Windows/calc.exe", True),
        ("C:\\programa.exe", "C:\\programa.exe", True),
        ("/etc/passwd", "/etc/passwd", True),
        ("ms-settings:about", "ms-settings:about", True),
    ],
)
def test_only_webs_and_mails_are_opened(written, address, blocked):
    assert address_of(written) == (address, blocked)


def raw_link(doc, page, target: str) -> None:
    xref = doc.get_new_xref()
    doc.update_object(xref, f"<< /Type /Annot /Subtype /Link /Rect [72 600 200 620] {target} >>")
    _kind, value = doc.xref_get_key(page.xref, "Annots")
    inside = value.strip("[]") if value != "null" else ""
    doc.xref_set_key(page.xref, "Annots", f"[{inside} {xref} 0 R]")


@pytest.fixture
def doc():
    made = pymupdf.open()
    for _ in range(5):
        made.new_page()
    yield made
    made.close()


def reopened(doc):
    return pymupdf.open(stream=doc.tobytes(), filetype="pdf")


def test_a_web_and_a_page_are_read_in_their_place(doc):
    doc[0].insert_link({"kind": pymupdf.LINK_URI, "from": BOX, "uri": "https://www.boe.es"})
    doc[0].insert_link(
        {"kind": pymupdf.LINK_GOTO, "from": BOX, "page": 3, "to": pymupdf.Point(0, 142)}
    )
    web, place = page_links(reopened(doc), 0)
    assert web.address == "https://www.boe.es" and not web.blocked
    assert web.rect == pytest.approx(tuple(BOX), abs=0.5)
    assert (place.address, place.page) == ("", 3)
    assert place.top == pytest.approx(142, abs=0.5)


def test_every_way_of_writing_a_place(doc):
    page = doc[2].xref
    raw_link(doc, doc[0], f"/Dest [{page} 0 R /XYZ 0 700 0]")
    raw_link(doc, doc[0], f"/A << /S /GoTo /D [{page} 0 R /Fit] >>")
    raw_link(doc, doc[0], f"/A << /S /GoTo /D [{page} 0 R /FitH 500] >>")
    raw_link(doc, doc[0], "/A << /S /GoTo /D (cap. 4 #1) >>")
    names = f"<< /Dests << /Names [(cap. 4 #1) [{page} 0 R /XYZ 0 400 0]] >> >>"
    doc.xref_set_key(doc.pdf_catalog(), "Names", names)
    found = page_links(reopened(doc), 0)
    assert [link.page for link in found] == [2, 2, 2, 2]
    assert [round(link.top) for link in found] == [142, 0, 342, 442]


def test_what_leads_nowhere_is_left_out_and_programs_are_blocked(doc):
    raw_link(doc, doc[0], "/A << /S /GoTo /D (nada) >>")
    raw_link(doc, doc[0], "/A << /S /JavaScript /JS (app.alert\\(1\\)) >>")
    raw_link(doc, doc[0], "/A << /S /GoToR /F (otro.pdf) /D [2 /Fit] >>")
    raw_link(doc, doc[0], "/A << /S /Launch /F (calc.exe) >>")
    raw_link(doc, doc[0], "/A << /S /URI /URI (file:///C:/a.exe) >>")
    found = page_links(reopened(doc), 0)
    assert [link.blocked for link in found] == [True, True]


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_on_turned_pages_places_are_as_shown(doc, turn):
    doc[0].insert_link({"kind": pymupdf.LINK_URI, "from": BOX, "uri": "https://www.boe.es"})
    raw_link(doc, doc[0], f"/Dest [{doc[3].xref} 0 R /XYZ 100 700 0]")
    doc[0].set_rotation(turn)
    doc[3].set_rotation(turn)
    again = reopened(doc)
    web, place = page_links(again, 0)
    shown_link = (BOX * again[0].rotation_matrix).normalize()
    assert web.rect == pytest.approx(tuple(shown_link), abs=0.5)
    assert place.top == pytest.approx((pymupdf.Point(100, 142) * again[3].rotation_matrix).y, abs=1)
