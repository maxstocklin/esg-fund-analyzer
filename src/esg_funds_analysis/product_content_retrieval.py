import os
import re
import json
import asyncio
import pandas as pd
from typing import List, Dict, Any
from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider
from openai import AsyncAzureOpenAI
from tqdm.asyncio import tqdm

# Configuration
SERVICE_NAME = "cog-l7f7otqpptosg"
DEPLOYMENT_NAME = "gpt-4.1-mini"
DATA_FILE_PATH = "data/ubs_document_intelligence.md"  # Adjust if path differs relative to execution

UBS_PRODUCT = "UBS (Lux) BBG MSCI Global Liquid Corp Sust UCITS ETF acc"
ISHARES_PRODUCT = "iShares MSCI Emerging Markets Screened UCITS ETF"
# FUNDS_STOPWORDS = {
#     # generic fund wrappers
#     "fund", "funds", "solutions", "solution", "sicav", "sicar", "sa", "ag", "plc",
#     "limited", "ltd", "inc", "corp", "company", "co", "group",
#     # product structure / legal
#     "sub", "subfund", "sub-fund", "compartment", "share", "shares",
#     "class", "classes", "unit", ”units", "series",
#     "acc", "accumulating", "inc", "income", "dist", "distributing",
#     "hedged", "unhedged", "usd", "eur", "chf", "gbp", "jpy",
#     # common regulatory/product words
#     "ucits", "etf", "index", "tracker", "portfolio",
#     "swap", "synthetic", "physical",
#     # fluff that often appears in upstream names but not in docs
#     "the", "a", "an", "and", "of", "for", "to", "in", "on", "with", "by",
# }

PRODUCT_EXTRACTION_SYSTEM_PROMPT = """You are an expert financial analyst extracting information for a specific fund from a prospectus.

You will receive:
1. A **Target Fund Name**.
2. A **Text Paragraph** with its hierarchical headers (context).

**Your Goal:**
Extract ONLY the sentences that apply to the **Target Fund** OR that apply to **ALL funds** (general, fund-wide policies, risks, or definitions).

**Instructions:**
1. **Analyze:** Read the text and headers context carefully.
2. **Match:** Identify sentences that explicitly mention the **Target Fund** (or a very close variation/sub-fund of it).
3. **Generalize:** Identify sentences that apply generally to "the Company", "the Fund", "all sub-funds", or "all shareholders". Include these as they apply to the Target Fund.
4. **Exclude:** Ignore sentences that are strictly about *other* specific funds or products not matching the Target Fund.
5. **Format:** Return valid JSON.

**JSON Output Format:**
[
  {
    "sentence": "Extracted sentence text.",
    "type": "SPECIFIC" // or "GENERAL"
  }
]
If no sentences match, return an empty list [].
"""

PRODUCT_LINK_SYSTEM_PROMPT = """You are an expert financial analyst. Your task is to extract product-specific information from a financial fund prospectus.

You will receive a text paragraph along with its hierarchical headers (context). Your goal is to attribute each relevant sentence to the specific financial product(s) it describes.


**Instructions:**
1. **Analyze:** Read the text sentence by sentence, using the headers context to identify which product is being discussed.
2. **identify Products:** Extract the exact name of the product(s) or sub-fund(s). If a sentence refers to multiple products, list them all.
3. **Handle Generalities:** If a sentence applies to **all** products or the entire fund range, list the product as `"ALL"`.
4. **Filter:** If a sentence does not provide factual information about a product (e.g., document navigation, generic headers, or headers themselves), ignore it.
5. **Format:** Return ONLY a valid JSON array of objects.

**JSON Output Format:**
[
  {
    "sentence": "Exact text of the extracted sentence.",
    "products": ["Product A", "Product B"]
  },
  {
    "sentence": "Text applying to everyone.",
    "products": ["ALL"]
  }
]
"""

PRODUCT_LINK_QUERY = """List of headers: {}
Content: {}
"""

