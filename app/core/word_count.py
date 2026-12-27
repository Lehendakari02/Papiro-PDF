"""«Contar palabras»: how many words and letters a text has (task V.15).

As Word counts them: a word is what lies between two spaces. What is not
writing (the dots of an index, the bullet of a list) is not a word.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

WORDS_A_MINUTE = 230  # reading at a usual pace


@dataclass(frozen=True)
class Count:
    words: int = 0
    letters: int = 0  # with the spaces between words
    letters_alone: int = 0  # without them
    paragraphs: int = 0

    @property
    def minutes(self) -> int:
        """About how long it takes to read (0: nothing to read)."""
        return math.ceil(self.words / WORDS_A_MINUTE)


def count(text: str) -> Count:
    words = [word for word in text.split() if any(char.isalnum() for char in word)]
    lines = [line for line in text.splitlines() if line.strip()]
    return Count(
        words=len(words),
        letters=sum(len(" ".join(line.split())) for line in lines),
        letters_alone=sum(len(word) for word in text.split()),
        paragraphs=len(lines),
    )
