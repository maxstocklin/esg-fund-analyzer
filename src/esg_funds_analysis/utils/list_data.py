from pathlib import Path
import pymupdf4llm
import os
from pathlib import Path
import yaml

def find_repo_root(marker: str = "params.yaml") -> Path:
    p = Path.cwd().resolve()
    for candidate in [p] + list(p.parents):
        if (candidate / marker).exists():
            return candidate
    raise FileNotFoundError(f"Could not find {marker} from {p}")

def list_data(params: dict, data_level: str, data_content: str, data_format: str):
    data_dir = Path(params["paths"][f"{data_level}"][f"{data_content}_dir"])
    data_dir = data_dir if data_dir.is_absolute() else (find_repo_root() / data_dir).resolve()

    glob_pat = params[f"{data_content}"].get("glob", f"*.{data_format}")
    limit = params[f"{data_content}"].get("limit")
    isin_prefix = params[f"{data_content}"].get("isin_prefix")

    files = sorted(data_dir.glob(glob_pat))
    if isin_prefix:
        files = [p for p in files if p.name.startswith(isin_prefix)]
    if limit:
        files = files[:limit]

    print("Found PDFs:", len(files))

    for p in files:
        yield p  # Path to PDF