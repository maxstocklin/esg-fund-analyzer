from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st
import base64
import streamlit.components.v1 as components

# PyMuPDF
import fitz  # pip install pymupdf
from PIL import Image


# -----------------------------
# Optional: load params.yaml (if you have it)
# If you already have load_params() in your codebase, replace this with your import.
# -----------------------------
def load_params_fallback(params_path: str = "params.yaml") -> Dict[str, Any]:
    try:
        import yaml  # pip install pyyaml
    except Exception as e:
        raise RuntimeError("pyyaml not installed. Run: pip install pyyaml") from e
    p = Path(params_path)
    if not p.exists():
        raise FileNotFoundError(f"Cannot find {params_path}. Either run from repo root or hardcode paths.")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


# -----------------------------
# Helpers
# -----------------------------
from rapidfuzz import fuzz


def best_fuzzy_snippet(page_text: str, quote: str, window_chars: int = 420, step: int = 120):
    """
    Returns (score_0_100, snippet) or None
    """
    t = normalize_text_for_search(page_text or "")
    q = normalize_text_for_search(quote or "")
    if not t or not q:
        return None

    best_score = -1
    best_snip = ""

    # Slide a window over the page text
    max_start = max(1, len(t) - 20)
    for start in range(0, max_start, step):
        end = min(len(t), start + window_chars)
        chunk = t[start:end]
        score = fuzz.partial_ratio(q, chunk)  # 0..100
        if score > best_score:
            best_score = score
            best_snip = chunk
        if best_score >= 92:  # early exit
            break

    if best_score < 70:
        return None

    # Return a shorter piece that is more likely to be found on the PDF page
    snippet = best_snip[:160].strip()
    if len(snippet) > 40:
        return best_score, snippet

    return None

@st.cache_data(show_spinner=False)
def build_fund_index(answers_dir: Path) -> dict:
    """
    Returns:
      funds: {isin_dir: {"isin":..., "name":..., "dir": Path}}
      display: ["Fund Name (ISIN)", ...] aligned with keys
      display_to_isin: {display_str: isin_dir}
    """
    funds = {}
    for isin_dir in sorted([p for p in answers_dir.iterdir() if p.is_dir()]):
        # pick first q*.json to read meta
        qfiles = sorted(isin_dir.glob("q*.json"))
        fund_name = ""
        if qfiles:
            try:
                obj = read_json(qfiles[0])
                meta = obj.get("_meta", {}) or {}
                fund_name = meta.get("fund_name") or ""
            except Exception:
                pass

        isin = isin_dir.name
        if not fund_name:
            fund_name = isin  # fallback

        funds[isin] = {"isin": isin, "name": fund_name, "dir": isin_dir}

    # build display strings
    display = []
    display_to_isin = {}
    for isin, info in funds.items():
        disp = f"{info['name']} ({isin})" if info["name"] != isin else isin
        display.append(disp)
        display_to_isin[disp] = isin

    return {"funds": funds, "display": display, "display_to_isin": display_to_isin}


@st.cache_data(show_spinner=False)
def load_questions_spec(questions_yml: Path) -> dict:
    import yaml
    spec = yaml.safe_load(questions_yml.read_text(encoding="utf-8"))

    groups = {g["id"]: g.get("label", g["id"]) for g in spec.get("groups", [])}
    questions = {}
    q_to_group = {}

    for q in spec.get("questions", []):
        qid = q["id"]
        questions[qid] = q
        q_to_group[qid] = q.get("group_id")

    # Also map group -> list of question ids (in file order)
    group_to_qids = {gid: [] for gid in groups.keys()}
    for qid, gid in q_to_group.items():
        if gid in group_to_qids:
            group_to_qids[gid].append(qid)

    return {"raw": spec, "groups": groups, "questions": questions, "q_to_group": q_to_group, "group_to_qids": group_to_qids}


def build_question_label(q: dict) -> str:
    """
    Human-friendly label: include any_of subquestions in a compact way.
    """
    base = q.get("text", q.get("id", ""))
    if q.get("type") == "any_of" and q.get("subquestions"):
        subs = [sq.get("text", "").strip() for sq in q["subquestions"] if sq.get("text")]
        # keep it readable
        subs_preview = "; ".join(subs[:4])
        if len(subs) > 4:
            subs_preview += f"; … (+{len(subs)-4})"
        return f"{base}  —  {subs_preview}"
    return base


def read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))

