def render_scan_prompt(isin: str, name: str, aliases: list[str], chunk_text: str) -> str:
    return f"""You're 

You scan a prospectus chunk to see if it mentions the product.

Target product:
- ISIN: {isin}
- Name: {name}
- Aliases: {aliases}

Rules:
- Return mention=True if you see the ISIN OR a strong name match (allow abbreviations, partial forms).
- Do NOT decide if it is the correct product vs a similar one. Only detect possible mention.
- Provide a short evidence snippet copied from the chunk.

Chunk:
{chunk_text}
"""

def render_verify_prompt(isin: str, name: str, aliases: list[str], chunk_text: str) -> str:
    return f"""You verify whether this chunk is about the target product and whether the content is useful.

Target product:
- ISIN: {isin}
- Official name: {name}
- Known aliases/abbreviations: {aliases}

You MUST be strict:
- If the chunk refers to a different product (even similar name), set is_target=False.
- Prefer ISIN evidence. If only name evidence exists, require strong confirmation (e.g., consistent issuer, share class, exact ETF label, matching manager, etc.).
- Classify relevance:
  - direct: describes the product (strategy, ESG policy, objectives, risks, holdings, exclusions, SFDR, index methodology, etc.)
  - annex: mention in an index/table/overview/reference list that helps locate info but doesn't describe it
  - noise: incidental mention, legal boilerplate, generic marketing, or unrelated fund

If is_target=True and relevance in {{direct, annex}}:
- keep_text: extract the minimal contiguous portion to keep (do not paraphrase, keep original text).
Otherwise keep_text=null.

Chunk:
{chunk_text}
"""
