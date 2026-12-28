"""The pieces of a page kept apart («Form XObjects») written into the page itself.

Some programs draw a page by pasting pieces: each one has its own content and
its own fonts, and the page only says where each goes. What changes a page
(«Editar texto») works on the content of the page, so there the lines of a
piece could not be moved. ``unfold`` writes the pieces into the page with the
same look, and leaves the page as it was if it cannot be sure of that.
"""

from __future__ import annotations

from app.core import pdf_content

MOST_LEVELS = 6  # pieces inside pieces
MOST_PIECES = 400  # on one page
SAME_DPI = 50
SAME_ENOUGH = 3  # how much a point of the page may change (of 255)

# The operators that name something of the resources, and where it is kept.
_NAMED = {
    b"Tf": "Font",
    b"gs": "ExtGState",
    b"Do": "XObject",
    b"sh": "Shading",
    b"cs": "ColorSpace",
    b"CS": "ColorSpace",
    b"BDC": "Properties",
    b"DP": "Properties",
}
_PLAIN_COLOURS = {b"/DeviceGray", b"/DeviceRGB", b"/DeviceCMYK", b"/Pattern"}


def unfold(doc, number: int) -> bool:
    """Write the pieces with text of a page into its own content. False, and
    nothing changed, if it has none or they cannot be written there."""
    page = doc[number]
    if not any(referencer == 0 for _xref, _name, referencer, _box in page.get_xobjects()):
        return False
    before = [(key, *doc.xref_get_key(page.xref, key)) for key in ("Contents", "Resources")]
    look = _look(page)
    try:
        done = _Unfolding(doc, page).write()
        good = done and _alike(look, _look(doc[number]))
    except Exception:  # an odd piece: the page stays as it was
        good = False
    if not good:
        for key, _kind, value in before:
            doc.xref_set_key(page.xref, key, value)
        doc[number]  # (read again)
    return good


def _look(page):
    letters = "".join(sorted(page.get_text().replace("\n", "").replace(" ", "")))
    return letters, page.get_pixmap(dpi=SAME_DPI, annots=False)


def _alike(one, other) -> bool:
    if one[0] != other[0]:
        return False
    before, after = one[1], other[1]
    if (before.width, before.height, before.n) != (after.width, after.height, after.n):
        return False
    if before.samples == after.samples:
        return True
    return all(
        abs(a - b) <= SAME_ENOUGH for a, b in zip(before.samples, after.samples, strict=True)
    )


