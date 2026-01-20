from dataclasses import dataclass
import re
from typing import Dict, Any, TypedDict, Optional, Literal, List
from pydantic import BaseModel

class Chunk(BaseModel):
    chunk_id: str
    start_page: int
    end_page: int
    text: str
    meta: Dict[str, Any]

class ScanDecision(BaseModel):
    mention: bool
    mention_type: str
    evidence: str

class VerifyDecision(BaseModel):
    is_target: bool
    relevance: str
    confidence: float
    keep_text: str

class GraphState(TypedDict, total=False):
    product_isin: str
    product_name: str
    product_aliases: List[str]
    debug: bool
    md_path: str
    md_text: str
    md_pages: List[Dict[str, Any]]
    chunks: List[Dict[str, Any]]
    scan_results: List[Dict[str, Any]]
    verified_results: List[Dict[str, Any]]
    regions: List[Dict[str, Any]]