@st.cache_data(show_spinner=False)
def get_pdf_page_count(pdf_path_str: str) -> int:
    doc = fitz.open(pdf_path_str)
    n = len(doc)
    doc.close()
    return n

@st.cache_data(show_spinner=False)
def render_pdf_page_png(pdf_path_str: str, page_num_1based: int, dpi: int = 160) -> bytes:
    doc = fitz.open(pdf_path_str)
    idx = max(0, min(len(doc) - 1, page_num_1based - 1))
    page = doc[idx]
    pix = page.get_pixmap(dpi=dpi)
    b = pix.tobytes("png")
    doc.close()
    return b

def list_funds_from_answers(answers_dir: Path) -> List[str]:
    # expects answers_dir/<ISIN>/qXX.json
    if not answers_dir.exists():
        return []
    funds = [p.name for p in answers_dir.iterdir() if p.is_dir()]
    funds.sort()
    return funds


def list_question_files(fund_dir: Path) -> List[Path]:
    # q01.json, q02.json ...
    files = sorted(fund_dir.glob("*.json"))
    # ignore any metadata files if you add them later
    files = [p for p in files if p.stem.lower().startswith("q")]
    return files


def normalize_text_for_search(s: str) -> str:
    # make PDF search more robust: collapse whitespace, remove weird hyphenation artifacts
    s = s.replace("\u00ad", "")  # soft hyphen
    s = re.sub(r"\s+", " ", s).strip()
    return s


def candidate_needles(quote: str) -> List[str]:
    """
    Build a list of progressively shorter needles to improve highlight hit rate.
    """
    q = (quote or "").strip()
    q = normalize_text_for_search(q)
    needles = []
    if not q:
        return needles

    # Most precise first
    needles.append(q)

    # Shorter slices (help when PDF has line breaks/hyphenation)
    if len(q) > 220:
        needles.append(q[:220].rstrip())
    if len(q) > 140:
        needles.append(q[:140].rstrip())
    if len(q) > 90:
        needles.append(q[:90].rstrip())

    # Add a mid substring (often helps when beginning contains heading noise)
    if len(q) > 180:
        needles.append(q[40:180].strip())

    # Deduplicate while preserving order
    out = []
    seen = set()
    for n in needles:
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def find_pdf_for_isin(raw_funds_dir: Path, isin: str) -> Optional[Path]:
    """
    Best-effort mapping:
    - First, look for filenames containing the ISIN (case-insensitive)
    - Else, return None (user can pick manually from a dropdown)
    """
    if not raw_funds_dir.exists():
        return None

    isin_u = (isin or "").upper().strip()
    if not isin_u:
        return None

    # Fast path: direct match
    hits = []
    for p in raw_funds_dir.rglob("*.pdf"):
        if isin_u in p.name.upper():
            hits.append(p)
    hits.sort()
    return hits[0] if hits else None


def list_all_pdfs(raw_funds_dir: Path, limit: int = 500) -> List[Path]:
    if not raw_funds_dir.exists():
        return []
    pdfs = sorted(raw_funds_dir.rglob("*.pdf"))
    return pdfs[:limit]


@dataclass
class SourceRef:
    region_id: Optional[int]
    pages: Optional[str]
    quote: str


def parse_sources(answer_obj: Dict[str, Any]) -> List[SourceRef]:
    srcs = answer_obj.get("sources", []) or []
    out: List[SourceRef] = []
    for s in srcs:
        rid = s.get("region_id")
        pages = s.get("pages")
        quote = s.get("quote") or ""
        try:
            rid_int = int(rid) if rid is not None and str(rid).strip() != "" else None
        except Exception:
            rid_int = None
        out.append(SourceRef(region_id=rid_int, pages=str(pages) if pages is not None else None, quote=quote))
    return out


def parse_pages_to_page_numbers(pages: Optional[str]) -> List[int]:
    """
    Accepts:
    - "12" -> [12]
    - "12-13" -> [12, 13]
    - "12–13" -> [12, 13]
    """
    if not pages:
        return []
    s = pages.strip()
    s = s.replace("–", "-")
    m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", s)
    if m:
        a = int(m.group(1))
        b = int(m.group(2))
        if a <= b and (b - a) <= 10:
            return list(range(a, b + 1))
        return [a, b]
    m2 = re.match(r"^\s*(\d+)\s*$", s)
    if m2:
        return [int(m2.group(1))]
    # fallback: extract any integers
    nums = [int(x) for x in re.findall(r"\d+", s)]
    return nums[:5]