class _Unfolding:
    def __init__(self, doc, page) -> None:
        import pymupdf
        from pymupdf import mupdf

        self.doc, self.page, self.mupdf = doc, page, mupdf
        self.pdf = pymupdf._as_pdf_document(doc)
        self.count = 0
        holder = mupdf.pdf_load_object(self.pdf, page.xref)
        now = mupdf.pdf_dict_get_inheritable(holder, mupdf.pdf_new_name("Resources"))
        # A copy: other pages may use the same ones.
        self.resources = mupdf.pdf_copy_dict(now)
        self.kinds: dict[str, object] = {}
        self.written: set[str] = set()  # the pieces that are in the page now

    def write(self) -> bool:
        data = self.page.read_contents()
        for _level in range(MOST_LEVELS):
            data, found = self._once(data)
            if not found:
                break
        if not self.count:
            return False
        used = {value for *_at, kind, value in pdf_content.tokens(data) if kind == "operand"}
        for name in self.written:
            if b"/" + name.encode("latin-1", "replace") not in used:
                self.mupdf.pdf_dict_dels(self._kind("XObject"), name)
        doc, page = self.doc, self.page
        place = self.mupdf.pdf_add_object(self.pdf, self.resources)
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, data, compress=True)
        doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
        doc.xref_set_key(page.xref, "Resources", f"{self.mupdf.pdf_to_num(place)} 0 R")
        return True

    def _kind(self, name: str):
        """One kind of the page's resources (fonts…), ready to be added to."""
        if name not in self.kinds:
            now = self.mupdf.pdf_dict_gets(self.resources, name)
            own = (
                self.mupdf.pdf_copy_dict(now)
                if self.mupdf.pdf_is_dict(now)
                else self.mupdf.pdf_new_dict(self.pdf, 4)
            )
            self.mupdf.pdf_dict_puts(self.resources, name, own)
            self.kinds[name] = own
        return self.kinds[name]

    def _once(self, data: bytes) -> tuple[bytes, bool]:
        """The content with the pieces it names written in it (the ones inside
        them, the next time)."""
        out, last, name, found = [], 0, None, False
        begun = 0
        dressed = False  # drawn with something of its own: see-through, mixed…
        for start, end, kind, value in pdf_content.tokens(data):
            if kind == "operand":
                name, begun = value, start
                continue
            if value == b"gs":
                dressed = True
            if value == b"Do" and name is not None and name.startswith(b"/"):
                piece = self._piece(name[1:].decode("latin-1"), dressed)
                if piece is not None:
                    out += [data[last:begun], piece]
                    last, found = end, True
            name = None
        return b"".join([*out, data[last:]]), found

    def _piece(self, name: str, dressed: bool) -> bytes | None:
        mupdf = self.mupdf
        form = mupdf.pdf_dict_gets(self._kind("XObject"), name)
        if self.count >= MOST_PIECES or not mupdf.pdf_is_stream(form):
            return None

        def get(key: str, of=form):
            return mupdf.pdf_dict_gets(of, key)

        if mupdf.pdf_to_name(get("Subtype")) != "Form":
            return None
        # A layer, a tagged piece or one mixed as a whole is not the same loose.
        if get("OC").m_internal or get("StructParents").m_internal or get("Ref").m_internal:
            return None
        if get("Group").m_internal and dressed:
            return None
        body = self.doc.xref_stream(mupdf.pdf_to_num(form))
        resources = get("Resources")
        names: dict[tuple[str, bytes], bytes] = {}
        if mupdf.pdf_is_dict(resources):
            if mupdf.pdf_dict_len(get("Pattern", resources)):
                return None  # they are laid out from the corner of the piece
            if get("Group").m_internal and mupdf.pdf_dict_len(get("ExtGState", resources)):
                return None
            for kind in set(_NAMED.values()):
                self._bring(kind, get(kind, resources), names)
        self.count += 1
        self.written.add(name)
        text = _renamed(body, names)
        matrix = [mupdf.pdf_array_get_real(get("Matrix"), at) for at in range(6)]
        if not get("Matrix").m_internal:
            matrix = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        box = [mupdf.pdf_array_get_real(get("BBox"), at) for at in range(4)]
        x, y = min(box[0], box[2]), min(box[1], box[3])
        wide, tall = abs(box[2] - box[0]), abs(box[3] - box[1])
        corner = " ".join(pdf_content.number(value) for value in (x, y, wide, tall))
        return (
            b" q "
            + pdf_content.matrix_text(tuple(matrix)).encode()
            + b" cm\n"
            + f"{corner} re W n\n".encode()
            + text
            + b"\nQ "
        )

    def _bring(self, kind: str, there, names: dict) -> None:
        """The fonts, pictures… of a piece among the page's, with new names."""
        mupdf = self.mupdf
        for at in range(mupdf.pdf_dict_len(there) if mupdf.pdf_is_dict(there) else 0):
            old = mupdf.pdf_to_name(mupdf.pdf_dict_get_key(there, at))
            new = f"Pz{self.count}{kind[:2]}{at}"
            own = self._kind(kind)
            mupdf.pdf_dict_puts(own, new, mupdf.pdf_dict_get_val(there, at))
            names[(kind, b"/" + old.encode("latin-1", "replace"))] = b"/" + new.encode()


def _renamed(body: bytes, names: dict[tuple[str, bytes], bytes]) -> bytes:
    """The content of a piece, naming what it uses as the page does now. What
    it opens and does not close would spoil the rest: then it is not used."""
    out, last, depth, texts = [], 0, 0, 0
    operands: list[tuple[int, int, bytes]] = []
    for start, end, kind, value in pdf_content.tokens(body):
        if kind == "operand":
            operands.append((start, end, value))
            continue
        if value == b"BI" and names:
            picture = body[start:end].split(b"ID", 1)[0]
            if any(kind == "ColorSpace" and old in picture for kind, old in names):
                raise pdf_content.ContentError("a picture with a colour of the piece")
        depth += (value == b"q") - (value == b"Q")
        texts += (value == b"BT") - (value == b"ET")
        if depth < 0:
            raise pdf_content.ContentError("a piece that closes what it did not open")
        where = _NAMED.get(value)
        named = [one for one in operands if one[2].startswith(b"/")]
        if where and named:
            at, to, old = named[-1]
            if where != "Properties" or len(named) == 2:
                new = names.get((where, old))
                if new and old not in _PLAIN_COLOURS:
                    out += [body[last:at], new]
                    last = to
        operands = []
    if depth or texts:
        raise pdf_content.ContentError("a piece that does not close what it opened")
    return b"".join([*out, body[last:]])
