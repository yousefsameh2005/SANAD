"""Second-opinion check for yes/no answers.

A small model can cite the right article and still reverse its conclusion
(golden L30). So for answers that start with نعم/لا we ask the model the same
question again in a minimal form ("answer نعم or لا using only these texts")
and compare. Disagreement -> the part abstains instead of asserting a stance.

Measured on the 10 yes/no golden questions this catches the one reversed
answer with no false alarms; a "is the answer consistent?" prompt did not
(it missed the reversal and flagged a correct answer), so it is not used.
"""

from __future__ import annotations

import re
from typing import Optional

from app.answer.prompts import legal_user_prompt
from app.llm.chat import ChatClient, LLMError

VERIFY_SYSTEM = (
    "اقرأ النصوص القانونية ثم السؤال. بالاعتماد على النصوص فقط، "
    "أجب بكلمة واحدة: نعم أو لا."
)


def polarity_of(answer: str) -> str:
    head = re.sub(r"^[\W_]+", "", answer.strip())
    if head.startswith("نعم"):
        return "YES"
    if head.startswith("لا"):
        return "NO"
    return "UNKNOWN"


def is_yes_no_question(question: str) -> bool:
    return bool(re.match(r"^[\W_]*(هل|أ)\s", question.strip()))


def verify_polarity(chat: ChatClient, question: str, passages, generated_answer: str) -> Optional[bool]:
    """True = agrees, False = explicit disagreement, None = nothing to check.

    Only an explicit disagreement blocks an answer; an unclear check never
    turns a good answer into a refusal.
    """
    if not is_yes_no_question(question):
        return None  # "لا يجوز ..." in a "ما ..." answer is not a stance to verify
    claimed = polarity_of(generated_answer)
    if claimed == "UNKNOWN":
        return None
    try:
        second = polarity_of(chat.complete(VERIFY_SYSTEM, legal_user_prompt(question, passages)))
    except LLMError:
        return None
    if second == "UNKNOWN":
        return None
    return second == claimed
