from pathlib import Path
import pymupdf4llm

def convert_pdf_to_md(pdf_path: Path, out_dir: Path) -> str:
    chunks = pymupdf4llm.to_markdown(str(pdf_path), page_chunks=True)

    # chunks should be a list (one item per page). If not, we make it a list anyway.
    if not isinstance(chunks, list):
        chunks = [chunks]

    page_count = len(chunks)

    md_parts = []
    for idx, ch in enumerate(chunks):
        # page number is always idx+1, regardless of metadata being missing/None
        page_no = idx + 1

        # different versions may use different keys; handle both
        if isinstance(ch, dict):
            page_md = (ch.get("text") or ch.get("content") or "").strip()
        else:
            page_md = str(ch).strip()

        md_parts.append(f"\n\n--- PAGE {page_no} / {page_count} ---\n")
        if page_md:
            md_parts.append(page_md)

    out_dir.mkdir(parents=True, exist_ok=True)

    md = "\n".join(md_parts).strip() + "\n"
    out_path = out_dir / (pdf_path.stem + ".md")
    out_path.write_text(md, encoding="utf-8")

    return md