def parse_markdown_to_dataframe(file_path: str) -> pd.DataFrame:
    """
    Parses a markdown file into a DataFrame, where each row is a paragraph
    and columns 'Title' and 'Subtitle' track current headers in the document.
    """
    if not os.path.exists(file_path):
        # Fallback for running from root or src
        if os.path.exists(os.path.join("../../", file_path)):
            file_path = os.path.join("../../", file_path)
    
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    data_rows = []
    active_headers: Dict[int, str] = {}
    current_paragraph_lines = []
    
    def flush_paragraph(rows: List, p_lines: List[str], current_headers: Dict[int, str]):
        text = " ".join(p_lines).strip()
        if not text:
            return
        
        sorted_levels = sorted(current_headers.keys())
        titles_hierarchy = [current_headers[lvl] for lvl in sorted_levels]
        
        main_title = titles_hierarchy[0] if titles_hierarchy else None
        sub_title = titles_hierarchy[-1] if len(titles_hierarchy) > 1 else None
        
        rows.append({
            "Content": text,
            "Hierarchy": " > ".join(titles_hierarchy),
            "Title": main_title,
            "Subtitle": sub_title,
            "All_Headers": titles_hierarchy
        })

    for line in lines:
        stripped = line.strip()
        header_match = re.match(r'^(#+)\s+(.*)', stripped)
        
        if header_match:
            if current_paragraph_lines:
                flush_paragraph(data_rows, current_paragraph_lines, active_headers)
                current_paragraph_lines = []
            
            level = len(header_match.group(1))
            text = header_match.group(2).strip()
            
            active_headers = {l: t for l, t in active_headers.items() if l < level}
            active_headers[level] = text
            
        else:
            if not stripped:
                if current_paragraph_lines:
                    flush_paragraph(data_rows, current_paragraph_lines, active_headers)
                    current_paragraph_lines = []
            else:
                current_paragraph_lines.append(stripped)

    if current_paragraph_lines:
        flush_paragraph(data_rows, current_paragraph_lines, active_headers)

    return pd.DataFrame(data_rows)


def consolidate_product_text(df_input: pd.DataFrame) -> pd.DataFrame:
    """
    Parses the 'link_response' JSON column. 
    Expected JSON format: [{"sentence": "...", "products": ["Product A", "Product B"]}]
    Aggregates all sentences for each unique product into a single text block.
    """
    all_records = []
    
    for _, row in df_input.iterrows():
        response_str = row.get("link_response", "")
        if not isinstance(response_str, str) or not response_str.strip():
            continue
            
        try:
            cleaned_str = response_str.strip()
            if cleaned_str.startswith("```json"):
                cleaned_str = cleaned_str[7:]
            elif cleaned_str.startswith("```"):
                cleaned_str = cleaned_str[3:]
            if cleaned_str.endswith("```"):
                cleaned_str = cleaned_str[:-3]
            cleaned_str = cleaned_str.strip()
            
            parsed_data = json.loads(cleaned_str)
            
            if isinstance(parsed_data, dict):
                parsed_data = [parsed_data]
                
            if not isinstance(parsed_data, list):
                continue
                
            for item in parsed_data:
                if not isinstance(item, dict):
                    continue
                    
                sentence = item.get("sentence", "")
                products_val = item.get("products", [])
                
                product_list = []
                if isinstance(products_val, list):
                    product_list = products_val
                elif isinstance(products_val, str):
                    if "," in products_val:
                         product_list = [p.strip() for p in products_val.split(",")]
                    else:
                         product_list = [products_val]
                
                for prod in product_list:
                    prod_name = str(prod).strip()
                    if prod_name and prod_name.upper() != "NONE":
                        all_records.append({
                            "Product": prod_name,
                            "Sentence": sentence
                        })
                        
        except (json.JSONDecodeError, TypeError, AttributeError):
            continue

    df_detail = pd.DataFrame(all_records)
    
    if df_detail.empty:
        return pd.DataFrame(columns=["Product", "Sentence"])
    
    df_products = df_detail.groupby("Product")["Sentence"].apply(
        lambda x: " ".join(x)
    ).reset_index()
    
    return df_products


