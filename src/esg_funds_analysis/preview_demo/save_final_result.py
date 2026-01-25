import os
from pathlib import Path
import yaml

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
from pathlib import Path
import json
import yaml
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter


def load_params(path: str | Path = "params.yaml") -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def load_questions_map(questions_yml: Path) -> dict[str, str]:
    spec = yaml.safe_load(questions_yml.read_text(encoding="utf-8"))
    return {q["id"]: q.get("text", "") for q in spec.get("questions", [])}


def iter_answer_json_files(answers_root: Path):
    for isin_dir in sorted(answers_root.iterdir()):
        if not isin_dir.is_dir():
            continue
        for jf in sorted(isin_dir.glob("q*.json")):
            if jf.is_file():
                yield jf


def format_sources(sources: list[dict]) -> str:
    if not sources:
        return ""
    lines = []
    for s in sources:
        rid = s.get("region_id")
        pages = s.get("pages")
        quote = (s.get("quote") or "").strip().replace("\n", " ")
        # keep it readable
        lines.append(f'[region={rid} | pages={pages}] "{quote}"')
    return "\n".join(lines)


def build_excel(answers_root: Path, questions_map: dict[str, str], out_path: Path) -> Path:
    rows = []
    for jf in iter_answer_json_files(answers_root):
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue

        meta = data.get("_meta") or {}
        qid = meta.get("question_id") or jf.stem

        rows.append({
            "isin": meta.get("isin") or jf.parent.name,
            "fund_name": meta.get("fund_name", ""),
            "question_id": qid,
            "question_text": questions_map.get(qid, ""),
            "answer": data.get("answer", ""),
            "reasoning": data.get("reasoning", ""),
            "sources": format_sources(data.get("sources") or []),
        })

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "answers"

    headers = ["isin", "fund_name", "question_id", "question_text", "answer", "reasoning", "sources"]
    ws.append(headers)

    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center")

    for r in rows:
        ws.append([r[h] for h in headers])

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{ws.max_row}"

    # Wrap long columns
    WRAP_COLS = {4, 6, 7}  # question_text, reasoning, sources
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=len(headers)):
        for cell in row:
            if cell.column in WRAP_COLS:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            else:
                cell.alignment = Alignment(vertical="top")

    # Column widths
    ws.column_dimensions["A"].width = 14   # isin
    ws.column_dimensions["B"].width = 40   # fund_name
    ws.column_dimensions["C"].width = 12   # question_id
    ws.column_dimensions["D"].width = 70   # question_text
    ws.column_dimensions["E"].width = 12   # answer
    ws.column_dimensions["F"].width = 90   # reasoning
    ws.column_dimensions["G"].width = 90   # sources

    # Optional: set a consistent row height (can be large file; comment if you prefer auto)
    for i in range(2, ws.max_row + 1):
        ws.row_dimensions[i].height = 80

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


# ---- Run ----
params = load_params()
answers_root = Path(params["paths"]["answers"]).resolve()
questions_fr = Path(params["paths"]["questions_dir"]) / "questions_fr.yml"

questions_map = load_questions_map(questions_fr)

out_path = answers_root / "_consolidated_answers.xlsx"
build_excel(answers_root, questions_map, out_path)
print(f"✅ Excel généré: {out_path}")
