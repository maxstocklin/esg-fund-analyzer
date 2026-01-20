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



import os
from pathlib import Path
import yaml


from src.esg_funds_analysis.utils.list_data import list_data


def find_repo_root(marker: str = "params.yaml") -> Path:
    p = Path.cwd().resolve()
    for candidate in [p] + list(p.parents):
        if (candidate / marker).exists():
            return candidate
    raise FileNotFoundError(f"Could not find {marker} from {p}")

ROOT = find_repo_root()
os.chdir(ROOT)

def load_params(path: str = "params.yaml") -> dict:
    with open(ROOT / path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    params = load_params()

    data_level = "raw"
    data_content = "amas"
    data_format = "pdf"
    raw_pdfs_paths = list_data(params, data_level, data_content, data_format)

    for pdf_path in raw_pdfs_paths:
        out_md = Path(params["paths"]["intermediate"]["amas_dir"])
        convert_pdf_to_md(pdf_path, out_md)
        print(f"Wrote {out_md}/{pdf_path}")

    data_level = "raw"
    data_content = "funds"
    data_format = "pdf"
    raw_pdfs_paths = list_data(params, data_level, data_content, data_format)

    for pdf_path in raw_pdfs_paths:
        out_md = Path(params["paths"]["intermediate"]["funds_dir"])
        convert_pdf_to_md(pdf_path, out_md)
        print(f"Wrote {out_md}/{pdf_path}")


if __name__ == "__main__":
    main()
