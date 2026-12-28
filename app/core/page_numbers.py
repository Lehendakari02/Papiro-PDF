"""The number a document gives each of its pages (the «page labels» of the PDF
standard): a book with its preface in i, ii, iii and its chapters from 1.

They are what is printed on the sheets, so each number goes with its page:
into the parts when cutting, into the joined document, and to its new place
when the pages move. The engine keeps them by position instead (page 4 would
be «iv» whatever page it is now), so they are read before the change and
written again after it. A page put in between that has no number of its own
gets none: the others go on with theirs.
"""

import contextlib

MOST_PAGES = 100_000

# Said in the numbering this program writes: although it reads 1, 2, 3… it is
# the numbering of the pages, and it goes with them if they move again.
OWN_KEY = "LectorPDFLabels"

Label = tuple[str, int, str]  # style («D», «r», «R», «a», «A» or none), number, prefix

NONE: Label = ("", 1, "")  # a page without a number
_STYLES = ("D", "r", "R", "a", "A")
_DEEPEST = 20  # levels of a numbering cut in pieces


def _roman(number: int) -> str:
    values = (
        (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
        (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
    )  # fmt: skip
    shown = ""
    for value, letters in values:
        while number >= value:
            shown, number = shown + letters, number - value
    return shown


def _letters(number: int) -> str:
    # The PDF way: a…z, then aa…zz, then aaa… (not like spreadsheet columns).
    return chr(ord("a") + (number - 1) % 26) * ((number - 1) // 26 + 1)


def label_text(style: str, number: int, prefix: str = "") -> str:
    """One page label as the PDF standard builds it (style D, r, R, a or A)."""
    if style == "D":
        body = str(number)
    elif style in ("r", "R"):
        body = _roman(number) if number > 0 else str(number)
        body = body.upper() if style == "R" else body
    elif style in ("a", "A"):
        body = _letters(number) if number > 0 else str(number)
        body = body.upper() if style == "A" else body
    else:
        body = ""  # only the prefix
    return f"{prefix}{body}"


def _rules(doc) -> tuple[dict[int, Label], bool]:
    """Where each stretch of numbers starts, and whether this program wrote them."""
    import pymupdf
    from pymupdf import mupdf

    root = mupdf.pdf_dict_gets(mupdf.pdf_trailer(pymupdf._as_pdf_document(doc)), "Root")
    top = mupdf.pdf_dict_gets(root, "PageLabels")
    found: dict[int, Label] = {}

    def read(node, depth: int) -> None:
        numbers = mupdf.pdf_dict_gets(node, "Nums")
        for index in range(0, mupdf.pdf_array_len(numbers) - 1, 2):
            start = mupdf.pdf_to_int(mupdf.pdf_array_get(numbers, index))
            rule = mupdf.pdf_array_get(numbers, index + 1)
            style = mupdf.pdf_to_name(mupdf.pdf_dict_gets(rule, "S"))
            first = mupdf.pdf_dict_gets(rule, "St")
            prefix = mupdf.pdf_dict_gets(rule, "P")
            found[max(0, start)] = (
                style if style in _STYLES else "",
                mupdf.pdf_to_int(first) if mupdf.pdf_is_int(first) else 1,
                mupdf.pdf_to_text_string(prefix) if mupdf.pdf_is_string(prefix) else "",
            )
        kids = mupdf.pdf_dict_gets(node, "Kids")
        if depth < _DEEPEST:
            for index in range(mupdf.pdf_array_len(kids)):
                read(mupdf.pdf_array_get(kids, index), depth + 1)

    if mupdf.pdf_is_dict(top):
        read(top, 0)
    return found, bool(mupdf.pdf_to_bool(mupdf.pdf_dict_gets(top, OWN_KEY)))


def read(doc) -> list[Label] | None:
    """The number of every page. None when the document gives none, or when
    they are just 1, 2, 3… Never raises."""
    try:
        count = doc.page_count
        if count > MOST_PAGES:
            return None
        rules, own = _rules(doc)
    except Exception:  # PyMuPDF raises several unrelated error types
        return None
    if not rules:
        return None
    labels: list[Label] = [("D", number + 1, "") for number in range(count)]
    starts = sorted(rules)
    for start, end in zip(starts, [*starts[1:], count], strict=True):
        style, first, prefix = rules[start]
        for page in range(start, min(end, count)):
            labels[page] = (style, first + page - start, prefix)
    if not own and all(
        label_text(*label) == str(number + 1) for number, label in enumerate(labels)
    ):
        return None
    return labels


def texts(doc) -> tuple[str, ...]:
    """The numbers as they are read («vii», «A-3»); empty when the document
    gives none, or when they are just 1, 2, 3…"""
    found = tuple(label_text(*label) for label in read(doc) or ())
    if all(label == str(number + 1) for number, label in enumerate(found)):
        return ()
    return found


def write(doc, labels: list[Label] | None) -> None:
    """Give the pages of ``doc`` those numbers (None: leave it without)."""
    import pymupdf

    root = doc.pdf_catalog()
    if labels is None:
        if doc.xref_get_key(root, "PageLabels")[0] != "null":
            doc.xref_set_key(root, "PageLabels", "null")
        return
    pieces = []
    before: Label | None = None
    for page, (style, number, prefix) in enumerate(labels):
        follows = before == (style, number - 1, prefix) if style else before == ("", 1, prefix)
        if not follows:
            look = f"/S/{style}" if style else ""
            look += f"/St {number}" if style and number != 1 else ""
            look += f"/P{pymupdf.get_pdf_str(prefix)}" if prefix else ""
            pieces.append(f"{page}<<{look}>>")
        before = (style, number if style else 1, prefix)
    doc.xref_set_key(root, "PageLabels", f"<</Nums[{''.join(pieces)}]/{OWN_KEY} true>>")


def of_pages(doc, pages) -> list[Label] | None:
    """The numbers those pages have, for a document made of them."""
    labels = read(doc)
    return None if labels is None else [labels[page] for page in pages]


def carry(source, target, pages) -> None:
    """``target`` is made of those pages of ``source``: with their numbers."""
    with contextlib.suppress(Exception):  # never worth failing
        write(target, of_pages(source, pages))


def joined(pieces: list[tuple[int, list[Label] | None]]) -> list[Label] | None:
    """The numbers of several documents one after the other: (pages, their
    numbers). Those of a document without any are the place they have now."""
    if all(labels is None for _count, labels in pieces):
        return None
    result: list[Label] = []
    for count, labels in pieces:
        first = len(result) + 1
        result += labels or [("D", first + index, "") for index in range(count)]
    return result


@contextlib.contextmanager
def going_with_pages(doc, new: list[Label] | None = None):
    """What is done inside puts, takes or moves pages: afterwards each one has
    the number it had. ``new``: those of the pages put, in order (without it
    they have none)."""
    labels = read(doc)
    if labels is None:
        yield
        return
    before = {doc.page_xref(page): label for page, label in enumerate(labels)}
    yield
    fresh = iter(new or ())
    after = []
    for page in range(doc.page_count):
        label = before.get(doc.page_xref(page))
        after.append(next(fresh, NONE) if label is None else label)
    write(doc, after)
