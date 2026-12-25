#!/usr/bin/env python3
"""Consumer OCR equivalence harness (ocr-core gate G0-G7) for intelli-file-manager.

Compares, on identical synthetic/public samples only:
  old path  : src.core.ocr_service._legacy_pytesseract (pre-centralization)
  new path  : src.core.ocr_service.ocr_image (ocr-core registry: paddle, tesseract)

Metrics per sample/path: text, L1 CER/WER vs reference, critical spans
(numbers/doses/units multiset), reading order (anchor line sequence),
engine, latency (median of repeats), peak-RSS delta, failure class,
metadata keys present. Fallback probes (G6) run in subprocesses with
import blockers for ocr_core / pytesseract and an empty PATH (no tesseract
binary), so absence is proved, not assumed.

No private samples, no network, no external service. Sample images/PDF are
generated locally from the reference strings below (synthetic, public-safe).

Usage:
  python3 scripts/ocr_equivalence_harness.py --self-test
  python3 scripts/ocr_equivalence_harness.py --generate DIR
  python3 scripts/ocr_equivalence_harness.py --run --samples DIR \
      --out-json report.json --out-md report.md \
      --intelli-sha <sha> --ocr-core-sha <sha>

Exit code 0 means the harness ran; equivalence verdicts live in the report
(a path failing gracefully on a machine without OCR binaries is a recorded
failure, not a harness crash).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import resource
import shutil
import statistics
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

# ---------------------------------------------------------------- samples
# Synthetic/public reference texts. Critical spans (doses/numbers) are part
# of the reference on purpose: G3/G4 require no regression on them.
SAMPLES: dict[str, dict] = {
    "arabic_prose": {
        "kind": "image",
        "lines": [
            "التهاب المفصل العظمي مرض تنكسي شائع",
            "يؤدي إلى ألم وتيبس في المفصل المصاب",
            "العلاج يشمل التمارين وإنقاص الوزن",
        ],
    },
    "bilingual": {
        "kind": "image",
        "lines": [
            "كسور عنق الفخذ Femoral neck fractures",
            "التثبيت الداخلي Internal fixation",
            "استبدال المفصل Arthroplasty",
        ],
    },
    "numbers_symbols": {
        "kind": "image",
        "lines": [
            "Paracetamol 500 mg every 6 hours",
            "Vitamin B12 1000 mcg",
            "الجرعة 2.5 mg مرتين يوميا",
            "النسبة 75% والتاريخ 2026-12-25",
            "الأرقام العربية ١٢٣٤٥",
        ],
    },
    "reading_order": {
        "kind": "image",
        "lines": [
            "أولا التقييم السريري",
            "ثانيا التصوير الشعاعي",
            "ثالثا خطة العلاج",
            "رابعا المتابعة الدورية",
        ],
    },
    "document_table": {
        "kind": "image",
        "lines": [
            "جدول المتابعة",
            "الأسبوع الأول تحسن واضح",
            "الأسبوع الثاني ألم خفيف",
            "الأسبوع الرابع حركة كاملة",
        ],
    },
    "pdf_scanned_image": {
        "kind": "pdf",
        "lines": [
            "Synthetic scanned page",
            "Dose 500 mg daily",
            "Follow up in 2 weeks",
        ],
    },
}

# ---------------------------------------------------------------- L1 metrics
_DIACRITICS = re.compile(r"[ً-ٰٟـ]")


def normalize_l1(text: str) -> str:
    """L1: NFC, strip diacritics/tatweel, collapse whitespace.

    Deliberately does NOT unify ة/ه, ي/ى, hamza forms, or Eastern/Western
    digits (mirrors ocr-core phase-0 L1): those errors stay visible.
    """
    text = unicodedata.normalize("NFC", text or "")
    text = _DIACRITICS.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def _levenshtein(a: list, b: list) -> int:
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer_wer(reference: str, hypothesis: str) -> dict:
    ref, hyp = normalize_l1(reference), normalize_l1(hypothesis)
    cer = _levenshtein(list(ref), list(hyp)) / max(len(ref), 1)
    ref_w, hyp_w = ref.split(), hyp.split()
    wer = _levenshtein(ref_w, hyp_w) / max(len(ref_w), 1)
    return {"cer_l1": round(cer, 4), "wer_l1": round(wer, 4),
            "ref_chars": len(ref), "ref_words": len(ref_w)}


_CRITICAL = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:mg|mcg|g|ml|%|hours?|weeks?)?"
    r"|[٠-٩]+|[A-Za-z]\d+|\d{4}-\d{2}-\d{2}",
    re.IGNORECASE,
)


def critical_spans(text: str) -> Counter:
    return Counter(re.sub(r"\s+", " ", m.group(0)).strip().lower()
                   for m in _CRITICAL.finditer(normalize_l1(text)))


def critical_diff(reference: str, hypothesis: str) -> dict:
    ref, hyp = critical_spans(reference), critical_spans(hypothesis)
    return {
        "ref_spans": sum(ref.values()),
        "missing": sorted((ref - hyp).elements()),
        "extra": sorted((hyp - ref).elements()),
    }


def reading_order(reference_lines: list[str], hypothesis: str) -> dict:
    """Anchor = first two L1 words of each reference line; check their
    occurrence order in the hypothesis. Missing anchors are reported."""
    hyp = normalize_l1(hypothesis)
    positions, missing = [], []
    for line in reference_lines:
        anchor = " ".join(normalize_l1(line).split()[:2])
        pos = hyp.find(anchor)
        if pos < 0:
            missing.append(anchor)
        else:
            positions.append(pos)
    return {
        "anchors_found": len(positions),
        "anchors_total": len(reference_lines),
        "missing_anchors": missing,
        "in_order": positions == sorted(positions),
    }


# ---------------------------------------------------------------- generation
def _font(size: int):
    from PIL import ImageFont

    # DejaVu Sans first: it covers Arabic AND Latin/digits/% in one font.
    # Noto Naskh/Sans Arabic have no Latin glyphs (tofu boxes corrupted the
    # bilingual/numbers samples in the first VM run, 2026-12-25) and
    # Noto Sans has no Arabic; either alone silently invalidates samples.
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    ):
        if os.path.exists(candidate):
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def render_lines(lines: list[str], path: Path) -> None:
    from PIL import Image, ImageDraw

    width, line_h, margin = 1400, 90, 60
    img = Image.new("RGB", (width, margin * 2 + line_h * len(lines)), "white")
    draw = ImageDraw.Draw(img)
    font = _font(44)
    for i, line in enumerate(lines):
        # direction="rtl" needs libraqm; fall back to plain draw.
        try:
            draw.text((width - margin, margin + i * line_h), line,
                      fill="black", font=font, anchor="ra", direction="rtl")
        except Exception:
            draw.text((margin, margin + i * line_h), line, fill="black", font=font)
    img.save(path)


def _pdf_stream_object(stream: bytes) -> bytes:
    return (f"<< /Length {len(stream)} >>\nstream\n".encode()
            + stream + b"endstream")


def render_pdf(lines: list[str], path: Path) -> None:
    """Minimal one-page PDF embedding a JPEG of the rendered lines
    (a scanned-page stand-in: no text layer)."""
    import io

    from PIL import Image

    png = path.with_suffix(".png")
    render_lines(lines, png)
    buf = io.BytesIO()
    with Image.open(png) as img:
        img.convert("RGB").save(buf, "JPEG", quality=92)
        w, h = img.size
    jpeg = buf.getvalue()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] "
         f"/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>").encode(),
        (f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} "
         f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
         f"/Length {len(jpeg)} >>\nstream\n").encode() + jpeg + b"\nendstream",
        _pdf_stream_object(f"q {w} 0 0 {h} 0 0 cm /Im0 Do Q\n".encode()),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    path.write_bytes(bytes(out))
    png.unlink()


def generate(samples_dir: Path) -> dict:
    samples_dir.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, spec in SAMPLES.items():
        ext = "pdf" if spec["kind"] == "pdf" else "png"
        path = samples_dir / f"{name}.{ext}"
        if spec["kind"] == "pdf":
            render_pdf(spec["lines"], path)
        else:
            render_lines(spec["lines"], path)
        manifest[name] = {
            "path": str(path),
            "kind": spec["kind"],
            "reference": "\n".join(spec["lines"]),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
    (samples_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


# ---------------------------------------------------------------- run paths
def _peak_rss_kb() -> int:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def _timed(fn, repeats: int) -> tuple[dict, float, int]:
    result, times = {}, []
    rss_before = _peak_rss_kb()
    for _ in range(max(repeats, 1)):
        start = time.perf_counter()
        result = fn()
        times.append(time.perf_counter() - start)
    return result, statistics.median(times), max(_peak_rss_kb() - rss_before, 0)


def _score(spec: dict, result: dict, latency: float, rss_delta_kb: int) -> dict:
    text = result.get("extracted_text", "") or ""
    return {
        "success": bool(result.get("ocr_success")),
        "engine": result.get("ocr_engine"),
        "confidence": result.get("ocr_confidence"),
        "error_keys": sorted(k for k in result if k.endswith("_error")),
        "errors": {k: str(v)[:200] for k, v in result.items() if k.endswith("_error")},
        "metadata_keys": sorted(result.keys()),
        "text": text,
        "latency_s_median": round(latency, 4),
        "peak_rss_delta_kb": rss_delta_kb,
        **cer_wer(spec["reference"], text),
        "critical": critical_diff(spec["reference"], text),
        "reading_order": reading_order(spec["lines"], text),
    }


def run_paths(manifest: dict, repeats: int = 3) -> dict:
    """Old vs new on identical samples. Imports the consumer code; run this
    from the intelli-file-manager repo root with ocr-core installed."""
    sys.path.insert(0, os.getcwd())
    from src.core import ocr_service

    rows = {}
    for name, entry in manifest.items():
        spec = SAMPLES[name]
        spec = {**spec, "reference": entry["reference"]}
        ocr_service.reset_caches()
        old, old_lat, old_rss = _timed(
            lambda p=entry["path"]: ocr_service._legacy_pytesseract(p), repeats)
        ocr_service.reset_caches()
        new, new_lat, new_rss = _timed(
            lambda p=entry["path"]: ocr_service.ocr_image(p), repeats)
        rows[name] = {
            "kind": entry["kind"],
            "sha256": entry["sha256"],
            "old_legacy": _score(spec, old, old_lat, old_rss),
            "new_ocr_core": _score(spec, new, new_lat, new_rss),
        }
    return rows


# ---------------------------------------------------------------- G6 probes
_CHILD = r"""
import json, os, sys
block = os.environ.get("OCR_EQUIV_BLOCK", "")
for name in [n for n in block.split(",") if n]:
    sys.modules[name] = None  # import of a None module raises ImportError
