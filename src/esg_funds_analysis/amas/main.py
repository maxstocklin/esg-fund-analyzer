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


#!/usr/bin/env python3
import argparse
from pathlib import Path
import yaml
from openai import OpenAI

def load_questions(path: Path) -> list[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    questions = []
    for item in data["questions"]:
        q = item["question"].strip()
        if "sub" in item:
            q += " " + " ".join(s.strip() for s in item["sub"])
        questions.append(q)
    return questions


def load_prompt_template(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def call_llm(client: OpenAI, model: str, prompt: str) -> str:
    r = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
    )
    return r.choices[0].message.content

from src.esg_funds_analysis.amas.prompts import (
    render_amas_prompt_en,
    render_amas_prompt_fr,
    render_amas_prompt_de,
)
def load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))

def detect_lang_from_amas_filename(p: Path) -> str:
    # e.g. "AMAS Self-regulation FR.md" -> "fr"
    tokens = p.stem.lower().split()
    last = tokens[-1]
    if last in {"fr", "en", "de"}:
        return last
    # fallback: try find any token
    for t in tokens:
        if t in {"fr", "en", "de"}:
            return t
    return "unknown"

def main():
    params = load_params()

    questions_dir = Path(params["paths"]["questions_dir"])

    # Load full specs per language (concepts + groups + questions)
    SPECS = {
        "fr": load_yaml(questions_dir / "questions_fr.yml"),
        "en": load_yaml(questions_dir / "questions_en.yml"),
        "de": load_yaml(questions_dir / "questions_de.yml"),
    }

    model = params["llm"]["model"]
    out_root = Path(params["paths"]["preprocessed"]["amas_dir"])

    # Locate AMAS md files
    amas_dir = list_data(params, "intermediate", "amas", "md")  # generator of Paths (as you found)

    client = OpenAI()
    out_root.mkdir(parents=True, exist_ok=True)

    RENDERERS = {
        "en": render_amas_prompt_en,
        "fr": render_amas_prompt_fr,
        "de": render_amas_prompt_de,
    }

    # Iterate AMAS markdowns (one per language)
    for amas_md in amas_dir:
        lang = detect_lang_from_amas_filename(amas_md)

        print(f"Lang detected: {lang} ({amas_md.name})")

        if lang not in RENDERERS:
            print(f"Skipping {amas_md.name}, unknown lang")
            continue

        spec = SPECS.get(lang)
        if not spec:
            print(f"No spec loaded for lang {lang}, skipping")
            continue

        # Validate minimal keys
        if "questions" not in spec:
            print(f"Invalid questions spec for lang {lang}: missing 'questions'")
            continue

        render_prompt = RENDERERS[lang]

        out_dir = out_root / lang
        out_dir.mkdir(parents=True, exist_ok=True)

        reference = amas_md.read_text(encoding="utf-8")
        questions = spec["questions"]
        concepts_catalog = spec.get("concepts", {}) or {}

        print(f"\n=== {lang.upper()} ({amas_md.name}) — {len(questions)} questions ===")

        # Compile each question prompt via LLM
        for q in questions:
            qid = q["id"]                          # e.g., "q01"
            qtext = q["text"]                      # question string
            required = q.get("concepts_required", [])
            on_missing = q.get("decision_policy", {}).get("on_missing", "insufficient")

            # Build intents mapping for only the required concepts
            concept_intents = {}
            for k in required:
                if k in concepts_catalog:
                    concept_intents[k] = (concepts_catalog[k] or {}).get("intent", "")

            compiler_prompt = render_prompt(
                reference_doc=reference,
                question=qtext,
                concepts_required=required,
                concept_intents=concept_intents,
                on_missing=on_missing,
            )

            print(f"{qid}…", end="", flush=True)
            compiled_prompt = call_llm(client, model, compiler_prompt)

            out_path = out_dir / f"{qid}.md"
            out_path.write_text(compiled_prompt, encoding="utf-8")
            print(" ok")

        print(f"Saved compiled prompts to: {out_dir}")

    print("\nDone.")



if __name__ == "__main__":
    main()
