"""Tests for legal article splitting (synthetic text, no real PDF needed)."""

from app.ingest.articles import find_repealed_ranges, split_articles
from app.ingest.pdf import PdfDocument, PdfPage


def make_doc(text: str, page_size: int = 1000) -> PdfDocument:
    """Split synthetic text into pages of roughly `page_size` characters."""
    pages = []
    for index, start in enumerate(range(0, len(text), page_size), start=1):
        pages.append(PdfPage(number=index, text=text[start : start + page_size]))
    return PdfDocument(path=None, pages=pages)  # type: ignore[arg-type]


def test_basic_split():
    text = (
        "باب تمهيدي\n"
        "مادة 1 – نص المادة الأولى\n"
        "مادة 2 – نص المادة الثانية\n"
        "مادة 3 – نص المادة الثالثة\n"
    )
    articles = split_articles(make_doc(text))
    assert [a.number for a in articles] == [1, 2, 3]
    assert articles[0].text == "نص المادة الأولى"


def test_heading_split_across_lines():
    text = (
        "باب تمهيدي\n"
        "م\nادة 1 – نص أول\n"
        "م\nادة 2 – نص ثان\n"
    )
    articles = split_articles(make_doc(text))
    assert [a.number for a in articles] == [1, 2]


def test_inline_reference_out_of_order_is_rejected():
    text = (
        "باب تمهيدي\n"
        "مادة 1 – نص أول\n"
        "مادة 2 – نص ثان\n"
        "المادة 1 ، وهي إشارة داخلية\n"
        "مادة 3 – نص ثالث\n"
    )
    articles = split_articles(make_doc(text))
    assert [a.number for a in articles] == [1, 2, 3]
    # The reference must not become a second article 1.
    assert sum(1 for a in articles if a.number == 1) == 1


def test_repealed_ranges_detected():
    text = "الجمعيات المواد من 54 إلى80 ملغاة"
    assert find_repealed_ranges(text) == [(54, 80)]


def test_page_assignment():
    page_one = "باب تمهيدي\n" + ("حشو " * 50) + "\nمادة 1 – نص أول\n"
    page_two = "مادة 2 – نص ثان\n" + ("حشو " * 50)
    doc = PdfDocument(
        path=None,  # type: ignore[arg-type]
        pages=[PdfPage(number=1, text=page_one), PdfPage(number=2, text=page_two)],
    )
    articles = split_articles(doc)
    assert articles[0].number == 1
    assert articles[0].page_start == 1
    assert articles[1].number == 2
    assert articles[1].page_start == 2


def test_article_number_available_for_embedding():
    text = "باب تمهيدي\nمادة 7 – مدة الإيجار\n"
    article = split_articles(make_doc(text))[0]
    assert article.as_chunk().startswith("المادة 7:")
