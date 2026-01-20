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

def main():
    params = load_params()

    questions_dir = Path(params["paths"]["questions_dir"])

    QUESTIONS = {
        "fr": load_questions(questions_dir / "questions_fr.yml"),
        "en": load_questions(questions_dir / "questions_en.yml"),
        "de": load_questions(questions_dir / "questions_de.yml"),
    }

    model = params['llm']['model']
    model = params['llm']['model']
    out_root = Path(params["paths"]["preprocessed"]["amas_dir"])

    data_level = "intermediate"
    data_content = "amas"
    data_format = "md"
    amas_dir = list_data(params, data_level, data_content, data_format)


    client = OpenAI()

    out_root.mkdir(parents=True, exist_ok=True)

    RENDERERS = {
        "en": render_amas_prompt_en,
        "fr": render_amas_prompt_fr,
        "de": render_amas_prompt_de,
    }

    for amas_md in amas_dir:
        lang = amas_md.stem.lower().split()[-1]
        print(f"Lang: {lang}")
        if lang not in RENDERERS:
            print(f"Skipping {amas_md.name}, unknown lang")
            continue

        render_prompt = RENDERERS[lang]

        out_dir = out_root / lang
        out_dir.mkdir(parents=True, exist_ok=True)

        reference = amas_md.read_text(encoding="utf-8")
        print(f"\n=== {lang.upper()} ({amas_md.name}) ===")

        lang_questions = QUESTIONS.get(lang)
        if not lang_questions:
            print(f"No questions for lang {lang}, skipping")
            continue

        for i, q in enumerate(lang_questions, start=1):
            prompt = render_prompt(
                reference_doc=reference,
                question=q,
            )

            print(f"Q{i:02d}…", end="", flush=True)

            answer = call_llm(client, model, prompt)

            out_path = out_dir / f"q{i:02d}.md"
            out_path.write_text(answer, encoding="utf-8")
            print(" ok")

    print("\nDone.")


if __name__ == "__main__":
    main()
