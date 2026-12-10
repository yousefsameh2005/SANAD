"""Test a corpus-based line repair heuristic.

Idea:
- Build a vocabulary of tokens that appear intact somewhere in the document.
- At a line boundary with no whitespace, test whether
  `last_token_of_prev + first_token_of_next` is in the vocabulary.
  If yes, the word was split across lines -> join with no space.
  If no, it is a normal word boundary -> join with a space.

We measure how many boundaries are classified each way.
"""

from __future__ import annotations

import re
from collections import Counter

from app.ingest.pdf import read_pdf

PDF_PATH = r"D:\Graduation Project\Data\القانون المدني.pdf"

TOKEN_RE = re.compile(r"[\u0600-\u06FF]+")
BOUNDARY_STRIP = " \t\u00A0"


def tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text)


def main() -> None:
    doc = read_pdf(PDF_PATH)
    vocab = Counter(tokens(doc.full_text))
    print(f"vocabulary size: {len(vocab)}")

    # Check a few known split words
    for word in ["لهذه", "لاحق", "أبنية", "يوجد", "فبمقتضى"]:
        print(f"  {word!r} in vocab: {vocab.get(word, 0)}")

    # Analyze all line boundaries inside the document
    lines = doc.full_text.split("\n")
    merge_candidates = 0
    space_candidates = 0
    examples_merge = []
    examples_space = []

    for prev, nxt in zip(lines, lines[1:]):
        if not prev.strip() or not nxt.strip():
            continue
        # skip boundaries already separated by whitespace
        if prev.endswith((" ", "\t")) or nxt.startswith((" ", "\t")):
            continue
        prev_tokens = tokens(prev)
        next_tokens = tokens(nxt)
        if not prev_tokens or not next_tokens:
            continue
        joined = prev_tokens[-1] + next_tokens[0]
        if joined in vocab:
            merge_candidates += 1
            if len(examples_merge) < 15:
                examples_merge.append((prev_tokens[-1], next_tokens[0], joined))
        else:
            space_candidates += 1
            if len(examples_space) < 15:
                examples_space.append((prev_tokens[-1], next_tokens[0], joined))

    print(f"\nno-whitespace boundaries:")
    print(f"  merge (joined word in vocab): {merge_candidates}")
    print(f"  space (joined word not found): {space_candidates}")

    print("\n=== MERGE EXAMPLES ===")
    for a, b, joined in examples_merge:
        print(f"  {a!r} + {b!r} -> {joined!r}")

    print("\n=== SPACE EXAMPLES ===")
    for a, b, joined in examples_space:
        print(f"  {a!r} + {b!r} -> {joined!r}")


if __name__ == "__main__":
    main()