async def get_openai_response(client: AsyncAzureOpenAI, system_prompt: str, user_query: str, semaphore: asyncio.Semaphore) -> str:
    async with semaphore:
        while True:
            try:
                response = await client.chat.completions.create(
                    model=DEPLOYMENT_NAME,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_query}
                    ],
                    temperature=0.7
                )
                return response.choices[0].message.content
            except Exception as e:
                # Handle rate limits (429) by retrying indefinitely
                if hasattr(e, "status_code") and e.status_code == 429:
                    print("Rate limit reached (429). Retrying in 3 seconds...")
                    await asyncio.sleep(3)
                    continue
                
                # Handle other errors gracefully
                print(f"Error invoking OpenAI: {e}")
                return ""

async def process_async(df: pd.DataFrame, client: AsyncAzureOpenAI) -> pd.DataFrame:
    # Limit concurrency prevents hitting 429 Too Many Requests
    semaphore = asyncio.Semaphore(10) 
    
    tasks = []
    # We iterate over the DataFrame and create tasks
    # Using df.itertuples() is generally faster
    for row in df.itertuples():
        # content is row.link_query defined in main
        # But we need to construct it here or pass it pre-constructed
        query_text = row.link_query
        tasks.append(get_openai_response(client, PRODUCT_LINK_SYSTEM_PROMPT, query_text, semaphore))
    
    # Run all tasks
    results = await tqdm.gather(*tasks, desc="Processing LLM queries")
    
    # Assign results back
    df["link_response"] = results
    return df


PRODUCT_EXTRACTION_QUERY = """Target Fund: {}
List of headers: {}
Content: {}
"""

async def process_product_focus(df: pd.DataFrame, client: AsyncAzureOpenAI, target_product: str) -> pd.DataFrame:
    semaphore = asyncio.Semaphore(10)
    
    # Prepare query
    df["focus_query"] = df.apply(
        lambda x: PRODUCT_EXTRACTION_QUERY.format(target_product, x["All_Headers"], x["Content"]), axis=1
    )
    
    tasks = []
    for row in df.itertuples():
        tasks.append(get_openai_response(client, PRODUCT_EXTRACTION_SYSTEM_PROMPT, row.focus_query, semaphore))
    
    results = await tqdm.gather(*tasks, desc=f"Extracting for {target_product}")
    df["extraction_response"] = results
    return df

def consolidate_extraction(df_input: pd.DataFrame) -> str:
    """
    Consolidates ONLY the successful extractions (Specific or General) into one large text block.
    """
    all_sentences = []
    for _, row in df_input.iterrows():
        response_str = row.get("extraction_response", "")
        if not response_str or not response_str.strip():
            continue
            
        try:
            cleaned_str = response_str.strip()
            if cleaned_str.startswith("```json"): cleaned_str = cleaned_str[7:]
            elif cleaned_str.startswith("```"): cleaned_str = cleaned_str[3:]
            if cleaned_str.endswith("```"): cleaned_str = cleaned_str[:-3]
            
            data = json.loads(cleaned_str.strip())
            if isinstance(data, dict): data = [data]
            
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict) and 'sentence' in item:
                        all_sentences.append(item['sentence'])
        except:
            continue
            
    return "\n".join(all_sentences)

