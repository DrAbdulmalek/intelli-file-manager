"""Unit tests for the OCR consumer-equivalence harness pure metrics.

No OCR binaries, no ocr-core import: CER/WER L1, critical spans,
reading order, and the synthetic sample inventory only.
"""
import importlib.util
from pathlib import Path

_HARNESS = Path(__file__).resolve().parents[2] / "scripts" / "ocr_equivalence_harness.py"
_spec = importlib.util.spec_from_file_location("ocr_equivalence_harness", _HARNESS)
harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harness)


def test_l1_strips_diacritics_keeps_hamza_and_digits():
    assert harness.normalize_l1("ٱلْعِلْمُ ١٢٣") == "ٱلعلم ١٢٣"
    # ة/ه and ي/ى are NOT unified at L1: errors stay visible.
    assert harness.normalize_l1("مدرسة") != harness.normalize_l1("مدرسه")


def test_cer_wer_exact_and_partial():
    assert harness.cer_wer("جرعة 500 mg", "جرعة 500 mg") == {
        "cer_l1": 0.0, "wer_l1": 0.0, "ref_chars": 11, "ref_words": 3}
    assert harness.cer_wer("abc", "adc")["cer_l1"] == round(1 / 3, 4)
    assert harness.cer_wer("one two three", "one two")["wer_l1"] == round(1 / 3, 4)


def test_critical_spans_catch_dose_loss():
    diff = harness.critical_diff("Paracetamol 500 mg B12 2.5 mg",
                                 "Paracetamol 50 mg")
    assert diff["missing"] == ["2.5 mg", "500 mg", "b12"]
    assert diff["extra"] == ["50 mg"]


def test_reading_order_detects_swap_and_missing():
    lines = ["أولا التقييم", "ثانيا التصوير", "ثالثا العلاج"]
    ok = harness.reading_order(lines, "أولا التقييم ثانيا التصوير ثالثا العلاج")
    assert ok["in_order"] is True and ok["anchors_found"] == 3
    swapped = harness.reading_order(lines, "ثانيا التصوير أولا التقييم")
    assert swapped["in_order"] is False
    assert swapped["missing_anchors"] == ["ثالثا العلاج"]


def test_sample_inventory_covers_gate_strata():
    kinds = {name: spec["kind"] for name, spec in harness.SAMPLES.items()}
    assert kinds == {
        "arabic_prose": "image",
        "bilingual": "image",
        "numbers_symbols": "image",
        "reading_order": "image",
        "document_table": "image",
        "pdf_scanned_image": "pdf",
    }
    # Critical spans exist in the reference set (doses/numbers/dates).
    all_ref = "\n".join("\n".join(s["lines"]) for s in harness.SAMPLES.values())
    assert harness.critical_spans(all_ref)["500 mg"] >= 2
