from __future__ import annotations

from pathlib import Path
import re
import unicodedata
from typing import List, Dict, Any

from src.esg_funds_analysis.funds.data_structures import (
    Chunk,
    ScanDecision,
    VerifyDecision,
    GraphState,
)
from src.esg_funds_analysis.funds.prompts import (
    render_verify_prompt,
    render_scan_prompt,
)
from langchain_openai import ChatOpenAI


llm_fast = ChatOpenAI(model="gpt-4o-mini", temperature=0)   # scan
llm_smart = ChatOpenAI(model="gpt-4o", temperature=0)       # verify/classify

# Expected GraphState input keys:
# - md_path: path to the normalized markdown file (with --- PAGE i / N --- markers)
#   OR md_text: markdown content in-memory
# - product_isin, product_name, product_aliases

PAGE_SPLIT_RE = re.compile(r"\n--- PAGE (\d+)\s*/\s*(\d+) ---\n", re.MULTILINE)


def split_md_into_pages(md: str) -> List[Dict[str, Any]]:
    parts = PAGE_SPLIT_RE.split(md)
    pages: List[Dict[str, Any]] = []

    if not parts:
        return pages

    # If there is text before the first marker, treat it as page 1
    prelude = parts[0].strip()
    if prelude:
        pages.append({"page": 1, "page_count": None, "text": prelude})

    i = 1
    while i + 2 < len(parts):
        page_no = int(parts[i])
        page_count = int(parts[i + 1])
        page_text = parts[i + 2].strip()
        pages.append({"page": page_no, "page_count": page_count, "text": page_text})
        i += 3

    return pages

# -----------------------------
# Chunking (page-aware)
# -----------------------------