@st.cache_data(show_spinner=False)
def render_pdf_page_with_highlights_v2(
    pdf_path_str: str,
    page_num_1based: int,
    quote: str,
    dpi: int = 160,
    use_fuzzy: bool = True,
) -> tuple[bytes, bool, int, dict]:
    """
    Returns: (png_bytes, found_any, match_count_total, debug_info)
    debug_info = {"method": "...", "needle": "...", "fuzzy_score": int|None}
    """
    pdf_path = Path(pdf_path_str)
    doc = fitz.open(str(pdf_path))
    page_index = max(0, page_num_1based - 1)
    page_index = min(page_index, len(doc) - 1)
    page = doc[page_index]

    debug = {"method": None, "needle": None, "fuzzy_score": None}

    # 1) strict-ish search using your needles
    needles = candidate_needles(quote)
    found_any = False
    total_matches = 0

    for needle in needles:
        rects = page.search_for(needle)
        if rects:
            found_any = True
            total_matches = len(rects)
            debug["method"] = "exact_search"
            debug["needle"] = needle
            for r in rects[:100]:
                page.add_highlight_annot(r)
            break

    # 2) fallback: rapidfuzz -> find best snippet on this page text, then search_for(snippet)
    if (not found_any) and use_fuzzy and quote:
        page_text = page.get_text("text") or ""
        fuzzy = best_fuzzy_snippet(page_text, quote)
        if fuzzy:
            score, snip = fuzzy
            debug["fuzzy_score"] = int(score)

            # try search on that snippet
            rects = page.search_for(snip)
            if not rects and len(snip) > 80:
                # try mid slice (often better if headings differ)
                rects = page.search_for(snip[25:120].strip())

            if rects:
                found_any = True
                total_matches = len(rects)
                debug["method"] = "fuzzy_snippet_search"
                debug["needle"] = snip
                for r in rects[:12]:
                    page.add_highlight_annot(r)

    pix = page.get_pixmap(dpi=dpi)
    png_bytes = pix.tobytes("png")
    doc.close()
    return png_bytes, found_any, total_matches, debug

@st.cache_data(show_spinner=False)
def render_pdf_page_with_highlights(
    pdf_path_str: str,
    page_num_1based: int,
    quote: str,
    dpi: int = 160,
) -> Tuple[bytes, bool, int]:
    """
    Returns: (png_bytes, found_any, match_count_total)
    """
    pdf_path = Path(pdf_path_str)
    doc = fitz.open(str(pdf_path))
    page_index = max(0, page_num_1based - 1)
    if page_index >= len(doc):
        page_index = len(doc) - 1
    page = doc[page_index]

    needles = candidate_needles(quote)
    found_any = False
    total_matches = 0

    # highlight matches
    for needle in needles:
        rects = page.search_for(needle)
        if rects:
            found_any = True
            total_matches += len(rects)
            for r in rects[:12]:
                page.add_highlight_annot(r)
            # If we found matches for a more specific needle, stop early
            break

    pix = page.get_pixmap(dpi=dpi)
    png_bytes = pix.tobytes("png")
    doc.close()
    return png_bytes, found_any, total_matches


# -----------------------------
# Streamlit App
# -----------------------------
st.set_page_config(page_title="ESG Funds Research Assistant", layout="wide")
st.title("ESG Funds Research Assistant")

# with st.sidebar:
#     st.header("Paths")

#     # Load params and resolve directories
#     params_path = st.text_input("params.yaml path", value="params.yaml")
#     try:
#         params = load_params_fallback(params_path)
#         answers_dir = Path(params["paths"]["answers"]).resolve()
#         raw_funds_dir = Path(params["paths"]["raw"]["funds_dir"]).resolve()
#         st.success("Loaded params.yaml")
#     except Exception as e:
#         st.error(f"Could not load params.yaml: {e}")
#         st.stop()

#     st.caption(f"Answers: {answers_dir}")
#     st.caption(f"Raw PDFs: {raw_funds_dir}")

#     st.divider()
#     st.header("Settings")
#     dpi = st.slider("PDF render DPI", min_value=100, max_value=220, value=160, step=10)
#     show_raw_json = st.checkbox("Show raw JSON", value=False)
    # max_pdfs_dropdown = st.number_input("Max PDFs in manual dropdown", min_value=50, max_value=5000, value=500, step=50)

