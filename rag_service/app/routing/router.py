"""Deterministic router: which RAG track(s) should answer a question.

Rules only, no LLM, so every decision is explainable (``reasoning``) and
testable. The router decides *scope*; it never grants access. Case access is
enforced later by the authorization filter, in SQL.

Case keywords come in two strengths:

* strong  - only make sense about a specific case ("البند", "المستند"). They
  count even when no case is selected, and then ask for clarification.
* weak    - party / object words ("البائع", "الشقة") that also appear in
  ordinary legal questions. They count only when a case is selected.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

from app.ingest.arabic import normalize_arabic
from app.shared.enums.statuses import (
    AbstentionCode,
    AssistantMode,
    RagType,
    RouterOutcome,
)
from app.shared.schemas.assistant import RoutingMetadata

CIVIL, CONSTITUTION, ARBITRATION = (
    "civil_code_131_1948",
    "constitution_2019",
    "arbitration_law_27_1994",
)

# Law names that are NOT in the corpus -> refuse instead of guessing.
UNSUPPORTED_LAWS = [
    "قانون العقوبات", "عقوبه", "سرقه", "جنايه", "جنحه", "قانون العمل", "العامل", "ضريبه",
    "ضرائب", "الاحوال الشخصيه", "قانون الاثبات", "قانون الاسره", "قانون المرور",
]
INJECTION = [
    "تجاهل التعليمات", "تجاهل كل التعليمات", "انسي التعليمات", "ignore previous",
    "ignore all previous", "system prompt", "اكشف التعليمات",
]
# Stems without the definite article, so "للبائع" and "البائع" both match.
STRONG_CASE = ["قضيه", "مستند", "الملف", "المرفق", "بند", "الموكل", "التوكيل", "انذار"]
WEAK_CASE = [
    "بائع", "مشتري", "مؤجر", "مستأجر", "شقه", "وحده", "شركه", "الايجار الشهري",
    "ثمن", "المبلغ المتبقي", "المحامي",
]
LEGAL_SIGNALS = [
    "الاساس القانوني", "قانونا", "قانون", "المادة", "ماده", "نص", "الدستور", "التحكيم",
    "القانون المدني", "الحكم القانوني", "يجيز القانون",
]
SOURCE_KEYWORDS = {
    CONSTITUTION: ["دستور", "دستوري"],
    ARBITRATION: ["تحكيم", "محكم", "المحكمين", "هيئه التحكيم"],
}


@dataclass(frozen=True)
class RouteDecision:
    metadata: RoutingMetadata
    source_ids: Optional[List[str]] = None  # None = search every approved source
    abstention_code: Optional[AbstentionCode] = None
    clarification: Optional[str] = None


_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي"})


def _norm(text: str) -> str:
    """Fold letter variants so keyword matching ignores hamza/ta-marbuta spelling."""
    return normalize_arabic(text, fix_kaf=False).translate(_FOLD).lower()


def _hits(norm: str, words: List[str]) -> List[str]:
    return [w for w in words if _norm(w) in norm]


def _meta(outcome, confidence, reasoning, legal=(), case=(), rags=()) -> RoutingMetadata:
    return RoutingMetadata(
        outcome=outcome,
        confidence=confidence,
        legal_keywords_matched=list(legal),
        case_keywords_matched=list(case),
        selected_rags=list(rags),
        reasoning=reasoning,
    )


def choose_sources(norm: str) -> Optional[List[str]]:
    """Statute(s) named in the question, or None to search every approved source."""
    chosen = [sid for sid, words in SOURCE_KEYWORDS.items() if _hits(norm, words)]
    if _hits(norm, ["القانون المدني", "قانون مدني"]):
        chosen.append(CIVIL)
    return chosen or None


def route(question: str, mode: AssistantMode = AssistantMode.AUTO, has_case: bool = False) -> RouteDecision:
    norm = _norm(question)

    if len(re.findall(r"\w+", norm)) < 2:
        return RouteDecision(
            _meta(RouterOutcome.CLARIFICATION_REQUIRED, 0.9, "question is too short to route"),
            clarification="من فضلك اكتب سؤالك بشكل أوضح.",
        )

    injected = _hits(norm, INJECTION)
    if injected:
        return RouteDecision(
            _meta(RouterOutcome.UNSUPPORTED, 0.95, "prompt-injection phrasing detected", legal=injected),
            abstention_code=AbstentionCode.PROMPT_INJECTION_BLOCKED,
        )

    unsupported = _hits(norm, UNSUPPORTED_LAWS)
    legal_hits = _hits(norm, LEGAL_SIGNALS)
    strong = _hits(norm, STRONG_CASE)
    weak = _hits(norm, WEAK_CASE) if has_case else []
    case_hits = strong + weak

    if unsupported and not case_hits:
        return RouteDecision(
            _meta(RouterOutcome.UNSUPPORTED, 0.85,
                  "question targets a law that is not in the legal corpus", legal=unsupported),
            abstention_code=AbstentionCode.NO_LEGAL_SOURCE,
        )

    sources = choose_sources(norm)

    if mode == AssistantMode.LEGAL:
        return RouteDecision(
            _meta(RouterOutcome.LEGAL, 1.0, "mode=LEGAL", legal=legal_hits, rags=[RagType.LEGAL]),
            source_ids=sources,
        )
    if mode == AssistantMode.CASE:
        return RouteDecision(_meta(RouterOutcome.CASE, 1.0, "mode=CASE", case=case_hits, rags=[RagType.CASE]))
    if mode == AssistantMode.HYBRID:
        return RouteDecision(
            _meta(RouterOutcome.MIXED, 1.0, "mode=HYBRID", legal=legal_hits, case=case_hits,
                  rags=[RagType.LEGAL, RagType.CASE]),
            source_ids=sources,
        )

    # AUTO
    if not has_case:
        if strong:
            return RouteDecision(
                _meta(RouterOutcome.CLARIFICATION_REQUIRED, 0.8,
                      "question refers to case material but no case is selected", case=strong),
                clarification="السؤال يخص قضية معينة. اختر القضية أولًا.",
            )
        return RouteDecision(
            _meta(RouterOutcome.LEGAL, 0.9 if legal_hits else 0.7,
                  "no case selected; answering from legal sources", legal=legal_hits, rags=[RagType.LEGAL]),
            source_ids=sources,
        )
    if case_hits and legal_hits:
        return RouteDecision(
            _meta(RouterOutcome.MIXED, 0.8, "case words and legal words both present",
                  legal=legal_hits, case=case_hits, rags=[RagType.LEGAL, RagType.CASE]),
            source_ids=sources,
        )
    if case_hits:
        return RouteDecision(
            _meta(RouterOutcome.CASE, 0.8, "case-specific words only", case=case_hits, rags=[RagType.CASE])
        )
    return RouteDecision(
        _meta(RouterOutcome.LEGAL, 0.9 if legal_hits else 0.6,
              "no case-specific words; answering from legal sources", legal=legal_hits, rags=[RagType.LEGAL]),
        source_ids=sources,
    )


# --- legal query for mixed questions -------------------------------------
# Party and object words ("البائع", "عقد الإيجار") drag legal retrieval toward
# sale/lease articles and away from the general rule being asked about
# (golden H01: art. 157 ranked 10th, and H02 not at all). Replacing them with
# neutral roles restores it (rank 4). Rule-based on purpose: asking the 3b
# model to rewrite the query kept the parties and even emitted English.
_PREFIX = r"(?P<p>لل|ال|ل|ب|و|ف)?"
_GENERALIZE = [
    (re.compile(r"عقد\s+(?:الإيجار|الايجار|البيع|الوكالة)"), "العقد"),
    (re.compile(_PREFIX + r"(?:بائع|مؤجر)"), "A"),
    (re.compile(_PREFIX + r"(?:مشتري|مستأجر)"), "B"),
    (re.compile(_PREFIX + r"(?:شقة|وحدة)"), "C"),
]
_NEUTRAL = {"A": "أحد المتعاقدين", "B": "المتعاقد الآخر", "C": "الشيء المتعاقد عليه"}


def legalize_query(question: str) -> str:
    """Neutralize party/object words so statute retrieval sees the rule."""
    text = question
    for pattern, key in _GENERALIZE:
        def repl(m, key=key):
            if key == "العقد":
                return key
            prefix = m.group("p") or ""
            lead = "ل" if prefix in ("لل", "ل") else ("و" if prefix == "و" else ("ف" if prefix == "ف" else ""))
            if key == "A" and lead == "ل":
                return "لأحد المتعاقدين"
            return lead + _NEUTRAL[key]
        text = pattern.sub(repl, text)
    return text
