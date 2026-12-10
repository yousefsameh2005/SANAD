"""Generate synthetic M1 OCR output for Case RAG development.

Why a generator?
----------------
Hand-writing JSON for six pages means hand-computing character offsets and
normalized bounding boxes. A generator computes them, validates every object
against `Member1Output`, and produces byte-identical output on every run
(document ids and even `correlation_id` are derived from stable names).

The content is entirely fictional. Names, addresses, and national IDs are
placeholders created for testing; `synthetic: true` records that.

Output
------
fixtures/case_001/    property-sale dispute, 4 documents / 5 pages
fixtures/case_002/    lease dispute, 1 document / 1 page

Both cases share one organization on purpose: the cross-case isolation test
must prove that case and version filters do the work, not just the org filter.
"""

from __future__ import annotations

import json
import math
import uuid
from pathlib import Path
from typing import Any, Dict, List, Sequence

from app.shared.enums.statuses import (
    LegalDocumentType,
    OffsetBasis,
    ProcessingStatus,
    ProcessingTier,
)
from app.shared.schemas.documents import BBox
from app.shared.schemas.member1 import Member1Output, PageOutput, TextBlockOutput

ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = ROOT / "fixtures"

# One organization for both cases (see module docstring).
ORG_ID = uuid.uuid5(uuid.NAMESPACE_URL, "sanad/fixtures/organization")

# A4 in PostScript points.
PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0
MARGIN_X = 0.08
TEXT_WIDTH = 0.84
START_Y = 0.07
LINE_HEIGHT = 0.026
LINE_CHARS = 62  # rough visual line length for Arabic at this font size
BLOCK_GAP = 0.012


def case_id(case_key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"sanad/fixtures/{case_key}/case")


def stable_uuid(case_key: str, key: str, kind: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"sanad/fixtures/{case_key}/{key}/{kind}")


def stabilize_correlation_ids(payload: Any, case_key: str, key: str, path: str = "") -> Any:
    """Replace random `correlation_id` values with stable ones.

    `ContractSchema` generates a fresh UUID for every object. That is right in
    production, but it makes a committed fixture change on every regeneration.
    Deriving the id from the object's path keeps the file byte-stable.
    """
    if isinstance(payload, dict):
        if "correlation_id" in payload:
            payload["correlation_id"] = str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"sanad/fixtures/{case_key}/{key}/correlation{path}",
                )
            )
        for name, value in payload.items():
            stabilize_correlation_ids(value, case_key, key, f"{path}/{name}")
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            stabilize_correlation_ids(value, case_key, key, f"{path}/{index}")
    return payload


def estimate_height(text: str) -> float:
    lines = max(1, math.ceil(len(text) / LINE_CHARS))
    return max(0.022, lines * LINE_HEIGHT)


def build_page(
    page_number: int,
    texts: Sequence[str],
    confidence: float,
    quality: float,
) -> PageOutput:
    page_text = "\n".join(texts)
    blocks: List[TextBlockOutput] = []
    offset = 0
    y = START_Y

    for index, text in enumerate(texts):
        height = estimate_height(text)
        if y + height > 0.95:
            raise ValueError(
                f"page {page_number}: block {index} overflows the page; "
                "split the page instead of shrinking the box"
            )
        width = min(TEXT_WIDTH, max(0.35, (len(text) / LINE_CHARS) * TEXT_WIDTH))
        blocks.append(
            TextBlockOutput(
                block_id=f"p{page_number}-b{index + 1}",
                text=text,
                raw_text=text,
                confidence=confidence,
                bbox=BBox(
                    x=MARGIN_X,
                    y=round(y, 4),
                    width=round(width, 4),
                    height=round(height, 4),
                ),
                reading_order=index,
                start_char=offset,
                end_char=offset + len(text),
                offset_basis=OffsetBasis.PAGE_RAW_TEXT,
            )
        )
        offset += len(text) + 1  # joining newline
        y += height + BLOCK_GAP

    return PageOutput(
        page_number=page_number,
        page_width=PAGE_WIDTH,
        page_height=PAGE_HEIGHT,
        text=page_text,
        blocks=blocks,
        quality_score=quality,
        requires_ocr=False,
    )


