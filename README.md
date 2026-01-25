# ESG Fund Analyzer --- Advanced RAG for AMAS-aligned sustainability assessment

This project is an **advanced RAG pipeline** designed to transform
chaotic fund prospectuses (PDFs) into **regulated, traceable ESG
decisions** aligned with **AMAS self-regulation**.

A "simple RAG" approach (naive chunking + top-k retrieval) is typically
**not enough** here: the documents are long, heterogeneous,
multilingual, and the evaluation criteria require strict regulatory
grounding and auditable evidence.

The most critical issue is that fund names are highly ambiguous:

-   Multiple share classes of the same product
-   Very similar product names across ranges
-   Abbreviations, marketing aliases, and ISIN-dependent variants

As a result, a naive vector or hybrid search frequently retrieves chunks that refer to other funds with similar names. This makes “retrieve-then-reason” unsafe: the model may confidently reason on the wrong product.
This pipeline therefore treats product identification as a first-class problem, with explicit alias detection, strict LLM verification, and region-level consolidation before any regulatory reasoning happens.

> **From chaotic PDFs to regulated, traceable ESG decisions.**

------------------------------------------------------------------------

## Why this exists

Manual sustainability assessment of funds is often: - **Slow** and
**time-consuming** (hundreds of pages per prospectus) - **Costly**
(significant analyst time) - **Hard to trace** (decisions often lack
consistent evidence linking) - **Fragile** (formats, languages, and
naming conventions vary strongly)

### Main challenges

-   Prospectuses are **unstructured PDFs**, with **inconsistent
    layouts** and **no stable schema**
-   Content is **spread across hundreds of pages**
-   Fund names appear under multiple **aliases / share classes /
    abbreviations**
-   Documents and regulation exist in **multiple languages (FR/EN/DE)**
-   Sustainability criteria must be evaluated **strictly against AMAS**
    (definitions, thresholds, exclusions, reporting requirements)

------------------------------------------------------------------------

## High-level architecture

The workflow is split into three stages:

1.  **AMAS rule understanding** (enrich questions with the regulation)
2.  **Prospectus evidence extraction** (find and consolidate relevant
    product context)
3.  **Decision with proofs** (answer yes/no with traceable sources)

![Global flow](./docs/diagram.png)

> The diagram above illustrates how AMAS analysis and prospectus
> extraction feed the AI analysis device.

------------------------------------------------------------------------

## Stage 1 --- AMAS analysis: from vague questions to enforceable rules

**Goal:** Transform an implicit / vague business question into a
**self-contained evaluation prompt**, grounded **only** in AMAS.

Pipeline (high level): - AMAS PDF → Markdown (e.g., PyMuPDF) -
Specialized AMAS agent - Enriches each question with: - definitions -
thresholds - conditions - implicit requirements (e.g., reporting,
exclusions, scope of assets) - Output: an **"enriched question"** that
is legally / regulatorily actionable

**Result:** A reusable prompt library (one-time batch), later used for
all funds.

------------------------------------------------------------------------

## Stage 2 --- Prospectus parsing: extract the right context (not "more context")

**Goal:** Build a **targeted, clean, traceable** context for a specific
product inside a noisy prospectus.

Pipeline: - PDF → structured Markdown with stable page markers
(pages/sections) - Product alias detection (ISIN, official name, share
class variants, abbreviations) - Chunking + **hybrid search**
(keywords + vector) - LLM filtering of candidate chunks (mention
detection → strict verification) - Merge extracted text into **coherent
evidence regions** (with page ranges)

**Result:** a product "evidence pack" containing: - product metadata -
evidence regions - page numbers - confidence signals

This stage is what makes the system robust: it avoids drowning the model
in irrelevant text and produces audit-friendly sources.

------------------------------------------------------------------------

## Stage 3 --- Decision with proofs (Product × Question)

For each pair *(Fund × Enriched Question)*:

**Inputs:** - Enriched AMAS question (rule + definitions + thresholds) -
Product evidence pack (targeted excerpts with pages)

**Agent output:** - **YES / NO / INSUFFICIENT** - A clear
**reasoning** - **Precise citations** (region_id, pages, verbatim or
near-verbatim quotes)

This produces decisions that are: - consistent - explainable - traceable
to exact pages in the prospectus

------------------------------------------------------------------------

## Outputs

Typical outputs follow this structure:

``` json
{
  "answer": "no",
  "reasoning": "...",
  "sources": [
    { "region_id": 7, "pages": "54", "quote": "..." }
  ],
  "_meta": {
    "isin": "CHxxxxxxxxxx",
    "fund_name": "Fund name",
    "question_id": "q01"
  }
}
```

------------------------------------------------------------------------

## Quick demo (Streamlit)

A quick-win Streamlit demo allows you to: - browse funds by **fund
name** - browse questions by **group** and **full question text** - view
answer + reasoning - preview cited PDF pages with highlight + navigation
(◀/▶)

Run:

``` bash
streamlit run app.py
```

------------------------------------------------------------------------

## Project structure (example)

-   `data/raw/funds/` --- input prospectus PDFs\
-   `data/intermediate/amas/` --- AMAS markdown per language\
-   `data/preprocessed/funds/` --- evidence packs (per fund)\
-   `data/preprocessed/amas/<lang>/` --- enriched prompts (per
    question)\
-   `data/answers/<isin>/qXX.json` --- final decisions

------------------------------------------------------------------------

## Notes

-   The system is designed for **batch processing** and
    **auditability**.
-   The "advanced RAG" part is not the embedding model: it's the
    **retrieval + verification + merging strategy** that makes the
    downstream decision reliable.
-   This repo intentionally focuses on the mechanics (traceable
    decisions from messy PDFs) rather than UI polish.