dpi = 160
max_pdfs_dropdown = 500
try:
    params = load_params_fallback("params.yaml")
    answers_dir = Path(params["paths"]["answers"]).resolve()
    raw_funds_dir = Path(params["paths"]["raw"]["funds_dir"]).resolve()
except Exception as e:
    st.error(f"Could not load params.yaml: {e}")
    st.stop()


fund_ids = list_funds_from_answers(answers_dir)
if not fund_ids:
    st.warning(f"No fund folders found under answers dir: {answers_dir}")
    st.stop()

col_left, col_right = st.columns([0.52, 0.48], gap="large")

with col_left:
    st.subheader("1) Select fund & question")

    # Load question spec (choose FR here; adapt if you have lang switch)
    questions_yml = Path(params["paths"]["questions_dir"]) / "questions_fr.yml"
    qspec = load_questions_spec(questions_yml)

    # Fund selector by name
    idx = build_fund_index(answers_dir)
    fund_display = st.selectbox("Fund", idx["display"], index=0)
    fund_id = idx["display_to_isin"][fund_display]         # ISIN folder
    fund_dir = idx["funds"][fund_id]["dir"]

    # Build an index of answers in this fund folder: question_id -> json_path
    qfiles = list_question_files(fund_dir)
    if not qfiles:
        st.warning(f"No question JSON files found under {fund_dir}")
        st.stop()

    qid_to_file = {}
    for p in qfiles:
        try:
            obj = read_json(p)
            qid = (obj.get("_meta") or {}).get("question_id")
            if qid:
                qid_to_file[qid] = p
        except Exception:
            pass

    # Group selector by label (only groups that exist in this fund results)
    available_qids = set(qid_to_file.keys())
    available_groups = []
    for gid, qids in qspec["group_to_qids"].items():
        if any(qid in available_qids for qid in qids):
            available_groups.append(gid)

    group_labels = [qspec["groups"][gid] for gid in available_groups]
    chosen_group_label = st.selectbox("Group", group_labels, index=0)
    chosen_group_id = available_groups[group_labels.index(chosen_group_label)]

    # Question selector by text (only those in group + present on disk)
    qids_in_group = [qid for qid in qspec["group_to_qids"].get(chosen_group_id, []) if qid in available_qids]
    if not qids_in_group:
        st.warning("No questions available for this group in the outputs.")
        st.stop()

    qlabels = [build_question_label(qspec["questions"][qid]) for qid in qids_in_group]
    chosen_q_label = st.selectbox("Question", qlabels, index=0)
    chosen_qid = qids_in_group[qlabels.index(chosen_q_label)]
    qfile = qid_to_file[chosen_qid]

    # Now read the selected answer JSON
    answer_obj = read_json(qfile)
    answer = (answer_obj.get("answer") or "").strip()
    reasoning = (answer_obj.get("reasoning") or "").strip()
    sources = parse_sources(answer_obj)

    meta = answer_obj.get("_meta", {}) or {}
    fund_name = meta.get("fund_name") or idx["funds"][fund_id]["name"]

    st.markdown(f"**Fund:** {fund_name}  \n**ISIN:** {fund_id}  \n**Question ID:** {chosen_qid}")

    # Nice status chip
    if answer.lower() in {"yes", "no"}:
        st.success(f"Answer: {answer.upper()}")
    elif answer.lower() in {"insufficient", "unknown"}:
        st.warning(f"Answer: {answer.upper() if answer else 'INSUFFICIENT'}")
    else:
        st.info(f"Answer: {answer if answer else '(missing)'}")

    st.markdown("**Reasoning**")
    st.write(reasoning if reasoning else "_(empty reasoning)_")

    st.markdown("**Sources**")
    if not sources:
        st.warning("No sources in this answer JSON.")
        selected_source_idx = None
    else:
        # Build labels
        labels = []
        for i, s in enumerate(sources, start=1):
            rid = f"R{s.region_id}" if s.region_id is not None else "R?"
            pg = s.pages or "pages ?"
            qpreview = (s.quote or "").strip()
            if len(qpreview) > 70:
                qpreview = qpreview[:70] + "…"
            labels.append(f"{i:02d}. {rid} | {pg} | {qpreview}")

        selected_source_label = st.radio("Pick a source to preview in PDF", labels, index=0)
        selected_source_idx = labels.index(selected_source_label)
        chosen = sources[selected_source_idx]

        st.caption(f"Region: {chosen.region_id} | Pages: {chosen.pages}")
        st.code(chosen.quote.strip() if chosen.quote else "(empty quote)", language="text")