async def main_product_focus():
    print("Starting Product Focus Extraction...")
    
    credential = DefaultAzureCredential()
    token_provider = get_bearer_token_provider(
        credential, "https://cognitiveservices.azure.com/.default"
    )
    client = AsyncAzureOpenAI(
        azure_endpoint=f"https://{SERVICE_NAME}.openai.azure.com",
        api_version="2024-08-01-preview",
        azure_ad_token_provider=token_provider
    )

    configs = [
        {
            "file": "data/ubs_document_intelligence.md",
            "target": UBS_PRODUCT,
            "out": "data/out/ubs_focused_extract.txt"
        },
        {
            "file": "data/2_US46429B6719_ISHARES (US) MSCI CHINA ETF  USD.md",
            "target": ISHARES_PRODUCT,
            "out": "data/out/ishares_focused_extract.txt"
        }
    ]

    for cfg in configs:
        fpath = cfg['file']
        target = cfg['target']
        out_path = cfg['out']
        
        print(f"\nProcessing {target} from {fpath}...")
        
        if not os.path.exists(fpath):
            print(f"Skipping {fpath} - File not found")
            continue

        # Parse & Group
        df = parse_markdown_to_dataframe(fpath)
        df["headers_str"] = df["All_Headers"].apply(lambda h: ", ".join(h) if h else "")
        df_grouped = df.groupby("headers_str", as_index=False).agg({
            "All_Headers": "first",
            "Content": lambda x: "\n".join(x)
        })
        
        # Limit for demo purposes - remove .iloc[:20] for full run
        df_to_process = df_grouped.copy()
        
        # Run extraction
        df_processed = await process_product_focus(df_to_process, client, target)
        
        # Consolidate
        full_text = consolidate_extraction(df_processed)
        
        # Save
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(full_text)
        print(f"Saved extracted text to {out_path} ({len(full_text)} chars)")

    await client.close()
    await credential.close()

async def main():
    print("Starting Main Process...")
    
    # 1. Setup Client
    credential = DefaultAzureCredential()
    token_provider = get_bearer_token_provider(
        credential, "https://cognitiveservices.azure.com/.default"
    )
    
    client = AsyncAzureOpenAI(
        azure_endpoint=f"https://{SERVICE_NAME}.openai.azure.com",
        api_version="2024-08-01-preview",
        azure_ad_token_provider=token_provider
    )
    
    # 2. Parse Markdown
    print("Parsing Markdown file...")
    # Adjust path strategy if running from root
    file_path = DATA_FILE_PATH
    if not os.path.exists(file_path):
        print(f"File not found at {file_path}, assuming script ran from src/bcv_assist")
        # Try to find it relative to project root if possible but here let's assume CWD is project root
        # If user runs from src/bcv_assist, logic inside parse_markdown handles ../..
    
    df = parse_markdown_to_dataframe(file_path)
    print(f"DataFrame loaded with {len(df)} paragraphs.")
    
    # 3. Pre-processing (Grouping strategies)
    # The user notebook did grouping by 'All_Headers' to reduce calls
    df["headers_str"] = df["All_Headers"].apply(lambda headers: ", ".join(headers) if headers else "")
    
    # Group by headers to process sections together
    df_gb_headers = df.groupby("headers_str", as_index=False).agg({
        "All_Headers": "first",
        "Content": lambda x: "\n".join(x)
    })
    
    print(f"Grouped into {len(df_gb_headers)} sections based on headers.")
    
    # Create the query column
    df_gb_headers["link_query"] = df_gb_headers.apply(
        lambda x: PRODUCT_LINK_QUERY.format(x["All_Headers"], x["Content"]), axis=1
    )
    
    # Sample for testing if needed, or run full. 
    # User asked to "transform the current code", implying logic should remain.
    # Notebook took a sample: df_gb_headers.iloc[:10]
    # Here let's run a larger sample or make it configurable. 
    # For now, let's keep the sample logic or just process all if reasonable.
    # Grouped sections might be fewer than total paragraphs.
    
    # Let's process the first 20 for safety in this script unless user requested full.
    # "Take the content of this notebook" -> Notebook had `.iloc[:10]` on the grouped DF.
    df_to_process = df_gb_headers.copy()
    print(f"Processing {len(df_to_process)} sections asynchronously...")
    
    # 4. Async Execution
    df_processed = await process_async(df_to_process, client)
    
    # 5. Consolidate
    print("Consolidating results...")
    df_final = consolidate_product_text(df_processed)
    
    print("Top 5 results:")
    print(df_final.head())
    
    # Optionally save
    os.makedirs("data/out", exist_ok=True)
    df_final.to_csv("data/out/consolidated_products.csv", index=False)
    
    await client.close()
    await credential.close()

if __name__ == "__main__":
    # To run the original logic:
    # asyncio.run(main())
    
    # To run the new product-focused logic:
    asyncio.run(main_product_focus())
