"""اختبارات إصلاح has_tag — القيمة الفريدة المستخرجة من #95.

العلّة: كان الشرط يعتمد مفتاح _tag_to_check الذي لا يضخه أحد،
فلا يتطابق has_tag أبداً عبر القواعد العادية.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.rule_schemas import Condition, _evaluate_condition  # noqa: E402


def test_has_tag_eq_matches_by_value():
    cond = Condition(field="has_tag", op="eq", value="فاتورة")
    metadata = {"tags": ["فاتورة", "2024"]}
    assert _evaluate_condition(cond, metadata) is True


def test_has_tag_eq_non_matching_value():
    cond = Condition(field="has_tag", op="eq", value="إيصال")
    metadata = {"tags": ["فاتورة", "2024"]}
    assert _evaluate_condition(cond, metadata) is False


def test_has_tag_exists_with_tags():
    cond = Condition(field="has_tag", op="exists")
    assert _evaluate_condition(cond, {"tags": ["أرشيف"]}) is True


def test_has_tag_exists_without_tags():
    cond = Condition(field="has_tag", op="exists")
    assert _evaluate_condition(cond, {"tags": []}) is False
    assert _evaluate_condition(cond, {}) is False


def test_has_tag_legacy_interface_still_works():
    """توافق الواجهة القديمة: من يضخ _tag_to_check يبقى يعمل."""
    cond = Condition(field="has_tag", op="eq", value="أرشيف")
    metadata = {"tags": ["أرشيف"], "_tag_to_check": "أرشيف"}
    assert _evaluate_condition(cond, metadata) is True


def test_has_tag_none_tags_fail_safe():
    cond = Condition(field="has_tag", op="eq", value="أرشيف")
    assert _evaluate_condition(cond, {"tags": None}) is False
