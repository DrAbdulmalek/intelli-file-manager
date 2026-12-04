"""Unit tests for algorithm-v1 SortDriver (normalize + §4 taxonomy).

Acceptance criteria (algorithm-v1 §6):
  - normalize() handles temp examples (mp3_ → mp3, URL-encoded → Arabic) and
    leaves well-formed names unchanged.
  - classify() sorts samples of each §4 category and routes sub-threshold to review/.
  - reuses FileInventory (no parallel scan stack).
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from src.core.sort_driver import (
    adapt_records, build_sorted_ruleset, has_partial_suffix, normalize, scan_folder,
)
from src.core.rule_engine import RuleEngine


def test_normalize_trailing_underscore():
    assert normalize("song.mp3_") == ("song.mp3", "mp3")
    assert normalize("pic.jpg_") == ("pic.jpg", "jpg")
    assert normalize("clip.mp4_") == ("clip.mp4", "mp4")
    assert normalize("a.b.png_") == ("a.b.png", "png")


def test_normalize_url_encoded():
    norm, ext = normalize("%D8%A7%D8%B1%D8%B4%D9%8A%D9%81.pdf")
    assert norm == "ارشيف.pdf"
    assert ext == "pdf"


def test_normalize_leaves_clean_names():
    assert normalize("report.pdf") == ("report.pdf", "pdf")
    assert normalize("IMG-20230101-WA0001.jpg") == ("IMG-20230101-WA0001.jpg", "jpg")
    assert normalize("noext") == ("noext", "")


def test_has_partial_suffix():
    assert has_partial_suffix("song.mp3_") is True
    assert has_partial_suffix("my_song.mp3") is False
    assert has_partial_suffix("IMG-2023-WA0001.jpg") is False


def _classify_one(name: str, size: int = 1000) -> str:
    """Write one synthetic file, scan via FileInventory, return target folder."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        src = base / "src"
        src.mkdir()
        (src / name).write_bytes(b"x" * size)
        records = scan_folder(src)
        plan = RuleEngine(build_sorted_ruleset()).dry_run(records, base_dir=str(base))
        if plan.planned_actions:
            tgt = plan.planned_actions[0].target_path
            return Path(tgt).relative_to(base).parts[0]
        return "SKIPPED"


def test_classify_categories():
    assert _classify_one("book.pdf") == "books"
    assert _classify_one("track.mp3") == "audio"
    assert _classify_one("movie.mp4") == "video"
    assert _classify_one("photo.jpg") == "images"
    assert _classify_one("setup.exe") == "apps"
    assert _classify_one("script.py") == "code"
    assert _classify_one("doc.docx") == "documents"
    assert _classify_one("page.html") == "web-pages"
    assert _classify_one("sheet.xls") == "documents"
    assert _classify_one("slides.pptx") == "documents"
    assert _classify_one("pack.zip") == "compressed"
    assert _classify_one("dict.bgl") == "dictionaries"
    assert _classify_one("proj.sdlxliff") == "translation"


def test_classify_partial_to_review():
    # trailing underscore in EXTENSION → suspected partial → review (no silent guess)
    assert _classify_one("download.mp3_") == "review"
    # underscore inside a clean name must NOT be treated as partial
    assert _classify_one("my_song.mp3") == "audio"


def test_classify_whatsapp():
    assert _classify_one("IMG-20230101-WA0001.jpg") == "images"


def test_classify_unknown_to_review():
    # catch-all routes unknown extensions to review, never dropped
    assert _classify_one("mystery.xyz") == "review"


def test_adapt_records_tags_partial():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d)
        (src / "x.mp3_").write_bytes(b"a")
        (src / "y.mp3").write_bytes(b"b")
        records = scan_folder(src)
        by_name = {r.metadata.file_name: r for r in records}
        assert "suspected-partial" in by_name["x.mp3_"].metadata.tags
        assert "suspected-partial" not in by_name["y.mp3"].metadata.tags
        assert by_name["x.mp3_"].metadata.extension == "mp3"