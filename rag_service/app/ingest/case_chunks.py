"""Turn M1 page/block output into Case RAG chunks.

Rules
-----
1. Chunking never crosses a page boundary. A citation must point at one page
   and one bbox, so a clause that continues on the next page becomes a new
   chunk there. This keeps highlighting honest.
2. Three chunk types:
   - `CLAUSE`  — starts with a clause marker ("البند الخامس:", "المادة 12:").
   - `SECTION` — starts with a short heading ("عقد بيع ابتدائي") and absorbs
     the unmarked blocks that follow, up to the first clause.
   - `PAGE`    — a free block outside any heading or clause (a signature line,
     "الموكل:", "المنبِّه:").
3. Metadata is injected by the caller, never read from the document. `M1`
   output does not carry `organization_id` or `case_id`; authorization data
   must come from the authenticated pipeline, not from the file being read.
4. `filter_authorized_chunks` is mandatory before retrieval. `case_id` alone is
   not authorization: the filter must also name authorized document versions
   or document ids (see `RetrievalAuthFilter`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple
from uuid import UUID

from app.shared.enums.statuses import CorpusType
from app.shared.schemas.auth import RetrievalAuthFilter
from app.shared.schemas.documents import BBox
from app.shared.schemas.member1 import Member1Output, PageOutput, TextBlockOutput

MAX_CHUNK_CHARS = 700
MAX_HEADING_WORDS = 8

CLAUSE_LABEL_RE = re.compile(
    r"^(?P<label>(?:البند|المادة|الماده)\s+[^:：\n]{1,25}?)\s*[:：]"
)
CLAUSE_PREFIX_RE = re.compile(r"^(?P<label>(?:البند|المادة|الماده)\s+\S{1,20})")
# A signature / issuer line ends the operative text and must not be glued to
# the last clause. The role word sits between "توقيع" and the colon
# ("توقيع البائع: ..."), so allow a short run of characters.
STANDALONE_RE = re.compile(
    r"^(?:توقيع|الموكل|المُنبِّه|المُنبِه|المنبِّه|المنبه|المحامي)"
    r"[^:：\n]{0,30}[:：]"
)
HEADING_FORBIDDEN_ENDINGS = (".", ":", "،", ";")

CHUNK_CLAUSE = "CLAUSE"
CHUNK_SECTION = "SECTION"
CHUNK_PAGE = "PAGE"
CHUNK_ENTITY = "ENTITY"
CHUNK_FINDING = "FINDING"


@dataclass(frozen=True)
class CaseChunk:
    chunk_id: str
    organization_id: UUID
    case_id: UUID
    document_id: UUID
    version_id: UUID
    document_type: str
    chunk_type: str
    content: str
    page_number: int
    start_char: int
    end_char: int
    bbox: Optional[BBox]
    section_title: Optional[str]
    clause_label: Optional[str]
    document_name: Optional[str] = None

    def to_record(self) -> Dict[str, object]:
        """JSON-ready record for later embedding / storage."""
        return {
            "chunk_id": self.chunk_id,
            "corpus_type": CorpusType.CASE.value,
            "organization_id": str(self.organization_id),
            "case_id": str(self.case_id),
            "document_id": str(self.document_id),
            "version_id": str(self.version_id),
            "document_type": self.document_type,
            "chunk_type": self.chunk_type,
            "content": self.content,
            "page_number": self.page_number,
            "start_char": self.start_char,
            "end_char": self.end_char,
            "bbox": self.bbox.model_dump(mode="json") if self.bbox else None,
            "section_title": self.section_title,
            "clause_label": self.clause_label,
            "document_name": self.document_name,
        }


@dataclass
class _Unit:
    kind: str
    blocks: List[TextBlockOutput]
    label: Optional[str] = None


def clause_label(text: str) -> Optional[str]:
    match = CLAUSE_LABEL_RE.match(text) or CLAUSE_PREFIX_RE.match(text)
    return match.group("label").strip() if match else None


def is_standalone(text: str) -> bool:
    return bool(STANDALONE_RE.match(text))


def is_heading(text: str, max_words: int = MAX_HEADING_WORDS) -> bool:
    stripped = text.strip()
    if not stripped or len(stripped.split()) > max_words:
        return False
    # "الاسم: محمود" is a labelled field, not a title.
    if ":" in stripped or "：" in stripped:
        return False
    if stripped.endswith(HEADING_FORBIDDEN_ENDINGS):
        return False
    return clause_label(stripped) is None and not is_standalone(stripped)


def _union_bbox(blocks: Sequence[TextBlockOutput]) -> Optional[BBox]:
    boxes = [block.bbox for block in blocks if block.bbox is not None]
    if not boxes:
        return None
    x0 = min(box.x for box in boxes)
    y0 = min(box.y for box in boxes)
    x1 = max(box.x + box.width for box in boxes)
    y1 = max(box.y + box.height for box in boxes)
    return BBox(x=x0, y=y0, width=x1 - x0, height=y1 - y0)


def _split_by_size(blocks: Sequence[TextBlockOutput]) -> List[List[TextBlockOutput]]:
    """Split a long unit at block boundaries so retrieval stays focused."""
    groups: List[List[TextBlockOutput]] = []
    current: List[TextBlockOutput] = []
    length = 0
    for block in blocks:
        added = len(block.text) + (1 if current else 0)
        if current and length + added > MAX_CHUNK_CHARS:
            groups.append(current)
            current = [block]
            length = len(block.text)
        else:
            current.append(block)
            length += added
    if current:
        groups.append(current)
    return groups


def _page_units(page: PageOutput, inherited_title: Optional[str]) -> Tuple[List[_Unit], Optional[str]]:
    """Group one page's blocks into units, and return the page's heading."""
    units: List[_Unit] = []
    current: Optional[_Unit] = None
    page_heading = inherited_title

    def flush() -> None:
        nonlocal current
        if current is not None and current.blocks:
            units.append(current)
        current = None

    for block in page.blocks:
        text = block.text.strip()
        label = clause_label(text)
        if label is not None:
            flush()
            current = _Unit(kind=CHUNK_CLAUSE, blocks=[block], label=label)
        elif is_standalone(text):
            flush()
            current = _Unit(kind=CHUNK_PAGE, blocks=[block])
        elif current is None and is_heading(text):
            # A heading is only recognised at the start of a page (or right
            # after a clause is flushed). Mid-page short lines stay with their
            # unit instead of becoming fake sections.
            flush()
            current = _Unit(kind=CHUNK_SECTION, blocks=[block])
            page_heading = text
        elif current is None:
            flush()
            current = _Unit(kind=CHUNK_PAGE, blocks=[block])
        else:
            current.blocks.append(block)

    flush()
    return units, page_heading


def build_case_chunks(
    document: Member1Output,
    *,
    organization_id: UUID,
    case_id: UUID,
) -> List[CaseChunk]:
    """Build every chunk for one document, in reading order."""
    chunks: List[CaseChunk] = []
    title: Optional[str] = None

    for page in document.pages:
        units, title = _page_units(page, title)
        page_index = 0
        for unit in units:
            for group in _split_by_size(unit.blocks):
                content = "\n".join(block.text for block in group)
                chunks.append(
                    CaseChunk(
                        chunk_id=(
                            f"case:{case_id}:doc:{document.document_id}:"
                            f"p{page.page_number:03d}:c{page_index:03d}"
                        ),
                        organization_id=organization_id,
                        case_id=case_id,
                        document_id=document.document_id,
                        version_id=document.version_id,
                        document_type=document.document_type.value,
                        chunk_type=unit.kind,
                        content=content,
                        page_number=page.page_number,
                        start_char=group[0].start_char or 0,
                        end_char=group[-1].end_char or 0,
                        bbox=_union_bbox(group),
                        section_title=title,
                        clause_label=unit.label,
                    )
                )
                page_index += 1

    return chunks


def filter_authorized_chunks(
    chunks: Sequence[CaseChunk],
    auth: RetrievalAuthFilter,
) -> List[CaseChunk]:
    """Return only chunks the caller is allowed to retrieve.

    Raises if the filter is empty: a `case_id` on its own never authorizes a
    case retrieval.
    """
    auth.validate_not_empty()
    allowed: List[CaseChunk] = []
    for chunk in chunks:
        if chunk.organization_id != auth.organization_id:
            continue
        if auth.case_id is not None and chunk.case_id != auth.case_id:
            continue
        if auth.allows(chunk.document_id, chunk.version_id):
            allowed.append(chunk)
    return allowed
