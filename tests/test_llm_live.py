"""Live check against a real OpenAI-compatible endpoint (e.g. local Ollama).

Skipped unless SENTINEL_LLM_BASE_URL is set:
    SENTINEL_LLM_BASE_URL=http://localhost:11434/v1 pytest tests/test_llm_live.py -s
"""

import os

import pytest
from test_investigator import TAKEOVER

from sentinel.config import get_settings
from sentinel.investigator import analyze, cited_ids
from sentinel.llm import build_narrator
from sentinel.retrieval import load_default_pack

pytestmark = pytest.mark.skipif(not os.getenv("SENTINEL_LLM_BASE_URL"),
                                reason="SENTINEL_LLM_BASE_URL not set")


def test_live_llm_narrative_is_grounded():
    d = analyze(TAKEOVER, load_default_pack(), build_narrator(get_settings()))
    print(f"\n[{d.narrator}] {d.narrative}")
    assert d.recommended_action == "block_card"
    assert cited_ids(d.narrative) <= {c.section_id for c in d.citations}
    assert d.narrative
