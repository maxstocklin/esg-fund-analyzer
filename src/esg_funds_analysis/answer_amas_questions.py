import os
import json
import asyncio
import glob
import pandas as pd
from typing import List, Dict, Any
from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider
from openai import AsyncAzureOpenAI, RateLimitError
from tqdm.asyncio import tqdm

# Configuration
SERVICE_NAME = "cog-l7f7otqpptosg"
DEPLOYMENT_NAME = "gpt-4.1"
DATA_OUT_DIR = "data/out"
QUESTIONS_FILE = "data/amas/amas_enriched_questions_cleaned.json"
OUTPUT_CSV = "data/out/amas_answers.csv"
MAX_CONCURRENT_REQUESTS = 1

SYSTEM_PROMPT = """You are an expert financial compliance analyst. 
You are analyzing a financial fund's documentation to answer specific regulatory questions (AMAS).
You will be provided with:
1. Excerpts from the fund's documentation.
2. An enriched question with detailed criteria and what to look for.

Your task is to answer the question based ONLY on the provided text.

Required Output Format:
Return a valid JSON object with exactly two fields:
{
  "answer_status": "YES" | "NO" | "UNKNOWN",
  "answer_explanation": "Your detailed explanation quoting the text."
}

Use 'UNKNOWN' if the provided text does not contain enough information to answer.
"""


async def get_openai_client():
    token_provider = get_bearer_token_provider(DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")
    return AsyncAzureOpenAI(
        azure_endpoint=f"https://{SERVICE_NAME}.openai.azure.com",
        azure_ad_token_provider=token_provider,
        api_version="2024-08-01-preview",
    )


async def get_openai_response(
    client: AsyncAzureOpenAI, messages: List[Dict[str, str]], semaphore: asyncio.Semaphore
) -> str:
    async with semaphore:
        while True:
            try:
                response = await client.chat.completions.create(
                    model=DEPLOYMENT_NAME, messages=messages, temperature=0.0, response_format={"type": "json_object"}
                )
                return response.choices[0].message.content
            except RateLimitError:
                # Wait a bit before retrying
                await asyncio.sleep(5)
            except Exception as e:
                print(f"Error calling OpenAI: {e}")
                return "Error generating answer."


def create_prompt(content: str, question_data: Dict[str, Any]) -> str:
    return f"""
--- FUND DOCUMENTATION CONTENT ---
{content}

--- QUESTION DETAILS ---
**Enriched Question:** 
{question_data.get('enriched_question', '')}

**Original Question:** 
{question_data.get('original_question', '')}

**What to Look For:** 
{question_data.get('what_to_look_for', '')}

**AMAS Criteria:**
{question_data.get('amas_criteria', '')}

**Answer the question based on the documentation provided.**
"""


async def process_file_question(
    client: AsyncAzureOpenAI, semaphore: asyncio.Semaphore, filename: str, content: str, question: Dict[str, Any]
) -> Dict[str, Any]:
    print(f"Content length for {filename}: {len(content.split())} words")
    print(
        f"Content length for question {question.get('question_num')}: {len(question.get('enriched_question', '').split())} words"
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": create_prompt(content, question)},
    ]
    with open("data/prompts/debug_messages.jsonl", "w", encoding="utf-8") as debug_file:
        debug_file.write(json.dumps(messages[1]["content"]) + "\n")
    raw_response = await get_openai_response(client, messages, semaphore)

    try:
        data = json.loads(raw_response)
        status = data.get("answer_status", "UNKNOWN")
        explanation = data.get("answer_explanation", raw_response)
    except json.JSONDecodeError:
        status = "ERROR"
        explanation = raw_response

    return {
        "filename": filename,
        "question_num": question.get("question_num"),
        "original_question": question.get("original_question"),
        "enriched_question": question.get("enriched_question"),
        "answer_status": status,
        "answer_explanation": explanation,
    }


async def main():
    # 1. Load Questions
    if not os.path.exists(QUESTIONS_FILE):
        print(f"Questions file not found: {QUESTIONS_FILE}")
        return

    with open(QUESTIONS_FILE, "r", encoding="utf-8") as f:
        questions = json.load(f)
    print(f"Loaded {len(questions)} questions.")

    # 2. Find txt files
    txt_files = glob.glob(os.path.join(DATA_OUT_DIR, "*.txt"))
    if not txt_files:
        print(f"No .txt files found in {DATA_OUT_DIR}")
        return
    print(f"Found {len(txt_files)} text files to process.")

    # 3. Initialize OpenAI
    client = await get_openai_client()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    tasks = []

    # 4. Create tasks
    for file_path in txt_files:
        filename = os.path.basename(file_path)
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            if not content.strip():
                print(f"Skipping empty file: {filename}")
                continue

            for q in questions:
                tasks.append(process_file_question(client, semaphore, filename, content, q))
        except Exception as e:
            print(f"Error reading file {filename}: {e}")

    print(f"Starting {len(tasks)} QA tasks...")

    # 5. Run tasks
    results = []
    for f in tqdm(asyncio.as_completed(tasks), total=len(tasks)):
        result = await f
        results.append(result)

    # 6. Save results
    df = pd.DataFrame(results)
    # Sort for better readability
    df = df.sort_values(by=["filename", "question_num"])

    df.to_csv(OUTPUT_CSV, index=False)
    print(f"Detailed results saved to {OUTPUT_CSV}")


if __name__ == "__main__":
    asyncio.run(main())
