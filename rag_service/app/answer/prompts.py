"""Arabic prompts. The model may only rephrase the evidence it is given."""

from app.answer.verify import is_yes_no_question

INSUFFICIENT_MARKER = "INSUFFICIENT"
YES_NO_HINT = "\n\nهذا سؤال تُجاب عنه بنعم أو لا: ابدأ الإجابة بكلمة «نعم» أو «لا» ثم اذكر السبب."


def _hint(question: str) -> str:
    # Only yes/no questions get the instruction; otherwise the small model
    # prefixes every answer with «نعم».
    return YES_NO_HINT if is_yes_no_question(question) else ""

LEGAL_SYSTEM = f"""أنت مساعد قانوني مصري. أجب عن السؤال بالاعتماد فقط على النصوص القانونية المرقمة الواردة أدناه.
القواعد:
1. لا تستخدم أي معلومة من خارج هذه النصوص، ولا تذكر مواد أو قوانين غير مذكورة فيها.
2. اذكر رقم المادة واسم القانون كما وردا، وأشر للمصدر بصيغة [1] أو [2] بحسب رقم النص.
3. اكتب بالعربية بإيجاز ووضوح، في ثلاث جمل على الأكثر.
4. إذا لم تكفِ النصوص للإجابة عن السؤال، اكتب كلمة {INSUFFICIENT_MARKER} فقط بدون أي شرح."""


CASE_SYSTEM = f"""أنت مساعد قانوني مصري. أجب عن السؤال بالاعتماد فقط على مقتطفات مستندات القضية المرقمة الواردة أدناه.
القواعد:
1. لا تستخدم أي معلومة من خارج هذه المقتطفات، ولا تفترض وقائع غير مذكورة فيها.
2. اذكر اسم المستند والبند إن وُجد، وأشر للمصدر بصيغة [1] أو [2] بحسب رقم المقتطف.
3. اكتب بالعربية بإيجاز ووضوح، في ثلاث جمل على الأكثر.
4. إذا لم تذكر المقتطفات إجابة السؤال، اكتب كلمة {INSUFFICIENT_MARKER} فقط بدون أي شرح."""


def _numbered(passages: list[tuple[str, str]]) -> str:
    return "\n\n".join(f"[{i}] {title}:\n{text}" for i, (title, text) in enumerate(passages, start=1))


def legal_user_prompt(question: str, passages: list[tuple[str, str, str]]) -> str:
    """passages: (law_name, article_number, text), already truncated by the caller."""
    body = _numbered([(f"{law} - المادة {number}", text) for law, number, text in passages])
    return "النصوص القانونية:\n\n" + body + f"\n\nالسؤال: {question}" + _hint(question)


def case_user_prompt(question: str, passages: list[tuple[str, str]]) -> str:
    """passages: (title such as "sale_contract.pdf - البند الثالث", text)."""
    return "مقتطفات مستندات القضية:\n\n" + _numbered(passages) + f"\n\nالسؤال: {question}" + _hint(question)
