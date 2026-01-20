import os
from pathlib import Path
import yaml


from src.esg_funds_analysis.utils.pdf_to_md import convert_pdf_to_md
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
    data_content = "funds"
    data_format = "pdf"

    raw_pdfs_paths = list_data(params, data_level, data_content, data_format)

    for pdf_path in raw_pdfs_paths:

        out_md = Path(params["paths"]["intermediate"]["funds_dir"])

        md = convert_pdf_to_md(pdf_path, out_md)

        print(f"Wrote {out_md}/{pdf_path}")


if __name__ == "__main__":
    main()
