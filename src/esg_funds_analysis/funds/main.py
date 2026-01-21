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

from src.esg_funds_analysis.funds.agentic_workflow import (
    run_batch_on_md_dir,
    build_state_from_md
)
def main():
    params = load_params()
    funds_dir = Path(params["paths"]["intermediate"]["funds_dir"])
    out_dir = Path(params["paths"]["preprocessed"]["funds_dir"])



    results = run_batch_on_md_dir(
        funds_dir,
        out_dir,
        debug=False
    )
    print([(r["isin"], r.get("regions_count"), r.get("error")) for r in results])







if __name__ == "__main__":
    main()
