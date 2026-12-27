"""Finds personal data in a PDF, by kind, to cover it («Tapar datos», task V.6).

DNI and NIE, telephones, e-mail addresses, bank accounts, cards, Social
Security numbers and the tax numbers of companies. Whatever carries check
digits is checked (the letter of a DNI, the two digits of an IBAN, the last
digit of a card…): a number that passes is ``sure``. One that looks like it and
does not pass is given too, with why (``doubt``), so that the person decides:
it may be a mistake in the document, a badly read scan or just another number.

Nothing here leaves the computer, and nothing is covered: the window shows
what was found and the person says what goes.
"""

import re
from array import array
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from app.core.search import (
    BOUNDARY_LINES,
    CONTEXT_CHARS,
    DEFAULT_OPTIONS,
    PageText,
    SearchHit,
    _boundary,
    _line_rects,
    _readable,
    _stream,
    find_across_pages,
    find_in_page,
    prepare_query,
)

ID = "id"  # DNI, NIE and the other tax numbers of a person
PHONE = "phone"
EMAIL = "email"
ACCOUNT = "account"  # IBAN, or a Spanish account written the old way
CARD = "card"
SOCIAL = "social"  # Spanish Social Security
COMPANY = "company"  # CIF
TEXT = "text"  # the words the person typed
KINDS = (ID, PHONE, EMAIL, ACCOUNT, CARD, SOCIAL, COMPANY)

# Why something is not ``sure``.
NOT_CHECKED = "check"  # its letter or its check digits do not match
NO_LETTER = "no_letter"  # it is called a DNI, and has no letter
TWO_LINES = "two_lines"  # a telephone that begins on one line and ends on the next


@dataclass(frozen=True)
class DataHit(SearchHit):
    """A datum found: a search result (page, boxes, the text around it) with
    what it is. ``value`` is the same however it is written, to group it."""

    kind: str = TEXT
    value: str = ""
    doubt: str = ""

    @property
    def sure(self) -> bool:
        return not self.doubt

    def areas(self) -> list[tuple[int, tuple]]:
        """What to cover: (page, box) for each line it is on."""
        return [(self.page, tuple(box)) for box in self.rects] + [
            (self.page + 1, tuple(box)) for box in self.next_rects
        ]


# ---- the checks ----------------------------------------------------------

_DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"

