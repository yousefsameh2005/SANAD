"""Reflow Arabic text extracted from PDFs that break words across lines.

Problem
-------
The Civil Code PDF's text layer ends a visual line in the middle of a word:

    ... لهذ
    ه النصوص ...

so naive line joining produces `لهذ ه`. Joining with no separator fixes that
case but merges genuine word boundaries (`يوجد` + `فبمقتضى`).

Strategy
--------
Build a vocabulary of words that appear intact somewhere in the corpus. At a
line boundary with no whitespace, join with no separator only when
`last_token + first_token` exists in that vocabulary. Otherwise insert a space.

This is corpus-based, deterministic, and does not invent legal text.
"""

from __future__ import annotations

import re
from typing import Iterable, Set

TOKEN_RE = re.compile(r"[\u0600-\u06FF]+")

# Mirrored parentheses around a paragraph number: ") 2 (" -> "(2)".
PARAGRAPH_NUMBER_RE = re.compile(r"\)\s*(\d{1,2})\s*\(")
# Ensure a space after a paragraph marker that touches the following word.
PARAGRAPH_SPACE_RE = re.compile(r"\((\d{1,2})\)(?=[^\s\n])")

MULTISPACE_RE = re.compile(r"[ \t\u00A0]+")


def build_vocabulary(texts: Iterable[str]) -> Set[str]:
    """Collect every Arabic token that appears in the given texts."""
    vocabulary: Set[str] = set()
    for text in texts:
        vocabulary.update(TOKEN_RE.findall(text))
    return vocabulary


def reflow_text(text: str, vocabulary: Set[str]) -> str:
    """Join visual lines into readable paragraphs.

    - Blank lines become paragraph breaks.
    - A line boundary that already carries whitespace becomes a single space.
    - A no-whitespace boundary merges when the concatenated tokens form a
      known word; otherwise it becomes a single space.
    """
    lines = text.split("\n")
    output = ""
    for line in lines:
        stripped = line.strip()
        if not stripped:
            output += "\n\n"
            continue

        if not output or output.endswith("\n\n"):
            output += stripped
            continue

        previous = output.rstrip()
        if not previous:
            output += stripped
            continue

        boundary_has_space = output.endswith((" ", "\t")) or line.startswith(
            (" ", "\t")
        )
        if boundary_has_space:
            output = previous + " " + stripped
            continue

        previous_tokens = TOKEN_RE.findall(previous)
        next_tokens = TOKEN_RE.findall(stripped)
        if previous_tokens and next_tokens:
            merged = previous_tokens[-1] + next_tokens[0]
            if merged in vocabulary:
                output = previous + stripped
                continue

        output = previous + " " + stripped

    output = PARAGRAPH_NUMBER_RE.sub(r"(\1)", output)
    output = PARAGRAPH_SPACE_RE.sub(r"(\1) ", output)
    output = MULTISPACE_RE.sub(" ", output)
    output = re.sub(r" *\n *", "\n", output)
    output = re.sub(r"\n{3,}", "\n\n", output)
    return output.strip()