with col_right:
    st.subheader("2) PDF Page Preview")

    # --- Resolve pdf_path ---
    auto_pdf = find_pdf_for_isin(raw_funds_dir, fund_id)
    if auto_pdf:
        pdf_path = auto_pdf
        # st.success(f"Auto-selected PDF: {pdf_path.name}")
    else:
        st.warning("Could not auto-match PDF by ISIN in filename. Pick manually:")
        pdfs = list_all_pdfs(raw_funds_dir, limit=int(max_pdfs_dropdown))
        if not pdfs:
            st.error(f"No PDFs found under {raw_funds_dir}")
            st.stop()
        pdf_path = st.selectbox("PDF file", pdfs, format_func=lambda p: p.name, index=0)

    if not pdf_path or not pdf_path.exists():
        st.error("PDF path does not exist.")
        st.stop()

    # --- Determine target page from selected source ---
    if "preview_page" not in st.session_state:
        st.session_state["preview_page"] = 1
    if "last_source_key" not in st.session_state:
        st.session_state["last_source_key"] = None

    pages_hint = None
    quote_for_highlight = ""

    if selected_source_idx is not None and sources:
        chosen = sources[selected_source_idx]
        pages_hint = chosen.pages
        quote_for_highlight = chosen.quote or ""

        # build a stable key for "the currently selected source"
        # (fund + question + source index is usually enough)
        source_key = f"{fund_id}|{qfile.stem}|{selected_source_idx}"

        # jump ONLY if source changed since last run
        if st.session_state["last_source_key"] != source_key:
            candidates = parse_pages_to_page_numbers(pages_hint)
            if candidates:
                st.session_state["preview_page"] = int(candidates[0])
            st.session_state["last_source_key"] = source_key

    # --- Navigation controls (+/-) ---
    n_pages = get_pdf_page_count(str(pdf_path))
    st.session_state["preview_page"] = max(1, min(n_pages, int(st.session_state["preview_page"])))

    nav1, nav2, nav3 = st.columns([0.14, 0.14, 0.72])

    with nav1:
        if st.button("◀︎", use_container_width=True):
            st.session_state["preview_page"] = max(1, st.session_state["preview_page"] - 1)
            st.rerun()

    with nav2:
        if st.button("▶︎", use_container_width=True):
            st.session_state["preview_page"] = min(n_pages, st.session_state["preview_page"] + 1)
            st.rerun()

    with nav3:
        # do_highlight = st.checkbox("Highlight quote (best effort)", value=True)
        do_highlight = st.checkbox("Highlight quote", value=True)
        # use_fuzzy = st.checkbox("Fuzzy match (RapidFuzz)", value=True)
        use_fuzzy = True

    # --- Render page (optionally highlight quote) ---
    page_to_show = int(st.session_state["preview_page"])


    page_to_show = int(st.session_state["preview_page"])

    if do_highlight and quote_for_highlight:
        img_bytes, found_any, match_count, dbg = render_pdf_page_with_highlights_v2(
            str(pdf_path),
            page_to_show,
            quote_for_highlight,
            dpi=int(dpi),
            use_fuzzy=use_fuzzy,
        )
        st.image(Image.open(io.BytesIO(img_bytes)), caption=f"{pdf_path.name} — page {page_to_show}", use_container_width=True)

        # Debug / UX
        if found_any:
            # st.success(f"Highlight ok ({match_count} match(es)) — method={dbg.get('method')}")
            if dbg.get("fuzzy_score") is not None:
                st.caption(f"Fuzzy score: {dbg['fuzzy_score']}/100")
        else:
            st.warning("No highlight found. Try +/- 1 page, or shorten quote.")
            if dbg.get("fuzzy_score") is not None:
                st.caption(f"Best fuzzy score on page: {dbg['fuzzy_score']}/100 (below match threshold)")
    else:
        img_bytes = render_pdf_page_png(str(pdf_path), page_to_show, dpi=int(dpi))
        st.image(Image.open(io.BytesIO(img_bytes)), caption=f"{pdf_path.name} — page {page_to_show}", use_container_width=True)

st.divider()
st.caption(
    "Tip: For best highlighting, ensure your answer JSON 'sources' include short, verbatim quotes and correct pages. "
    "This demo highlights by text search (no bounding boxes needed)."
)
