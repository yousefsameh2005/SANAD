"""Arabic prompts. The model may only rephrase the evidence it is given."""

INSUFFICIENT_MARKER = "INSUFFICIENT"

LEGAL_SYSTEM = f"""أنت مساعد قانوني مصري. أجب عن السؤال بالاعتماد فقط على النصوص القانونية المرقمة الواردة أدناه.
القواعد:
1. لا تستخدم أي معلومة من خارج هذه النصوص، ولا تذكر مواد أو قوانين غير مذكورة فيها.
2. اذكر رقم المادة واسم القانون كما وردا، وأشر للمصدر بصيغة [1] أو [2] بحسب رقم النص.
3. اكتب بالعربية بإيجاز ووضوح، في ثلاث جمل على الأكثر.
4. إذا كان السؤال يُجاب عنه بنعم أو لا، فابدأ الإجابة بكلمة «نعم» أو «لا» ثم اذكر السبب.
5. إذا لم تكفِ النصوص للإجابة عن السؤال، اكتب كلمة {INSUFFICIENT_MARKER} فقط بدون أي شرح."""


def legal_user_prompt(question: str, passages: list[tuple[str, str, str]]) -> str:
    """passages: (law_name, article_number, text), already truncated by the caller."""
    blocks = [
        f"[{i}] {law} - المادة {number}:\n{text}"
        for i, (law, number, text) in enumerate(passages, start=1)
    ]
    return "النصوص القانونية:\n\n" + "\n\n".join(blocks) + f"\n\nالسؤال: {question}"
