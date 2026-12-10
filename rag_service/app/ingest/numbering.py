"""Resolve an article number that may be stored with reversed digits.

Several Arabic legal PDFs print the number left-to-right while the text layer
stores it right-to-left, so ``12`` arrives as ``21`` and ``10`` as ``01``.
The correct value is the one that continues a strictly increasing sequence:

- greater than the last accepted number,
- within the statute's article range,
- no further than a small jump (a larger jump means the regex matched a body
  cross-reference such as "المادة 159", not a heading).

The raw value is tried first, then its digit reversal.
"""

from __future__ import annotations

from typing import Optional


def resolve_sequence_number(
    raw: str,
    last: int,
    *,
    max_value: int,
    max_jump: int = 4,
) -> Optional[int]:
    """Return the number that continues ``last``, or ``None``."""
    digits = "".join(character for character in raw if character.isdigit())
    if not digits:
        return None

    for value in (int(digits), int(digits[::-1])):
        if last < value <= max_value and value <= last + max_jump:
            return value
    return None
