"""HUONG_DAN.md section 3m must describe the office screen (t17: AC-28, AC-36, AC-45)."""

import re
from pathlib import Path

import pytest

GUIDE = Path(__file__).resolve().parents[1] / "HUONG_DAN.md"


@pytest.fixture(scope="module")
def section():
    found = re.search(r"^## 3m\..*?(?=^## )", GUIDE.read_text(encoding="utf-8"), re.M | re.S)
    assert found, "HUONG_DAN.md has no section 3m"
    return found[0]


def _missing(text, terms):
    return [t for t in terms if t not in text]


@pytest.mark.unit
def test_the_screen_the_agent_states_attention_search_and_theme_are_described(section):
    assert _missing(section, [
        "Văn phòng AI", "#/office", "Trung tâm điều hành", "Sẵn sàng", "Đang chạy", "Bị chặn", "Tắt",
        "Cần chú ý", "Đang diễn ra", "Ctrl+K", "⌘K", "Tối → Sáng → Theo hệ thống → Tối", "LLM: <provider>",
        "GET /api/office", "chỉ đọc",
    ]) == []


@pytest.mark.unit
def test_the_news_and_debate_rooms_and_the_view_button_are_described(section):
    assert _missing(section, [
        "Tin tức", "Bull & Bear", "Mã có tin hôm nay", "Mã có tâm lý hôm nay", "Mã phân tích gần nhất",
        "Phiên tranh luận", "Nghiêng Bull", "Trung lập", "Nghiêng Bear", "Chưa rõ", "- Rating:",
        "quyết định cuối", "báo cáo mới nhất", "3D / Phẳng", "1200px",
    ]) == []


@pytest.mark.unit
def test_the_price_boards_source_and_colours_are_described(section):
    board = section[section.index("**Bảng giá danh mục**"):section.index("**Chế độ xem 3D / Phẳng**")]
    assert _missing(board, [
        "đang nắm giữ", "Dashboard", "dòng tài khoản cùng mã", "**xanh**", "**đỏ**", "**vàng**", "**xám**",
        "tham chiếu", "**!**", "**nháy**", "Chưa nắm giữ mã nào",
    ]) == []