def build_document(
    case_key: str,
    key: str,
    filename: str,
    document_type: LegalDocumentType,
    confidence: float,
    pages: Sequence[PageOutput],
    warnings: Sequence[str] = (),
) -> Member1Output:
    page_texts = [page.text for page in pages]
    extracted_text = "\n\n".join(page_texts)
    quality = round(sum(page.quality_score or 0.0 for page in pages) / len(pages), 4)

    output = Member1Output(
        document_id=stable_uuid(case_key, key, "document"),
        version_id=stable_uuid(case_key, key, "version"),
        processing_run_id=stable_uuid(case_key, key, "run"),
        document_type=document_type,
        classification_confidence=confidence,
        processing_tier=ProcessingTier.TIER_1,
        pages=list(pages),
        extracted_text=extracted_text,
        page_texts=page_texts,
        chunks=[],
        metadata={
            "fixture": case_key,
            "synthetic": True,
            "source_pdf": filename,
            "language": "ar",
            "note": "chunks are intentionally empty: Case RAG chunks pages itself",
        },
        processing_status=ProcessingStatus.COMPLETED,
        warnings=list(warnings),
        page_count=len(pages),
        character_count=len(extracted_text),
        token_count=max(1, len(extracted_text) // 4),
        ocr_engine="mock-ocr-v0.1",
        pipeline_version="m1-mock-0.1",
        quality_score=quality,
        requires_ocr=False,
    )

    # Round-trip through the contract so a bad fixture fails here, not later.
    return Member1Output.model_validate(output.model_dump(mode="json"))


# ---------------------------------------------------------------------------
# case_001 — property sale
# ---------------------------------------------------------------------------
def sale_contract(case_key: str) -> Member1Output:
    page_one = build_page(
        1,
        [
            "عقد بيع ابتدائي",
            "بعون الله وحده، وفي يوم الأحد الموافق 12 مارس سنة 2025، حرر هذا العقد بين كل من:",
            "أولاً: السيد/ أحمد محمد السيد إبراهيم، بصفته مديراً لشركة النيل للاستثمار العقاري (ش.ذ.م.م)، ومقرها 14 شارع سعد زغلول، محرم بك، الإسكندرية، والمسجلة بالسجل التجاري برقم 44120، بصفته بائعاً.",
            "ثانياً: السيد/ محمود عبد الرحمن حسن، حامل بطاقة رقم قومي 29001011234567، والمقيم في 6 شارع الترعة، المنتزه، الإسكندرية، بصفته مشترياً.",
            "تم الاتفاق على ما يلي:",
            "البند الأول: باع الطرف الأول للطرف الثاني الوحدة السكنية رقم 12 بالدور الخامس، بالعقار رقم 8 شارع الجمهورية، قسم المنتزه، الإسكندرية.",
            "البند الثاني: تم البيع نظير ثمن إجمالي قدره 1,850,000 جنيه (مليون وثمانمائة وخمسون ألف جنيه مصري).",
        ],
        confidence=0.97,
        quality=0.96,
    )
    page_two = build_page(
        2,
        [
            "البند الثالث: يدفع الثمن على النحو التالي: 500,000 جنيه عند التوقيع، و1,350,000 جنيه عند تسليم الوحدة في موعد أقصاه 30 يونيو 2025.",
            "البند الرابع: يلتزم البائع بتسليم الوحدة خالية من أي عيوب أو مخالفات أو حقوق للغير، وبكافة المرافق.",
            "البند الخامس: في حال تأخر المشتري عن سداد أي قسط لمدة تزيد عن خمسة عشر يوماً من تاريخ استحقاقه، يحق للبائع إنذاره كتابياً، وبعد انقضاء المهلة يعتبر العقد مفسوخاً.",
            "البند السادس: تختص بالمنازعات الناشئة عن هذا العقد محكمة الإسكندرية الابتدائية.",
            "البند السابع: حرر هذا العقد من نسختين بيد كل طرف نسخة للعمل بها.",
            "توقيع البائع: شركة النيل للاستثمار العقاري — أحمد محمد السيد إبراهيم",
            "توقيع المشتري: محمود عبد الرحمن حسن",
        ],
        confidence=0.96,
        quality=0.95,
    )
    return build_document(
        case_key=case_key,
        key="sale_contract",
        filename="sale_contract.pdf",
        document_type=LegalDocumentType.SALE_CONTRACT,
        confidence=0.97,
        pages=[page_one, page_two],
    )


def official_notice(case_key: str) -> Member1Output:
    page = build_page(
        1,
        [
            "إنذار رسمي بعقد بيع",
            "الموجه إلى: السيد/ محمود عبد الرحمن حسن، المقيم في 6 شارع الترعة، المنتزه، الإسكندرية.",
            "من: شركة النيل للاستثمار العقاري، 14 شارع سعد زغلول، محرم بك، الإسكندرية.",
            "الموضوع: مطالبة بسداد باقي ثمن الوحدة السكنية رقم 12 بالعقار رقم 8 شارع الجمهورية، المنتزه.",
            "بالإشارة إلى عقد البيع الابتدائي المؤرخ 12 مارس 2025، وبما أنكم لم تسددوا المبلغ المتبقي وقدره 1,350,000 جنيه والمستحق في 30 يونيو 2025 حتى تاريخه،",
            "فإننا ننذركم بضرورة السداد خلال خمسة عشر يوماً من تاريخ استلام هذا الإنذار.",
            "وفي حال عدم السداد خلال المهلة المذكورة، سنضطر إلى اتخاذ كافة الإجراءات القانونية، بما في ذلك إعمال شرط الفسخ الوارد في البند الخامس من العقد.",
            "تحريراً في 1 نوفمبر 2025.",
            "المُنبِّه: شركة النيل للاستثمار العقاري — أحمد محمد السيد إبراهيم",
        ],
        confidence=0.95,
        quality=0.94,
    )
    return build_document(
        case_key=case_key,
        key="official_notice",
        filename="official_notice.pdf",
        document_type=LegalDocumentType.OFFICIAL_NOTICE,
        confidence=0.95,
        pages=[page],
    )


def power_of_attorney(case_key: str) -> Member1Output:
    page = build_page(
        1,
        [
            "توكيل خاص",
            "أنا الموقع أدناه/ أحمد محمد السيد إبراهيم، مدير شركة النيل للاستثمار العقاري، والمقيم في 14 شارع سعد زغلول، محرم بك، الإسكندرية.",
            "قد وكلت المحامي/ كريم فؤاد عبد الله، المقيد بجدول المحامين العام، للتحصيل والإقرار والصلح والتنازل، وتمثيلي أمام كافة المحاكم والجهات الإدارية.",
            "وذلك في كافة الموضوعات المتعلقة بعقد البيع المؤرخ 12 مارس 2025، والمشتري/ محمود عبد الرحمن حسن، والوحدة السكنية رقم 12 بالعقار رقم 8 شارع الجمهورية، المنتزه.",
            "هذا التوكيل صالح لمدة سنة من تاريخه، ولا يجوز التنازل عنه إلا بموافقة كتابية من الموكل.",
            "تحريراً في 20 أكتوبر 2025.",
            "الموكل: أحمد محمد السيد إبراهيم",
        ],
        confidence=0.93,
        quality=0.92,
    )
    return build_document(
        case_key=case_key,
        key="power_of_attorney",
        filename="power_of_attorney.pdf",
        document_type=LegalDocumentType.POWER_OF_ATTORNEY,
        confidence=0.93,
        pages=[page],
    )


def national_id(case_key: str) -> Member1Output:
    page = build_page(
        1,
        [
            "جمهورية مصر العربية",
            "بطاقة تحقيق الشخصية",
            "الاسم: محمود عبد الرحمن حسن",
            "الرقم القومي: 29001011234567",
            "محل الإقامة: 6 شارع الترعة، المنتزه، الإسكندرية",
            "تاريخ الميلاد: 01/01/1990",
            "الحالة الاجتماعية: متزوج",
        ],
        confidence=0.74,
        quality=0.68,
    )
    return build_document(
        case_key=case_key,
        key="national_id",
        filename="national_id.pdf",
        document_type=LegalDocumentType.NATIONAL_ID,
        confidence=0.74,
        pages=[page],
        warnings=["OCR_LOW_QUALITY"],
    )


# ---------------------------------------------------------------------------
# case_002 — commercial lease (isolation fixture)
# ---------------------------------------------------------------------------
def lease_contract(case_key: str) -> Member1Output:
    page = build_page(
        1,
        [
            "عقد إيجار وحدة إدارية",
            "حرر هذا العقد في 5 مايو 2025 بين شركة الدلتا للتجارة، ومقرها 22 شارع بورسعيد، المنصورة، بصفتها مؤجرة، والسيد/ سامي إبراهيم فؤاد، حامل بطاقة رقم قومي 28501011234568، بصفتها مستأجراً.",
            "البند الأول: تؤجر الشركة للمستأجر الوحدة الإدارية رقم 4 بالدور الثاني بالعقار رقم 22 شارع بورسعيد، المنصورة، لمدة سنتين تبدأ من 1 يونيو 2025.",
            "البند الثاني: الإيجار الشهري 12,000 جنيه يُسدد في أول كل شهر ميلادي.",
            "البند الثالث: في حال التأخر عن السداد أكثر من ثلاثين يوماً يحق للمؤجر إنذار المستأجر وفسخ العقد.",
            "توقيع المؤجر: شركة الدلتا للتجارة",
            "توقيع المستأجر: سامي إبراهيم فؤاد",
        ],
        confidence=0.91,
        quality=0.90,
    )
    return build_document(
        case_key=case_key,
        key="lease_contract",
        filename="lease_contract.pdf",
        document_type=LegalDocumentType.LEASE_CONTRACT,
        confidence=0.91,
        pages=[page],
    )


# ---------------------------------------------------------------------------
# writing
# ---------------------------------------------------------------------------
def write_case(
    case_key: str,
    manifest: Dict[str, Any],
    documents: Sequence[Member1Output],
) -> None:
    case_dir = FIXTURES_DIR / case_key
    output_dir = case_dir / "m1_output"
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest_documents = []
    for document in documents:
        filename = document.metadata["source_pdf"]
        path = output_dir / f"{filename}.json"
        payload = stabilize_correlation_ids(
            document.model_dump(mode="json"), case_key, filename
        )
        # Re-validate after rewriting ids so the written file is contract-valid.
        payload = Member1Output.model_validate(payload).model_dump(mode="json")
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        manifest_documents.append(
            {
                "document_id": str(document.document_id),
                "version_id": str(document.version_id),
                "filename": filename,
                "document_type": document.document_type.value,
                "pages": document.page_count,
                "quality_score": document.quality_score,
                "path": f"m1_output/{path.name}",
            }
        )

    manifest = {
        **manifest,
        "case_id": str(case_id(case_key)),
        "organization_id": str(ORG_ID),
        "documents": manifest_documents,
        "disclaimer": "All names, addresses and identifiers are fictional test data.",
    }
    (case_dir / "case.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"\n{case_key}: {len(documents)} document(s)")
    for item in manifest_documents:
        print(
            f"  {item['document_type']:<18} {item['pages']} page(s)  "
            f"quality={item['quality_score']:.2f}  {item['filename']}"
        )


def main() -> int:
    write_case(
        "case_001",
        {
            "fixture_version": "0.2",
            "synthetic": True,
            "case_number": "1452/2025",
            "court": "محكمة الإسكندرية الابتدائية",
            "subject": "نزاع على بيع شقة سكنية — مطالبة بباقي الثمن",
            "language": "ar",
            "parties": [
                {
                    "name": "شركة النيل للاستثمار العقاري",
                    "role": "بائع / منبِّه",
                    "representative": "أحمد محمد السيد إبراهيم",
                },
                {
                    "name": "محمود عبد الرحمن حسن",
                    "role": "مشتري / منذَر إليه",
                    "national_id": "29001011234567",
                },
                {
                    "name": "كريم فؤاد عبد الله",
                    "role": "محامي البائع",
                },
            ],
        },
        [
            sale_contract("case_001"),
            official_notice("case_001"),
            power_of_attorney("case_001"),
            national_id("case_001"),
        ],
    )

    write_case(
        "case_002",
        {
            "fixture_version": "0.2",
            "synthetic": True,
            "case_number": "2331/2025",
            "court": "محكمة المنصورة الابتدائية",
            "subject": "نزاع إيجار وحدة إدارية — تأخر سداد",
            "language": "ar",
            "parties": [
                {"name": "شركة الدلتا للتجارة", "role": "مؤجرة"},
                {
                    "name": "سامي إبراهيم فؤاد",
                    "role": "مستأجر",
                    "national_id": "28501011234568",
                },
            ],
            "note": "Shares organization_id with case_001 on purpose: isolation "
            "must be enforced by case_id and authorized versions.",
        },
        [lease_contract("case_002")],
    )

    print(f"\nfixtures dir: {FIXTURES_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
