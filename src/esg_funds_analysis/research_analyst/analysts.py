import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from openai import AsyncOpenAI


def load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def iter_fund_packs(funds_dir: Path) -> List[Tuple[Path, Dict[str, Any]]]:
    packs = []
    for p in sorted(funds_dir.glob("*.json")):
        try:
            packs.append((p, load_json(p)))
        except Exception as e:
            print(f"[WARN] Failed to load {p}: {e}")
    return packs


def iter_amas_prompts(amas_lang_dir: Path) -> List[Tuple[str, str]]:
    """
    Returns list of (question_id, prompt_template_text).
    Assumes files q01.md, q02.md... (or any .md).
    """
    out = []
    for p in sorted(amas_lang_dir.glob("*.md")):
        qid = p.stem  # "q01"
        out.append((qid, p.read_text(encoding="utf-8")))
    return out


def build_sources_block(pack: Dict[str, Any], max_chars_per_region: int = 1200) -> str:
    regions = pack.get("evidence_regions") or pack.get("retrieval", {}).get("regions") or []
    lines = []
    for r in regions:
        rid = r.get("region_id")
        sp = r.get("start_page")
        ep = r.get("end_page")
        text = (r.get("text") or "").strip()
        if not text:
            continue
        if len(text) > max_chars_per_region:
            text = text[:max_chars_per_region] + "…"
        pages = f"{sp}" if sp == ep else f"{sp}-{ep}"
        lines.append(f"[REGION {rid} | pages {pages}]\n{text}\n")
    return "\n".join(lines).strip()


def render_final_eval_prompt(prompt_template: str, pack: Dict[str, Any]) -> str:
    """
    Takes the *compiled AMAS question prompt* (contains {excerpts}) and injects our structured sources.
    Also appends a strict JSON output contract.
    """
    sources_block = build_sources_block(pack)

    injected = prompt_template.replace("{excerpts}", sources_block)

    # Enforce final contract (even if template already has one)
    injected += """

====================
Strict output contract (MUST FOLLOW):
Return ONLY valid JSON. No markdown, no extra text.

Schema:
{
  "answer": "yes" | "no" | "insufficient",
  "reasoning": "<short but explicit reasoning, grounded in sources>",
  "sources": [
    {
      "region_id": <int>,
      "pages": "<start-end or single page>",
      "quote": "<verbatim or near-verbatim quote supporting the answer>"
    }
  ]
}

Rules:
- "sources" must contain at least 1 item if answer is "yes" or "no".
- Every source must quote from the provided regions (no paraphrase in quote).
- If answer is "insufficient", explain what is missing in reasoning, and sources may be [].
"""
    return injected.strip()


async def call_llm(client: AsyncOpenAI, model: str, prompt: str) -> str:
    resp = await client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
    )
    return resp.choices[0].message.content


def safe_parse_json(text: str) -> Dict[str, Any]:
    """
    Robust-ish parser: tries direct json.loads; if the model wraps JSON in text, extract first {...}.
    """
    try:
        return json.loads(text)
    except Exception:
        import re
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            raise
        return json.loads(m.group(0))


async def evaluate_one(
    sem: asyncio.Semaphore,
    client: AsyncOpenAI,
    model: str,
    fund_pack: Dict[str, Any],
    fund_path: Path,
    qid: str,
    prompt_template: str,
    out_dir: Path,
):
    async with sem:
        product = fund_pack.get("product", {}) or {}
        isin = product.get("isin", "UNKNOWN")
        fname = product.get("name", "UNKNOWN")

        prompt = render_final_eval_prompt(prompt_template, fund_pack)
        raw = await call_llm(client, model, prompt)

        # Save raw always (debug/audit)
        fund_out = out_dir / isin
        fund_out.mkdir(parents=True, exist_ok=True)
        (fund_out / f"{qid}.raw.txt").write_text(raw, encoding="utf-8")

        # Parse JSON result and enrich with metadata
        try:
            parsed = safe_parse_json(raw)
            parsed["_meta"] = {
                "isin": isin,
                "fund_name": fname,
                "fund_pack": str(fund_path),
                "question_id": qid,
            }
            (fund_out / f"{qid}.json").write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
            return True, isin, qid, None
        except Exception as e:
            err = f"{e.__class__.__name__}: {e}"
            (fund_out / f"{qid}.error.txt").write_text(err, encoding="utf-8")
            return False, isin, qid, err


async def main_final_assistant(params: Dict[str, Any], concurrency: int = 8):
    model = params["llm"]["model"]  # set to "gpt-4o"
    funds_dir = Path(params["paths"]["preprocessed"]["funds_dir"])
    amas_dir = Path(params["paths"]["preprocessed"]["amas_dir"])
    out_dir = Path(params["paths"]["answers"])
    out_dir.mkdir(parents=True, exist_ok=True)

    client = AsyncOpenAI()
    sem = asyncio.Semaphore(concurrency)

    fund_packs = iter_fund_packs(funds_dir)

    tasks = []
    for fund_path, pack in fund_packs:
        # Detect language from pack if you store it; else infer from available prompt sets
        # For now: assume pack["language"] exists OR default to "fr"
        lang = (pack.get("product", {}) or {}).get("language") or pack.get("language") or "fr"

        lang_prompts_dir = amas_dir / lang
        if not lang_prompts_dir.exists():
            print(f"[WARN] No AMAS prompts for lang={lang} at {lang_prompts_dir}, skipping {fund_path.name}")
            continue

        prompts = iter_amas_prompts(lang_prompts_dir)

        for qid, prompt_template in prompts:
            tasks.append(
                evaluate_one(
                    sem=sem,
                    client=client,
                    model=model,
                    fund_pack=pack,
                    fund_path=fund_path,
                    qid=qid,
                    prompt_template=prompt_template,
                    out_dir=out_dir,
                )
            )

    results = await asyncio.gather(*tasks, return_exceptions=False)
    ok = sum(1 for r in results if r[0] is True)
    bad = sum(1 for r in results if r[0] is False)

    print(f"Done. OK={ok} FAIL={bad} total={len(results)}")