def est_tokens(text: str) -> int:
    """Very rough token estimate (good enough for window sizing).

    Rule of thumb: ~4 chars per token for English-ish / PDF text.
    """
    if not text:
        return 0
    return max(1, len(text) // 4)


def chunk_pages_token_windows(
    pages: List[Dict[str, Any]],
    target_tokens: int = 800,
    overlap_tokens: int = 120,
    max_chunks: int | None = None,
) -> List[Chunk]:
    """Create overlapping chunks across pages.

    Chunks are built by accumulating page texts until reaching target_tokens,
    then advancing with overlap.

    Each chunk text includes explicit page markers so downstream LLMs can cite.
    """
    if not pages:
        return []

    # Build a flat list of per-page blocks including marker + text
    blocks = []
    for p in pages:
        page_no = p["page"]
        page_count = p.get("page_count")
        marker = f"--- PAGE {page_no} / {page_count} ---\n"
        body = (p.get("text") or "").strip()
        blocks.append({
            "page": page_no,
            "page_count": page_count,
            "text": f"{marker}{body}".strip(),
        })

    chunks: List[Chunk] = []
    n = len(blocks)
    start_idx = 0

    while start_idx < n:
        cur_tokens = 0
        end_idx = start_idx
        buf: List[str] = []

        while end_idx < n and cur_tokens < target_tokens:
            t = blocks[end_idx]["text"]
            buf.append(t)
            cur_tokens += est_tokens(t)
            end_idx += 1

        if end_idx == start_idx:
            # safety
            end_idx = min(n, start_idx + 1)
            buf = [blocks[start_idx]["text"]]

        start_page = blocks[start_idx]["page"]
        end_page = blocks[end_idx - 1]["page"]
        text = "\n\n".join(buf).strip()
        chunk_id = f"p{start_page}-p{end_page}"

        chunks.append(Chunk(
            chunk_id=chunk_id,
            start_page=start_page,
            end_page=end_page,
            text=text,
            meta={
                "pages": list(range(start_page, end_page + 1)),
            },
        ))

        if max_chunks and len(chunks) >= max_chunks:
            break

        # Advance with overlap in tokens by moving start_idx forward, but keep
        # enough trailing pages from the previous window.
        if overlap_tokens <= 0:
            start_idx = end_idx
            continue

        # Walk backwards from end_idx to find an overlap start by tokens.
        overlap_start = end_idx - 1
        overlap_acc = 0
        while overlap_start >= start_idx:
            overlap_acc += est_tokens(blocks[overlap_start]["text"])
            if overlap_acc >= overlap_tokens:
                break
            overlap_start -= 1

        # Next start is the first page in the overlap (or end_idx if none)
        start_idx = max(overlap_start, start_idx + 1)

    return chunks


def make_hybrid_chunks(hybrid: dict, window_pages=3, stride_pages=1, max_chunks=None) -> List[Chunk]:
    """Backward-compatible wrapper.

    Previously this chunked fixed windows of pages from a `hybrid` structure.
    Now we prefer token windows (~800 tokens with overlap) using the markdown
    already enriched with page markers.

    `hybrid` can be either:
      - the old structure with hybrid["pages"][i]["llm_md"]
      - or a dict with `md_pages` already split

    This wrapper extracts page texts and delegates to `chunk_pages_token_windows`.
    """
    pages_in = []

    if isinstance(hybrid, dict) and "pages" in hybrid and hybrid["pages"]:
        # old hybrid shape
        for p in hybrid["pages"]:
            pages_in.append({
                "page": int(p.get("page_number")),
                "page_count": int(hybrid.get("meta", {}).get("page_count") or len(hybrid["pages"])),
                "text": (p.get("llm_md") or "").strip(),
            })
    elif isinstance(hybrid, dict) and "md_pages" in hybrid:
        pages_in = hybrid["md_pages"]

    return chunk_pages_token_windows(
        pages_in,
        target_tokens=800,
        overlap_tokens=120,
        max_chunks=max_chunks,
    )


from langgraph.graph import StateGraph, END


def dprint(state, *args):
    if state.get("debug", False):
        print(*args)


# -----------------------------
# Retrieval (keyword-first)
# -----------------------------

def normalize_text(s: str) -> str:
    """Lowercase + remove accents + collapse whitespace."""
    s = s or ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_for_search(s: str) -> str:
    return normalize_text(s)


def score_chunk_keyword(chunk_text: str, queries: List[str]) -> float:
    """Simple keyword scoring: counts occurrences (normalized)."""
    t = normalize_for_search(chunk_text)
    score = 0.0
    for q in queries:
        qn = normalize_for_search(q)
        if not qn:
            continue
        c = t.count(qn)
        if c:
            w = 5.0 if (len(qn) == 12 and qn[:2].isalpha()) else 1.0
            score += w * c
    return score


def retrieve_candidate_chunks(
    chunks: List[Chunk],
    isin: str | None,
    name: str | None,
    aliases: List[str] | None,
    top_k: int = 40,
) -> List[Chunk]:
    queries: List[str] = []
    if isin:
        queries.append(isin)
    if name:
        queries.append(name)
    if aliases:
        queries.extend([a for a in aliases if a])

    scored = []
    for ch in chunks:
        s = score_chunk_keyword(ch.text, queries)
        if s > 0:
            scored.append((s, ch))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [ch for _, ch in scored[:top_k]]

import re
import unicodedata
from typing import Iterable, List, Optional, Set, Tuple


# --- Normalization helpers ----------------------------------------------------

_STOPWORDS = {
    # generic fund wrappers
    "fund", "funds", "solutions", "solution", "sicav", "sicar", "sa", "ag", "plc",
    "limited", "ltd", "inc", "corp", "company", "co", "group",
    # product structure / legal
    "sub", "subfund", "sub-fund", "compartment", "umbrella", "share", "shares",
    "class", "classes", "unit", "units", "series",
    "acc", "accumulating", "inc", "income", "dist", "distributing",
    "hedged", "unhedged", "usd", "eur", "chf", "gbp", "jpy",
    # common regulatory/product words
    "ucits", "etf", "index", "tracker", "portfolio",
    "swap", "synthetic", "physical",
    # fluff that often appears in upstream names but not in docs
    "the", "a", "an", "and", "of", "for", "to", "in", "on", "with", "by",
}

# Keep some tokens even if they look like stopwords in certain contexts.
# e.g. "bank" is meaningful for you; don't stopword it.
_NEVER_DROP = {"ubs", "bank", "bonds", "bond", "sustainable", "development"}


def _strip_diacritics(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def normalize_text(s: str) -> str:
    """Lowercase, strip accents, normalize punctuation/spaces."""
    if not s:
        return ""
    s = _strip_diacritics(s)
    s = s.lower().strip()

    # Normalize separators to spaces
    s = re.sub(r"[\/\|\(\)\[\]\{\}]", " ", s)
    # Keep hyphenated words but normalize hyphens to spaces (fund docs vary)
    s = re.sub(r"[-–—]", " ", s)
    # Remove punctuation (keep alnum and spaces)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    # Collapse whitespace
    s = re.sub(r"\s+", " ", s).strip()
    return s


def tokenize(s: str) -> List[str]:
    s = normalize_text(s)
    if not s:
        return []
    return s.split()


def _is_isin(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", (s or "").strip().upper()))


def _unique_preserve_order(items: Iterable[str]) -> List[str]:
    seen = set()
    out = []
    for x in items:
        if not x:
            continue
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


# --- Alias generation ----------------------------------------------------------

def _drop_stopwords(tokens: List[str]) -> List[str]:
    out = []
    for t in tokens:
        if t in _NEVER_DROP:
            out.append(t)
            continue
        if t in _STOPWORDS:
            continue
        out.append(t)
    return out


def _generate_contiguous_ngrams(tokens: List[str], n_min: int = 2, n_max: int = 6) -> List[str]:
    """Generate contiguous n-grams from tokens, longer first."""
    toks = tokens[:]
    L = len(toks)
    out: List[str] = []
    for n in range(min(n_max, L), n_min - 1, -1):
        for i in range(0, L - n + 1):
            out.append(" ".join(toks[i : i + n]))
    return out


def _generate_brand_biased_ngrams(tokens: List[str], brand_tokens: Set[str], n_min: int = 2, n_max: int = 6) -> List[str]:
    """
    Generate n-grams that include at least one brand token if possible.
    Falls back to normal n-grams if no brand token found.
    """
    if not tokens:
        return []
    toks = tokens[:]
    brand_positions = [i for i, t in enumerate(toks) if t in brand_tokens]
    if not brand_positions:
        return _generate_contiguous_ngrams(toks, n_min=n_min, n_max=n_max)

    L = len(toks)
    out: List[str] = []
    for n in range(min(n_max, L), n_min - 1, -1):
        for i in range(0, L - n + 1):
            gram_tokens = toks[i : i + n]
            if any(t in brand_tokens for t in gram_tokens):
                out.append(" ".join(gram_tokens))
    return out


def build_robust_aliases(
    product_name: Optional[str],
    product_isin: Optional[str] = None,
    user_aliases: Optional[List[str]] = None,
    brand_tokens: Optional[Set[str]] = None,
    max_aliases: int = 40,
) -> List[str]:
    """
    Build a robust alias list for prospectus retrieval when upstream name differs from doc naming.

    Returns normalized aliases (lowercase, spaces), including:
      - ISIN (UPPER)
      - normalized full name
      - de-stopworded "core" name
      - brand-biased stems / n-grams
      - a few short stems (3-5 tokens) that often match doc references
    """
    brand_tokens = set(bt.lower() for bt in (brand_tokens or {"ubs", "ishares", "blackrock", "vanguard", "spdr", "invesco"}))

    aliases: List[str] = []

    # 1) ISIN (keep exact uppercase)
    if product_isin and _is_isin(product_isin):
        aliases.append(product_isin.strip().upper())

    # 2) User-provided aliases (normalize)
    for a in (user_aliases or []):
        na = normalize_text(a)
        if na:
            aliases.append(na)

    # 3) From product_name
    pn = product_name or ""
    pn_norm = normalize_text(pn)
    if pn_norm:
        aliases.append(pn_norm)

    pn_tokens = tokenize(pn)
    if pn_tokens:
        # core tokens (remove common fluff)
        core_tokens = _drop_stopwords(pn_tokens)

        # If we dropped too much, keep a softer version: only remove a subset (ucits/etf etc.)
        if len(core_tokens) < max(3, len(pn_tokens) // 3):
            soft_stop = {"ucits", "etf", "fund", "funds", "solutions", "subfund", "sub-fund", "compartment", "share", "class", "index", "tracker"}
            core_tokens = [t for t in pn_tokens if (t in _NEVER_DROP or t not in soft_stop)]

        core = " ".join(core_tokens).strip()
        if core and core != pn_norm:
            aliases.append(core)

        # 4) brand-biased n-grams (longer first)
        grams = _generate_brand_biased_ngrams(core_tokens or pn_tokens, brand_tokens, n_min=2, n_max=6)
        aliases.extend(grams[:25])  # cap raw grams

        # 5) a few short stems (3-5 tokens) that often appear verbatim in docs
        # Choose the "most meaningful" tokens by dropping short junk tokens (len<3) except brands.
        meaningful = [t for t in (core_tokens or pn_tokens) if (t in brand_tokens or len(t) >= 3)]
        if meaningful:
            # Prefer stems that start at a brand token position if present
            try:
                first_brand = next(i for i, t in enumerate(meaningful) if t in brand_tokens)
            except StopIteration:
                first_brand = 0

            window_source = meaningful[first_brand:] or meaningful
            for n in (5, 4, 3):
                if len(window_source) >= n:
                    aliases.append(" ".join(window_source[:n]))

            # Also add a non-brand stem (often docs omit "Fund Solutions"/umbrella)
            if len(meaningful) >= 4:
                aliases.append(" ".join(meaningful[-4:]))
            if len(meaningful) >= 3:
                aliases.append(" ".join(meaningful[-3:]))

    # 6) Clean, dedupe, and cap
    # Keep ISIN uppercase; normalize the rest.
    cleaned: List[str] = []
    for a in aliases:
        if _is_isin(a):
            cleaned.append(a.strip().upper())
        else:
            cleaned.append(normalize_text(a))

    # Remove too-short aliases (except ISIN)
    cleaned2: List[str] = []
    for a in cleaned:
        if _is_isin(a):
            cleaned2.append(a)
            continue
        if len(a) < 6:  # avoid "ubs" alone, "etf", etc.
            continue
        cleaned2.append(a)

    cleaned2 = _unique_preserve_order(cleaned2)

    # Optional: move best ones to front (ISIN, core, then longer aliases)
    def _priority(x: str) -> Tuple[int, int]:
        if _is_isin(x):
            return (0, -len(x))
        # prefer longer phrases early
        return (1, -len(x))

    cleaned2.sort(key=_priority)

    return cleaned2[:max_aliases]

def retrieve_chunks(state: GraphState) -> GraphState:
    """Load markdown, split into pages, chunk into ~800 token windows, then retrieve candidates."""
    print("retrieve_chunks")

    md_text = state.get("md_text")
    md_path = state.get("md_path")

    if md_text is None:
        if not md_path:
            raise ValueError(
                "Missing markdown input. Provide either: "
                "(a) state['md_path'] pointing to the normalized .md file with page markers, or "
                "(b) state['md_text'] containing the markdown content."
            )
        md_path_p = Path(md_path)
        if not md_path_p.exists():
            raise FileNotFoundError(
                f"md_path does not exist: {md_path_p}. "
                "Make sure you converted the PDF to markdown and pass the correct path."
            )
        md_text = md_path_p.read_text(encoding="utf-8", errors="replace")

    pages = split_md_into_pages(md_text)

    # Chunk by token windows with overlaps
    chunks = chunk_pages_token_windows(pages, target_tokens=800, overlap_tokens=120)
    aliases = build_robust_aliases(
        product_name=state.get("product_name"),
        product_isin=state.get("product_isin"),
        user_aliases=state.get("product_aliases") or [],
        brand_tokens={"ubs"},   # optionally pass known sponsor/brand tokens
    )

    candidates = retrieve_candidate_chunks(
        chunks,
        isin=state.get("product_isin"),
        name=state.get("product_name"),
        aliases=aliases,
        top_k=60,
    )

    # # Retrieve candidates by keyword hits (fast). Vector search can be added later.
    # isin = state.get("product_isin")
    # name = state.get("product_name")
    # aliases = state.get("product_aliases") or []

    # candidates = retrieve_candidate_chunks(chunks, isin=isin, name=name, aliases=aliases, top_k=60)

    # If nothing matched, fall back to scanning everything (bounded)
    if not candidates:
        candidates = chunks[: min(60, len(chunks))]

    state["chunks"] = [c.model_dump() if hasattr(c, "model_dump") else dict(c) for c in candidates]
    state["md_pages"] = pages
    return state


def scan_all_chunks(state: GraphState) -> GraphState:
    print("scan_all")

    # Safety: if upstream retrieval didn't run (e.g., old graph entrypoint / manual call)
    if "chunks" not in state or not state.get("chunks"):
        print("[SCAN] no chunks in state -> running retrieve_chunks(...) first")
        state = retrieve_chunks(state)

    structured = llm_fast.with_structured_output(ScanDecision)
    total = len(state["chunks"])
    dprint(state, f"[SCAN] total={total}")

    out = []
    for i, ch in enumerate(state["chunks"], 1):
        dprint(state, f"[SCAN] {i}/{total} {ch['chunk_id']} pages={ch['start_page']}-{ch['end_page']}")
        resp = structured.invoke(render_scan_prompt(
            isin=state["product_isin"],
            name=state["product_name"],
            aliases=state["product_aliases"],
            chunk_text=ch["text"][:12000],
        ))
        r = resp.model_dump()
        dprint(state, f"  -> mention={r['mention']} type={r['mention_type']} ev={r['evidence'][:80]!r}")
        out.append({**ch, "scan": r})

    state["scan_results"] = out
    dprint(state, f"[SCAN] mentions={sum(1 for x in out if x['scan']['mention'])}/{total}")
    return state


def verify_candidates(state: GraphState) -> GraphState:
    print("verify_candidates")
    structured = llm_smart.with_structured_output(VerifyDecision)
    candidates = [c for c in state["scan_results"] if c["scan"]["mention"]]
    dprint(state, f"[VERIFY] candidates={len(candidates)}")

    out = []
    for i, ch in enumerate(candidates, 1):
        dprint(state, f"[VERIFY] {i}/{len(candidates)} {ch['chunk_id']} pages={ch['start_page']}-{ch['end_page']}")
        resp = structured.invoke(render_verify_prompt(
            isin=state["product_isin"],
            name=state["product_name"],
            aliases=state["product_aliases"],
            chunk_text=ch["text"][:12000],
        ))
        v = resp.model_dump()
        dprint(state, f"  -> is_target={v['is_target']} rel={v['relevance']} conf={v['confidence']:.2f}")
        out.append({**ch, "verify": v})

    state["verified_results"] = out
    kept = [x for x in out if x["verify"]["is_target"] and x["verify"]["relevance"] in ("direct", "annex") and x["verify"]["keep_text"]]
    dprint(state, f"[VERIFY] kept={len(kept)}/{len(out)}")
    return state


def merge_into_regions(state: GraphState) -> GraphState:
    print("merge_into_regions")
    kept = [
        r for r in state["verified_results"]
        if r["verify"]["is_target"] and r["verify"]["relevance"] in ("direct", "annex") and r["verify"]["keep_text"]
    ]
    kept.sort(key=lambda x: (x["start_page"], x["end_page"]))
    dprint(state, f"[MERGE] kept_chunks={len(kept)}")

    regions = []
    current = None

    for r in kept:
        v = r["verify"]
        if current is None:
            current = {
                "region_id": len(regions) + 1,
                "start_page": r["start_page"],
                "end_page": r["end_page"],
                "texts": [v["keep_text"]],
                "sources": [{
                    "chunk_id": r["chunk_id"],
                    "pages": r["meta"]["pages"],
                    "relevance": v["relevance"],
                    "confidence": v["confidence"],
                }],
                "max_confidence": v["confidence"],
                "relevance": v["relevance"],
            }
            continue

        if r["start_page"] <= current["end_page"] + 1:
            current["end_page"] = max(current["end_page"], r["end_page"])
            current["texts"].append(v["keep_text"])
            current["sources"].append({
                "chunk_id": r["chunk_id"],
                "pages": r["meta"]["pages"],
                "relevance": v["relevance"],
                "confidence": v["confidence"],
            })

            current["max_confidence"] = max(current["max_confidence"], v["confidence"])
            if current["relevance"] != "direct" and v["relevance"] == "direct":
                current["relevance"] = "direct"
        else:
            current["text"] = "\n\n".join(current.pop("texts"))
            regions.append(current)
            current = {
                "region_id": len(regions) + 1,
                "start_page": r["start_page"],
                "end_page": r["end_page"],
                "texts": [v["keep_text"]],
                "sources": [{
                    "chunk_id": r["chunk_id"],
                    "pages": r["meta"]["pages"],
                    "relevance": v["relevance"],
                    "confidence": v["confidence"],
                }],
                "max_confidence": v["confidence"],
                "relevance": v["relevance"],
            }

    if current is not None:
        current["text"] = "\n\n".join(current.pop("texts"))
        regions.append(current)

    state["regions"] = regions
    dprint(state, f"[MERGE] regions={len(regions)}")
    return state


def build_graph():
    print("Building graph (entrypoint=retrieve)")
    g = StateGraph(GraphState)
    g.add_node("retrieve", retrieve_chunks)
    g.add_node("scan", scan_all_chunks)
    g.add_node("verify", verify_candidates)
    g.add_node("merge", merge_into_regions)

    g.set_entry_point("retrieve")
    g.add_edge("retrieve", "scan")
    g.add_edge("scan", "verify")
    g.add_edge("verify", "merge")
    g.add_edge("merge", END)
    return g.compile()


# -----------------------------
# Filename parsing
# -----------------------------

ISIN_RE = re.compile(r"(?<![A-Z0-9])[A-Z]{2}[A-Z0-9]{10}(?![A-Z0-9])")


def parse_filename_fund_info(pdf_path: Path) -> dict:
    stem = pdf_path.stem
    stem_up = stem.upper()

    m = ISIN_RE.search(stem_up)
    isin = m.group(0) if m else None

    name = stem
    name = re.sub(r"^\d+[_-]", "", name)  # leading "2_" / "2-"
    if isin:
        name = re.sub(re.escape(isin), "", name, flags=re.IGNORECASE)
    name = re.sub(r"^[_-]+", "", name)
    name = re.sub(r"[_-]+", " ", name).strip()

    return {"isin": isin, "name": name, "name_norm": normalize_text(name)}


# -----------------------------
# Batch runner over MD folder
# -----------------------------

def build_state_from_md(md_path: Path, *, debug: bool = False) -> dict:
    info = parse_filename_fund_info(md_path)
    return {
        "md_path": str(md_path),
        "product_isin": info.get("isin"),
        "product_name": info.get("name"),
        "product_aliases": [],
        "debug": debug,
    }


import json
from datetime import datetime

def build_evidence_pack(state: dict, final_state: dict) -> dict:
    regions = final_state.get("regions", []) or []
    md_pages = final_state.get("md_pages") or state.get("md_pages") or []
    page_count = (md_pages[-1].get("page_count") if md_pages else None)

    kept_chunks = [
        r for r in (final_state.get("verified_results") or [])
        if r.get("verify", {}).get("is_target")
        and r.get("verify", {}).get("relevance") in ("direct", "annex")
        and r.get("verify", {}).get("keep_text")
    ]

    return {
        "doc": {
            "md_path": state.get("md_path"),
            "page_count": page_count,
            "generated_at": datetime.utcnow().isoformat() + "Z",
        },
        "product": {
            "isin": state.get("product_isin"),
            "name": state.get("product_name"),
            "aliases": state.get("product_aliases", []),
        },
        "retrieval": {
            "candidate_chunks": len(state.get("chunks") or []),
            "kept_chunks": len(kept_chunks),
            "regions": len(regions),
        },
        "evidence_regions": regions,
    }



def run_batch_on_md_dir(md_dir: Path, out_dir: Path, debug: bool = False) -> list[dict]:
    """Run the graph for every .md file in a directory and save structured JSON outputs."""
    md_dir = Path(md_dir).resolve()
    md_files = sorted(md_dir.rglob("*.md"))

    print(f"Found {len(md_files)} markdown file(s) under {md_dir}")

    # Output directory: data/fonds_final_jsons/
    # out_dir = md_dir.parents[1] / "fonds_final_jsons"
    out_dir.mkdir(parents=True, exist_ok=True)

    graph = build_graph()  # compile once
    results: list[dict] = []

    for md_path in md_files:
        print(md_path)
        state = build_state_from_md(md_path, debug=debug)
        try:
            final_state = graph.invoke(state)

            pack = build_evidence_pack(state, final_state)

            out_path = out_dir / (md_path.stem + ".json")
            out_path.write_text(
                json.dumps(pack, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            results.append({
                "isin": pack["product"]["isin"],
                "name": pack["product"]["name"],
                "json_path": str(out_path),
                "regions": pack["retrieval"]["regions"],
            })

        except Exception as e:
            results.append({
                "md_path": str(md_path),
                "isin": state.get("product_isin"),
                "name": state.get("product_name"),
                "error": f"{e.__class__.__name__}: {e}",
            })

    return results