"""Base installation must not force a remote VCS dependency."""
from pathlib import Path


def test_ocr_core_vcs_dependency_is_opt_in_and_commit_pinned():
    base = Path("requirements.txt").read_text(encoding="utf-8")
    optional = Path("requirements-ocr-core.txt").read_text(encoding="utf-8")
    ocr_extra = Path("requirements-ocr.txt").read_text(encoding="utf-8")
    setup_py = Path("setup.py").read_text(encoding="utf-8")

    assert "git+" not in base
    assert "marathon-ocr-core[tesseract]" in optional
    assert "@a2a3082b0d644d6de827fcc449aac793508060e0" in optional
    assert "-r requirements-ocr-core.txt" in ocr_extra
    assert "marathon-ocr-core" not in ocr_extra
    assert "@a2a3082b0d644d6de827fcc449aac793508060e0" in setup_py
    assert "@v0.5.0" not in ocr_extra and "@v0.5.0" not in setup_py
