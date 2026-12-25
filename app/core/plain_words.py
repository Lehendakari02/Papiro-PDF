"""What people type when they look for a function: whole requests in everyday
words («firmar pdf», «pasar jpg a pdf»), not the names the program uses."""

import re
from functools import lru_cache
from os.path import commonprefix

from app.core.text import normalize_for_search

# How good a request fits, the best first.
EXACT = 0  # the very words of a known request
CLOSE = 1  # every word that matters, but not the same request

_WORD = re.compile(r"[^\W_]+")
_FEWEST_LETTERS = 3  # with less than this typed, any request would fit
_STEM, _ENDING = 4, 2  # «foto» and «fotos», «firmo» and «firmar»: the same word


@lru_cache(maxsize=1024)  # the requests are read again with each letter typed
def _known(request: str) -> tuple[str, ...]:
    return tuple(words_of(request))


def words_of(text: str) -> list[str]:
    return _WORD.findall(normalize_for_search(text))


def that_matter(words: list[str], small: frozenset[str]) -> list[str]:
    """``words`` without «de», «un», «pdf»…; all of them if there is nothing
    else, so that «pdf» alone is still a search."""
    return [word for word in words if word not in small] or words


def _same(typed: str, known: str) -> bool:
    if known.startswith(typed):
        return True  # it may be half written
    if typed.replace("ñ", "n") == known.replace("ñ", "n"):
        return False  # "ñ" is not "n", here as in the documents
    shared = len(commonprefix((typed, known)))
    return shared >= _STEM and max(len(typed), len(known)) - shared <= _ENDING


def fit(query: str, requests: str, small: frozenset[str] = frozenset()) -> int | None:
    """How well ``query`` fits one of ``requests`` (kept in one text, with «;»
    between them): EXACT, CLOSE, or None."""
    typed = words_of(query)
    if sum(map(len, typed)) < _FEWEST_LETTERS:
        return None
    best = None
    for request in requests.split(";"):
        known = list(_known(request))
        if not known:
            continue
        if typed == known:
            return EXACT
        wanted, offered = that_matter(typed, small), that_matter(known, small)
        if all(any(_same(word, other) for other in offered) for word in wanted):
            best = CLOSE
    return best


def most_of(query: str, small: frozenset[str] = frozenset()) -> list[str]:
    """For a long request that nothing fits whole, the shorter ones to try:
    without one of its words («firmar un contrato de trabajo» without
    «trabajo»). Two words are too few to leave one out."""
    words = that_matter(words_of(query), small)
    if len(words) < 3:
        return []
    # The last words are details more often than the first one, the action.
    return [" ".join(words[:place] + words[place + 1 :]) for place in range(len(words) - 1, 0, -1)]