sys.path.insert(0, os.getcwd())
try:
    from src.core import ocr_service
    ocr_service.reset_caches()
    print(json.dumps(ocr_service.ocr_image(sys.argv[1]), ensure_ascii=False))
except Exception as exc:  # a raise here is itself a G6 finding
    print(json.dumps({"raised": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
"""


def fallback_probes(sample_path: str) -> dict:
    """G6: ocr-core absent / pytesseract absent / tesseract binary absent /
    everything absent. Each probe must return a result dict, never raise."""
    probes = {
        "ocr_core_absent": {"OCR_EQUIV_BLOCK": "ocr_core"},
        "pytesseract_absent": {"OCR_EQUIV_BLOCK": "pytesseract"},
        "all_python_deps_absent": {"OCR_EQUIV_BLOCK": "ocr_core,pytesseract,paddleocr"},
        "tesseract_binary_absent": {"PATH": "/nonexistent-ocr-equiv"},
        # G6 gap probe: ocr-core present but its tesseract engine module is
        # broken, paddle absent, while pytesseract+binary (legacy) would
        # succeed. ocr_image only falls back when the engine list is empty,
        # so this is expected to FAIL until the gap is fixed.
        "core_tesseract_broken_legacy_ok": {
            "OCR_EQUIV_BLOCK": "ocr_core.engines.tesseract,paddleocr"},
    }
    out = {}
    for name, extra in probes.items():
        env = {**os.environ, **extra}
        proc = subprocess.run(
            [sys.executable, "-c", _CHILD, sample_path],
            capture_output=True, text=True, env=env, timeout=120)
        try:
            result = json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception:
            result = {"unparseable_stdout": proc.stdout[-300:],
                      "stderr": proc.stderr[-300:]}
        out[name] = {"returncode": proc.returncode, "result": result}
    return out


def environment() -> dict:
    version = langs = None
    if shutil.which("tesseract"):
        version = subprocess.run(["tesseract", "--version"], capture_output=True,
                                 text=True).stdout.splitlines()[0]
        langs = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                               text=True).stdout.splitlines()[1:]
    return {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "tesseract_binary": shutil.which("tesseract"),
        "tesseract_version": version,
        "tesseract_langs": langs,
        "pytesseract": _importable("pytesseract"),
        "paddleocr": _importable("paddleocr"),
        "ocr_core": _importable("ocr_core"),
        "pymupdf": _importable("fitz"),
    }


def _importable(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


# ---------------------------------------------------------------- report
def aggregate(rows: dict) -> dict:
    agg = {}
    for path_key in ("old_legacy", "new_ocr_core"):
        cells = [r[path_key] for r in rows.values()]
        agg[path_key] = {
            "samples": len(cells),
            "successes": sum(c["success"] for c in cells),
            "failures": sum(not c["success"] for c in cells),
            "mean_cer_l1": round(statistics.mean(c["cer_l1"] for c in cells), 4),
            "mean_wer_l1": round(statistics.mean(c["wer_l1"] for c in cells), 4),
            "critical_missing_total": sum(len(c["critical"]["missing"]) for c in cells),
            "reading_order_ok": sum(
                c["reading_order"]["in_order"] and not c["reading_order"]["missing_anchors"]
                for c in cells),
            "median_latency_s": round(
                statistics.median(c["latency_s_median"] for c in cells), 4),
        }
    return agg


def render_md(report: dict) -> str:
    lines = [
        "# OCR consumer equivalence — measured run",
        "",
        f"- intelli-file-manager: `{report['intelli_sha']}`",
        f"- ocr-core under test: `{report['ocr_core_sha']}`",
        f"- environment: `{json.dumps(report['environment'], ensure_ascii=False)}`",
        "",
        "| sample | path | ok | engine | CER L1 | WER L1 | critical missing | order | latency s |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for name, row in report["samples"].items():
        for key in ("old_legacy", "new_ocr_core"):
            c = row[key]
            lines.append(
                f"| {name} | {key} | {c['success']} | {c['engine']} | "
                f"{c['cer_l1']} | {c['wer_l1']} | {c['critical']['missing']} | "
                f"{c['reading_order']['anchors_found']}/{c['reading_order']['anchors_total']} "
                f"in_order={c['reading_order']['in_order']} | {c['latency_s_median']} |")
    lines += ["", "## Aggregate", "", "```json",
              json.dumps(report["aggregate"], ensure_ascii=False, indent=2), "```",
              "", "## G6 fallback probes", "", "```json",
              json.dumps(report["fallback_probes"], ensure_ascii=False, indent=2), "```", ""]
    return "\n".join(lines)


def self_test() -> int:
    assert normalize_l1("ٱلْعِلْمُ") == "ٱلعلم"  # diacritics stripped, hamza kept
    assert cer_wer("جرعة 500 mg", "جرعة 500 mg")["cer_l1"] == 0.0
    assert cer_wer("abc", "adc")["cer_l1"] == round(1 / 3, 4)
    diff = critical_diff("Paracetamol 500 mg B12", "Paracetamol 50 mg")
    assert diff["missing"] == ["500 mg", "b12"], diff
    order = reading_order(["أولا التقييم", "ثانيا التصوير"], "ثانيا التصوير أولا التقييم")
    assert order["in_order"] is False and order["anchors_found"] == 2
    print("self-test OK: L1/CER/WER/critical-spans/reading-order")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--generate", metavar="DIR")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--samples", metavar="DIR")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--intelli-sha", default="unknown")
    parser.add_argument("--ocr-core-sha", default="unknown")
    parser.add_argument("--out-json")
    parser.add_argument("--out-md")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if args.generate:
        manifest = generate(Path(args.generate))
        print(json.dumps({k: v["sha256"] for k, v in manifest.items()},
                         ensure_ascii=False, indent=2))
        return 0
    if args.run:
        samples_dir = Path(args.samples or "ocr_equiv_samples")
        manifest_path = samples_dir / "manifest.json"
        manifest = (json.loads(manifest_path.read_text(encoding="utf-8"))
                    if manifest_path.exists() else generate(samples_dir))
        rows = run_paths(manifest, repeats=args.repeats)
        first_image = next(e["path"] for e in manifest.values() if e["kind"] == "image")
        report = {
            "intelli_sha": args.intelli_sha,
            "ocr_core_sha": args.ocr_core_sha,
            "environment": environment(),
            "samples": rows,
            "aggregate": aggregate(rows),
            "aggregate_images_only": aggregate(
                {k: v for k, v in rows.items() if v["kind"] == "image"}),
            "fallback_probes": fallback_probes(first_image),
        }
        if args.out_json:
            Path(args.out_json).write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.out_md:
            Path(args.out_md).write_text(render_md(report), encoding="utf-8")
        print(json.dumps(report["aggregate"], ensure_ascii=False, indent=2))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
