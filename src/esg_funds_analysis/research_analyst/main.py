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

import asyncio
import json
from src.esg_funds_analysis.research_analyst.analysts import main_final_assistant

def main():
    params = load_params()
    funds_dir = Path(params["paths"]["preprocessed"]["funds_dir"])
    amas_dir = Path(params["paths"]["preprocessed"]["amas_dir"])
    out_dir = Path(params["paths"]["answers"])

    asyncio.run(main_final_assistant(params, concurrency=8))




if __name__ == "__main__":
    main()