# Letters of an IBAN in each country (the registry of SWIFT). A country that is
# not here is not looked for.
_IBAN_LENGTHS = {
    **{"AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22},
    **{"BH": 22, "BR": 29, "BY": 28, "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22},
    **{"DK": 18, "DO": 28, "EE": 20, "EG": 29, "ES": 24, "FI": 18, "FO": 18, "FR": 27},
    **{"GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28, "HR": 21, "HU": 28},
    **{"IE": 22, "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20},
    **{"LB": 28, "LC": 32, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "LY": 25, "MC": 27},
    **{"MD": 24, "ME": 22, "MK": 19, "MR": 27, "MT": 31, "MU": 30, "NL": 18, "NO": 15},
    **{"PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22, "SA": 24},
    **{"SC": 31, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "ST": 25, "SV": 28, "TL": 23},
    **{"TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20},
}


def dni_letter(number: int) -> str:
    return _DNI_LETTERS[number % 23]


def is_id(value: str) -> bool:
    """Whether the letter of a DNI, a NIE or a K, L or M tax number is right."""
    if re.fullmatch(r"\d{8}[A-Z]", value):
        return dni_letter(int(value[:8])) == value[8]
    if re.fullmatch(r"[XYZ]\d{7}[A-Z]", value):
        return dni_letter(int(str("XYZ".index(value[0])) + value[1:8])) == value[8]
    if re.fullmatch(r"[KLM]\d{7}[A-Z]", value):
        return dni_letter(int(value[1:8])) == value[8]
    return False


def is_company(value: str) -> bool:
    """Whether the control letter or digit of a CIF is right."""
    if not re.fullmatch(r"[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]", value):
        return False
    digits = [int(digit) for digit in value[1:8]]
    total = sum(digits[1::2]) + sum(sum(divmod(2 * digit, 10)) for digit in digits[::2])
    control = (10 - total % 10) % 10
    letter = "JABCDEFGHI"[control]
    if value[0] in "PQRSNW":
        return value[8] == letter
    if value[0] in "ABEH":
        return value[8] == str(control)
    return value[8] in (str(control), letter)


def is_iban(value: str) -> bool:
    if _IBAN_LENGTHS.get(value[:2]) != len(value) or not re.fullmatch(
        r"[A-Z]{2}\d{2}[A-Z0-9]+", value
    ):
        return False
    turned = value[4:] + value[:4]
    return int("".join(str(int(letter, 36)) for letter in turned)) % 97 == 1


def is_old_account(value: str) -> bool:
    """A Spanish account without IBAN: bank, branch, two check digits, number."""
    if not re.fullmatch(r"\d{20}", value) or value[:4] == "0000":
        return False

    def control(digits: str) -> int:
        weights = (1, 2, 4, 8, 5, 10, 9, 7, 3, 6)
        left = 11 - sum(int(d) * w for d, w in zip(digits, weights, strict=True)) % 11
        return {10: 1, 11: 0}.get(left, left)

    return value[8:10] == f"{control('00' + value[:8])}{control(value[10:])}"


def _card_prefix(value: str) -> bool:
    """Whether a number begins, and is as long, as those of some card."""
    size, two, four = len(value), int(value[:2]), int(value[:4])
    return (
        (value[0] == "4" and size in (13, 16, 19))
        or (size == 16 and (51 <= two <= 55 or 2221 <= four <= 2720 or two == 35))
        or (size == 15 and two in (34, 37))
        or (size == 14 and (two in (36, 38, 39) or 300 <= int(value[:3]) <= 305))
        or (16 <= size <= 19 and (two in (50, 60, 62, 64, 65, 67) or two in (56, 57, 58, 63)))
    )


def is_card(value: str) -> bool:
    if not re.fullmatch(r"\d{13,19}", value) or not _card_prefix(value):
        return False
    digits = [int(digit) for digit in reversed(value)]
    total = sum(digits[::2]) + sum(sum(divmod(2 * digit, 10)) for digit in digits[1::2])
    return total % 10 == 0 and len(set(value)) > 1


def is_social(value: str) -> bool:
    if not re.fullmatch(r"\d{12}", value):
        return False
    province, number, control = value[:2], int(value[2:10]), int(value[10:])
    if not (1 <= int(province) <= 53 or province == "66"):
        return False
    whole = int(province) * 10_000_000 + number if number < 10_000_000 else int(value[:10])
    return whole % 97 == control


# ---- where they are ------------------------------------------------------
# On the text of the page with one space between words and "\n" where a line ends.

_DASH = r"\-‐‑–"
_SEP = rf"[ .{_DASH}]"  # what separates the groups of a number
# Not in the middle of a longer number, code or word.
_START = rf"(?<![\w@])(?<!\d[.,/{_DASH}])"
_STOP = rf"(?![\w@])(?![.,/{_DASH}]\d)"

_EMAIL = re.compile(
    # The address, whole or cut after the @.
    r"(?<![\w.+%\-])[\w.%+\-']*[\w%+\-]@\n?"
    # The domain; cut after a dot only if it would not be one otherwise.
    r"(?:[^\W_](?:[\w\-]*[^\W_])?(?:\.[^\W_](?:[\w\-]*[^\W_])?)*\.[^\W\d_]{2,}"
    r"|[^\W_](?:[\w\-]*[^\W_])?(?:\.[^\W_](?:[\w\-]*[^\W_])?)*\.\n[^\W\d_]{2,})(?![\w@])"
)
_DNI = re.compile(
    rf"{_START}(?<![XYZxyz][.{_DASH}])(\d{{7,8}}|\d{{1,2}}[. ]\d{{3}}[. ]\d{{3}})"
    rf"([ .{_DASH}]?(?: ?[{_DASH}] ?)?\n?)([A-Za-z])(?!\w)"
)
_NIE = re.compile(
    rf"{_START}([XYZKLMxyzklm])([ .{_DASH}]?)(0?\d{{7}}|\d\.\d{{3}}\.\d{{3}})"
    rf"([ .{_DASH}]?)([A-Za-z])(?!\w)"
)
_NO_LETTER = re.compile(
    r"(?<!\w)(?:d\.? ?n\.? ?i\.?|n\.? ?i\.? ?f\.?)(?: ?/ ?n\.? ?i\.? ?[ef]\.?)?"
    r"(?: ?(?:n[.º°o]*|núm(?:ero|\.)?|número))?[ :.\n]{0,3}"
    rf"(\d{{8}}|\d{{1,2}}\.\d{{3}}\.\d{{3}}){_STOP}(?! ?[{_DASH}]? ?[A-Za-z](?!\w))",
    re.IGNORECASE,
)
_COMPANY = re.compile(
    rf"{_START}([ABCDEFGHJNPQRSUVW])([ .{_DASH}]?)(\d{{7}}|\d{{2}}\.\d{{3}}\.\d{{2}})"
    rf"([ .{_DASH}]?)([0-9A-J])(?!\w)(?![.,/]\d)"
)
# «B-12.345.678»: the last digit is the control one.
_COMPANY_DOTS = re.compile(
    rf"{_START}([ABCDEFGHJNPQRSUVW])[ .{_DASH}]?(\d{{2}}\.\d{{3}}\.\d{{3}}){_STOP}"
)
_IBAN = re.compile(rf"(?<!\w)([A-Za-z]{{2}})[ {_DASH}]?(\d{{2}})(?=[ {_DASH}\n]?[A-Za-z0-9])")
_OLD_ACCOUNT = re.compile(
    rf"{_START}\d{{4}}([ {_DASH}/\n]?)\d{{4}}([ {_DASH}/\n]?)\d{{2}}([ {_DASH}/\n]?)"
    rf"(?:\d{{10}}|\d{{2}}[ \n]\d{{4}}[ \n]\d{{4}}){_STOP}"
)
_CARD = re.compile(
    rf"{_START}(?:\d{{13,19}}|\d{{4}}([ {_DASH}\n])\d{{4}}[ {_DASH}\n]\d{{4}}[ {_DASH}\n]\d{{4}}"
    rf"(?:[ {_DASH}\n]\d{{1,3}})?|\d{{4}}[ {_DASH}\n]\d{{6}}[ {_DASH}\n]\d{{4,5}}){_STOP}"
)
_SOCIAL = re.compile(
    rf"{_START}\d{{2}}([ /{_DASH}\n]?)\d{{7,8}}([ /{_DASH}\n]?)\d{{2}}(?![\w@])(?![.,/]\d)"
)
# Nine digits of a Spanish telephone, in the ways people group them.
_NATIONAL = (
    r"(?:[6789]\d{8}"
    r"|[6789]\d{2}S\d{3}S\d{3}|[6789]\d{2}S\d{2}S\d{2}S\d{2}|[6789]\d{2}S\d{6}"
    r"|[89]\dS\d{3}S\d{2}S\d{2}|[89]\dS\d{7}|[89]\dS\d{3}S\d{4}"
    r"|\([89]\d{1,2}\) ?\d{2,3}S?\d{2,3}S?\d{2,3})"
)
_PHONE = re.compile(
    r"(?<![\w@+])(?<!\d[.,/\-])(?:(?:\+|00)34S?|\((?:\+|00)34\) ?)?".replace("S", _SEP)
    + _NATIONAL.replace("S", _SEP)
    + r"(?![\w@])(?![.,/\-]\d)(?! ?(?:€|euros?\b|eur\b|%))",
    re.IGNORECASE,
)
_PHONE_TWO_LINES = re.compile(
    r"(?<![\w@+])(?<!\d[.,/\-])(?:(?:\+|00)34\s?)?[67]\d{2}\s\d{3}\s\d{3}(?![\w@])(?![.,/\-]\d)"
    r"|(?<![\w@+])(?<!\d[.,/\-])(?:(?:\+|00)34\s?)?[6789]\d{2}\s\d{2}\s\d{2}\s\d{2}(?![\w@])"
    r"(?![.,/\-]\d)"
)
# From another country: with its + always, and between 8 and 15 digits.
_FOREIGN_PHONE = re.compile(
    rf"(?<![\w@+])\+1{_SEP}?\(?\d{{3}}\)?{_SEP}?\d{{3}}{_SEP}?\d{{4}}(?![\w@])"
    rf"|(?<![\w@+])\+[1-9]\d{{0,2}}(?:{_SEP}?\(\d{{1,4}}\))?(?:{_SEP}?\d){{6,13}}(?![\w@])"
)


@dataclass(frozen=True)
class _Found:
    start: int
    end: int
    kind: str
    value: str
    doubt: str = ""


def _plain(piece: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", piece).upper()


def _emails(text: str) -> Iterator[_Found]:
    for match in _EMAIL.finditer(text):
        yield _Found(match.start(), match.end(), EMAIL, match[0].replace("\n", "").lower())


def _ids(text: str) -> Iterator[_Found]:
    for match in _NIE.finditer(text):
        first, gap, number, _gap, letter = match.groups()
        digits = _plain(number)
        value = first.upper() + digits[-7:] + letter.upper()
        if len(digits) == 8 and digits[0] != "0":
            continue
        if is_id(value):
            yield _Found(match.start(), match.end(), ID, value)
        elif first in "XYZ" and gap != " " and letter.isupper():
            yield _Found(match.start(), match.end(), ID, value, NOT_CHECKED)
    for match in _DNI.finditer(text):
        number, between, letter = match.groups()
        value = _plain(number).zfill(8) + letter.upper()
        apart = " " in between or "\n" in between
        spaced = " " in number
        # A letter on its own after a number («12345678 y…») is another word.
        if apart and "-" not in between and not letter.isupper():
            continue
        if is_id(value):
            yield _Found(match.start(), match.end(), ID, value)
        elif not apart and not spaced and len(_plain(number)) == 8:
            yield _Found(match.start(), match.end(), ID, value, NOT_CHECKED)
    for match in _NO_LETTER.finditer(text):
        yield _Found(match.start(1), match.end(1), ID, _plain(match[1]).zfill(8), NO_LETTER)


def _companies(text: str) -> Iterator[_Found]:
    for pattern in (_COMPANY, _COMPANY_DOTS):
        for match in pattern.finditer(text):
            value = _plain(match[0])
            if is_company(value):
                yield _Found(match.start(), match.end(), COMPANY, value)
            elif " " not in match[0]:
                yield _Found(match.start(), match.end(), COMPANY, value, NOT_CHECKED)


def _accounts(text: str) -> Iterator[_Found]:
    for match in _IBAN.finditer(text):
        size = _IBAN_LENGTHS.get(match[1].upper())
        if size is None:
            continue
        # As many letters and digits as an account of that country has,
        # skipping what separates its groups.
        letters, at = 4, match.end()
        while at < len(text) and letters < size:
            if text[at].isalnum() and text[at].isascii():
                letters += 1
            elif text[at] not in " -‐‑–.\n" or not text[at - 1].isalnum():
                break
            at += 1
        value = _plain(text[match.start() : at])
        if letters < size or (at < len(text) and text[at].isalnum()):
            continue
        # With the two first digits wrong, the account itself may be right.
        if is_iban(value) or (value[:2] == "ES" and is_old_account(value[4:])):
            yield _Found(match.start(), at, ACCOUNT, value)
        elif sum(letter.isdigit() for letter in value[4:]) >= (
            20 if value[:2] == "ES" else (size - 4) * 2 // 3
        ):
            yield _Found(match.start(), at, ACCOUNT, value, NOT_CHECKED)
    for match in _OLD_ACCOUNT.finditer(text):
        value = _plain(match[0])
        if is_old_account(value):
            yield _Found(match.start(), match.end(), ACCOUNT, value)
        elif all(gap and gap != "\n" for gap in match.groups()):
            yield _Found(match.start(), match.end(), ACCOUNT, value, NOT_CHECKED)


def _cards(text: str) -> Iterator[_Found]:
    for match in _CARD.finditer(text):
        value = _plain(match[0])
        if is_card(value):
            yield _Found(match.start(), match.end(), CARD, value)
        elif _card_prefix(value) and "\n" not in match[0] and len(value) == 16:
            yield _Found(match.start(), match.end(), CARD, value, NOT_CHECKED)


def _socials(text: str) -> Iterator[_Found]:
    for match in _SOCIAL.finditer(text):
        digits = _plain(match[0])
        value = digits if len(digits) == 12 else digits[:2] + "0" + digits[2:]
        first, second = match.groups()
        if is_social(value) and (len(digits) == 12 or (first and second)):
            yield _Found(match.start(), match.end(), SOCIAL, value)
        elif first == second == "/":
            yield _Found(match.start(), match.end(), SOCIAL, value, NOT_CHECKED)


def _phones(text: str) -> Iterator[_Found]:
    for match in _PHONE.finditer(text):
        value = _plain(match[0])[-9:]
        if len(re.sub(r"^(00)?34(?=\d{9}$)", "", _plain(match[0]))) != 9:
            continue
        if value[0] in "89" and value[1] == "0" and value[2] not in "012356789":
            continue
        yield _Found(match.start(), match.end(), PHONE, value)
    for match in _FOREIGN_PHONE.finditer(text):
        digits = _plain(match[0])
        if 8 <= len(digits) <= 15:
            yield _Found(match.start(), match.end(), PHONE, "+" + digits)
    for match in _PHONE_TWO_LINES.finditer(text):
        if "\n" in match[0]:
            value = _plain(match[0])[-9:]
            yield _Found(match.start(), match.end(), PHONE, value, TWO_LINES)


# In order: when two fight for the same letters, the first keeps them.
_FINDERS: tuple[Callable[[str], Iterator[_Found]], ...] = (
    _emails,
    _accounts,
    _cards,
    _socials,
    _ids,
    _companies,
    _phones,
)


def find_in_text(text: str) -> list[_Found]:
    """What there is in ``text`` (lines end with "\\n"), in order. Two never
    share letters: what passes its check goes before what does not."""
    found = [one for finder in _FINDERS for one in finder(text)]
    kept: list[_Found] = []
    taken: set[int] = set()
    for one in sorted(found, key=lambda one: bool(one.doubt)):  # (keeps their order)
        letters = range(one.start, one.end)
        if taken.isdisjoint(letters):
            taken.update(letters)
            kept.append(one)
    return sorted(kept, key=lambda one: one.start)


def _hits(text: PageText, page: int) -> list[tuple[DataHit, list[int]]]:
    """What there is in the letters of a page, each with its letters."""
    stream, source = _stream(text, True, False)
    lined = "".join(
        "\n" if letter == -1 else char for char, letter in zip(stream, source, strict=True)
    )
    hits = []
    for one in find_in_text(lined):
        letters = [n for n in source[one.start : one.end] if n >= 0 and not text.chars[n].isspace()]
        if letters:
            hits.append((_data_hit(text, source, one, page, letters), letters))
    return hits


def _data_hit(text: PageText, source: array, one: _Found, page: int, letters) -> DataHit:
    return DataHit(
        page=page,
        rects=_line_rects(text, letters),
        before=_readable(text, source, one.start - CONTEXT_CHARS, one.start),
        match=_readable(text, source, one.start, one.end),
        after=_readable(text, source, one.end, one.end + CONTEXT_CHARS),
        kind=one.kind,
        value=one.value,
        doubt=one.doubt,
    )


def data_in_page(
    text: PageText,
    page: int = 0,
    following: PageText | None = None,
    before: PageText | None = None,
) -> list[DataHit]:
    """The personal data of a page, in reading order; with ``following`` (the
    next page), also what begins at the end of one and ends on the other."""
    hits = [hit for hit, _letters in _hits(text, page)]
    if following is None or not len(text) or not len(following):
        return hits
    boundary = _boundary(text, following, BOUNDARY_LINES, True, before)
    if boundary is None:
        return hits
    joint, seam = boundary
    for hit, letters in _hits(joint, page):
        if hit.doubt or not letters[0] < seam <= letters[-1]:
            continue
        rects = _line_rects(joint, [n for n in letters if n < seam])
        next_rects = _line_rects(joint, [n for n in letters if n >= seam])
        hits.append(
            DataHit(
                page,
                rects,
                hit.before,
                hit.match,
                hit.after,
                next_rects,
                kind=hit.kind,
                value=hit.value,
            )
        )
    return hits


def _overlap(one, other) -> bool:
    return (
        min(one[2], other[2]) - max(one[0], other[0]) > 0.5
        and min(one[3], other[3]) - max(one[1], other[1]) > 0.5
    )


def words_in_page(
    query: str,
    text: PageText,
    page: int = 0,
    following: PageText | None = None,
    before: PageText | None = None,
    pdf_page=None,
) -> list[DataHit]:
    """Where the words the person typed are, with the rules of «Buscar». With
    ``pdf_page``, also what only the engine's own search finds: what is
    covered must never be less than what could be found."""
    value = prepare_query(query)
    if not value:
        return []
    found = find_in_page(text, query, DEFAULT_OPTIONS, page)
    if pdf_page is not None:
        known = [rect for hit in found for rect in hit.rects]
        for rect in pdf_page.search_for(query.strip()):
            seen = (rect * pdf_page.rotation_matrix).normalize()
            box = (seen.x0, seen.y0, seen.x1, seen.y1)
            if not any(_overlap(box, rect) for rect in known):
                found.append(SearchHit(page, (box,), "", query.strip(), ""))
    if following is not None:
        found += find_across_pages(text, following, query, DEFAULT_OPTIONS, page, before)
    return [
        DataHit(
            hit.page,
            hit.rects,
            hit.before,
            hit.match,
            hit.after,
            hit.next_rects,
            kind=TEXT,
            value=value,
        )
        for hit in found
    ]


def find_data(doc, query: str = "") -> Iterator[tuple[int, list[DataHit]]]:
    """(page, what it has) for every page of an open PyMuPDF document."""
    from app.core.search import read_page_text

    before, text = None, read_page_text(doc[0]) if doc.page_count else None
    for number in range(doc.page_count):
        following = read_page_text(doc[number + 1]) if number + 1 < doc.page_count else None
        yield number, page_data(query, text, number, following, before, doc[number])
        before, text = text, following


def page_data(query, text, number, following=None, before=None, pdf_page=None) -> list[DataHit]:
    """All that is looked for in a page: the words typed and the personal data."""
    words = words_in_page(query, text, number, following, before, pdf_page) if query else []
    return words + data_in_page(text, number, following, before)
