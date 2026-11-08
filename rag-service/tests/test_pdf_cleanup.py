from collections import Counter

from app.ingestion.extractors.pdf import _clean_page, _map_char, _remove_repeated_lines
from app.ingestion.normalizer import nfc, normalize_for_search


def _char(text: str, font: str) -> dict:
    return {"text": text, "fontname": f"AAAAAW+{font}"}


def test_wingdings_bullet_and_symbol_greek():
    counters = Counter()
    assert _map_char(_char("n", "Wingdings-Regular"), counters)["text"] == "•"
    assert _map_char(_char("h", "SymbolMT"), counters)["text"] == "η"
    assert _map_char(_char("å", "SymbolMT"), counters)["text"] == "∑"
    assert _map_char(_char("ç", "SymbolMT"), counters) is None          # mảnh ngoặc lớn
    assert _map_char(_char("h", "ArialMT"), counters)["text"] == "h"    # font thường giữ nguyên


def test_clean_page_bullets_wraps_page_number_and_noise():
    raw = "Tiêu đề slide\n•\nKiểm thử hộp đen là chiến lược dựa trên\nđặc tả chức năng.\n111 xwx\n)( 2 +=\n7"
    assert _clean_page(raw, 7) == [
        "Tiêu đề slide",
        "• Kiểm thử hộp đen là chiến lược dựa trên đặc tả chức năng.",
    ]


def test_repeated_section_title_is_kept_but_footer_removed():
    pages = [["2. KỸ THUẬT PHÂN LỚP", f"nội dung {i}", "HUST footer"] for i in range(5)]
    cleaned, removed = _remove_repeated_lines(pages)
    assert all(page[0] == "2. KỸ THUẬT PHÂN LỚP" for page in cleaned)
    assert all("HUST footer" not in page for page in cleaned)
    assert removed == 5


def test_vietnamese_normalization():
    nfd = "Kiểm thử".encode().decode()  # đảm bảo chuỗi gốc
    assert nfc("ạ") == "ạ"
    assert normalize_for_search("  Đề cương   GIỮA kỳ ") == "de cuong giua ky"
    assert normalize_for_search(nfd) == "kiem thu"


def test_real_ml_slide_bullets_in_place():
    """Hồi quy trên tài liệu thật (bỏ qua nếu file không có trên máy)."""
    import pytest

    from app.config import SERVICE_ROOT
    from app.ingestion.extractors.pdf import extract_pdf

    path = SERVICE_ROOT.parent / "Tailieu" / "machine learning" / "L10-neural-network.pdf"
    if not path.exists():
        pytest.skip("không có file mẫu")
    page = next(p for p in extract_pdf(path).pages if p.number == 63)
    assert "• Một giá trị η lớn" in page.text or "• Một giá trị ηlớn" in page.text
    assert "\n• thể làm" not in page.text
