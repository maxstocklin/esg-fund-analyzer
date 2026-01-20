"""normalize_file.py

Convert PDF files to Markdown using PyMuPDF4LLM.

- Recursively scans an input directory for PDFs.
- Converts each PDF to Markdown.
- Writes output to a mirrored folder structure under an output directory.
- Optionally includes per-page separators (page info) in the Markdown.
- Tries to be fast: skips up-to-date outputs and can run conversions in parallel.

Notebook-friendly: configure INPUT_DIR / OUTPUT_DIR at the bottom and run the cell.
"""

from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterable, Optional


# -----------------------------
# Imports (with helpful error)
# -----------------------------
try:
    import pymupdf4llm
except ImportError as e:
    raise ImportError(
        "PyMuPDF4LLM is not installed in this environment. Install with: \n"
        "  pip install pymupdf4llm\n"
        "If you're in Poetry: \n"
        "  poetry add pymupdf4llm\n"
    ) from e

try:
    import fitz  # PyMuPDF
except ImportError as e:
    raise ImportError(
        "PyMuPDF (fitz) is required for page counts / metadata. Install with: \n"
        "  pip install pymupdf\n"
    ) from e


# -----------------------------
# Core conversion
# -----------------------------
def _pdf_page_count(pdf_path: Path) -> int:
    """Fast-ish page count using PyMuPDF."""
    doc = fitz.open(str(pdf_path))
    try:
        return int(doc.page_count)
    finally:
        doc.close()


def convert_pdf_to_markdown(
    pdf_path: Path,
    output_path: Path,
    *,
    include_page_separators: bool = True,
    overwrite: bool = False,
) -> dict:
    """Convert a single PDF file to Markdown.

    Args:
        pdf_path: input PDF file path
        output_path: output Markdown file path
        include_page_separators: if True, writes "--- PAGE X / N ---" markers
        overwrite: if False, skips if output is newer than input

    Returns:
        A small stats dict for reporting.
    """
    pdf_path = Path(pdf_path)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Idempotency: skip if output exists and is newer (unless overwrite)
    if output_path.exists() and not overwrite:
        try:
            if output_path.stat().st_mtime >= pdf_path.stat().st_mtime:
                return {"status": "skipped", "pdf": str(pdf_path), "out": str(output_path)}
        except OSError:
            # if stat fails, just proceed
            pass

    t0 = time.time()

    try:
        if include_page_separators:
            page_count = _pdf_page_count(pdf_path)
            md_parts: list[str] = []
            for i in range(page_count):
                # Per-page conversion so we can insert page markers.
                # This is slower than one-shot conversion, but improves traceability.
                page_md = pymupdf4llm.to_markdown(str(pdf_path), pages=[i])
                page_md = (page_md or "").strip()
                md_parts.append(f"\n\n--- PAGE {i + 1} / {page_count} ---\n")
                if page_md:
                    md_parts.append(page_md)
            md_text = "\n".join(md_parts).strip() + "\n"
        else:
            # Fast path: one-shot conversion
            md_text = pymupdf4llm.to_markdown(str(pdf_path))
            md_text = (md_text or "").strip() + "\n"

        output_path.write_text(md_text, encoding="utf-8")
        dt = time.time() - t0
        return {
            "status": "ok",
            "pdf": str(pdf_path),
            "out": str(output_path),
            "seconds": round(dt, 3),
            "chars": len(md_text),
        }

    except Exception as e:
        dt = time.time() - t0
        return {
            "status": "error",
            "pdf": str(pdf_path),
            "out": str(output_path),
            "seconds": round(dt, 3),
            "error": f"{e.__class__.__name__}: {e}",
        }


# -----------------------------
# Batch processing
# -----------------------------
def iter_pdfs(input_dir: Path) -> Iterable[Path]:
    """Recursively yield PDFs under input_dir."""
    return input_dir.rglob("*.pdf")


def batch_convert_directory(
    input_dir: Path,
    output_dir: Path,
    *,
    include_page_separators: bool = True,
    overwrite: bool = False,
    max_workers: Optional[int] = None,
) -> list[dict]:
    """Convert all PDFs found under input_dir into output_dir, mirroring structure."""
    input_dir = Path(input_dir).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    pdfs = sorted(iter_pdfs(input_dir))
    print(f"Found {len(pdfs)} PDF(s) under {input_dir}")

    if not pdfs:
        return []

    # Default: reasonable concurrency for IO + CPU mix
    if max_workers is None:
        # keep it conservative; per-page conversion can be heavy
        max_workers = min(8, (os.cpu_count() or 4))

    results: list[dict] = []

    def _out_path(pdf_path: Path) -> Path:
        rel = pdf_path.relative_to(input_dir)
        return (output_dir / rel).with_suffix(".md")

    # Parallelize across PDFs (not pages) to keep memory stable.
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = []
        for pdf_path in pdfs:
            out_path = _out_path(pdf_path)
            futs.append(
                ex.submit(
                    convert_pdf_to_markdown,
                    pdf_path,
                    out_path,
                    include_page_separators=include_page_separators,
                    overwrite=overwrite,
                )
            )

        for fut in as_completed(futs):
            res = fut.result()
            results.append(res)
            if res["status"] == "ok":
                print(f"✓ OK   {Path(res['pdf']).name}  ({res.get('seconds', '?')}s)")
            elif res["status"] == "skipped":
                print(f"↷ SKIP {Path(res['pdf']).name}")
            else:
                print(f"✗ ERR  {Path(res['pdf']).name}  -> {res.get('error')}")

    # Summary
    ok = sum(1 for r in results if r["status"] == "ok")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    err = sum(1 for r in results if r["status"] == "error")
    total_s = round(sum(r.get("seconds", 0.0) for r in results if r["status"] == "ok"), 2)

    print(
        "\nDone. "
        f"OK={ok}, SKIP={skipped}, ERR={err}. "
        f"Total conversion time (OK only) ~ {total_s}s. "
        f"Output: {output_dir}"
    )

    return results


# -----------------------------
# Notebook-friendly entrypoint
# -----------------------------
# Configure these in your notebook cell and run.
# Example:
#   INPUT_DIR = Path("../../data/fonds")
#   OUTPUT_DIR = Path("../../data/fonds_md_pymu")
#   batch_convert_directory(INPUT_DIR, OUTPUT_DIR, include_page_separators=True)

if __name__ == "__main__":
    # Minimal CLI-like behavior when executed as a script.
    # In notebooks, call batch_convert_directory(...) directly.
    input_dir = Path(os.environ.get("INPUT_DIR", "../../data/fonds"))
    output_dir = Path(os.environ.get("OUTPUT_DIR", "../../data/fonds_md_pymu"))

    include_page = os.environ.get("INCLUDE_PAGE_SEPARATORS", "1") not in {"0", "false", "False"}
    overwrite = os.environ.get("OVERWRITE", "0") in {"1", "true", "True"}

    batch_convert_directory(
        input_dir,
        output_dir,
        include_page_separators=include_page,
        overwrite=overwrite,
    )
