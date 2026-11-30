import pytest

from sentinel.retrieval import BM25Index, load_default_pack, split_sections, tokenize

DOC = """# Title

Intro text that is not a section.

## [ABC-1] First rule
Cards used abroad need verification.

## Second rule without id
Gambling merchants are high risk.
"""


def test_tokenize_normalises_case_accents_stopwords_and_plurals():
    assert tokenize("The Cards were USED in São Paulo!") == ["card", "used", "sao", "paulo"]


def test_split_sections_uses_heading_ids_and_fallback_ids():
    sections = split_sections(DOC, fallback_prefix="DOC7")
    assert [s.section_id for s in sections] == ["ABC-1", "DOC7-2"]
    assert sections[0].title == "First rule"
    assert sections[1].title == "Second rule without id"
    assert "Gambling" in sections[1].text
    assert all("Intro text" not in s.text for s in sections)


def test_bm25_ranks_relevant_section_first_and_skips_zero_scores():
    index = BM25Index(split_sections(DOC, fallback_prefix="DOC7"))
    results = index.search("gambling merchant", k=5)
    assert results[0][0].section_id == "DOC7-2"
    assert all(score > 0 for _, score in results)
    assert index.search("zzzz unknown words", k=5) == []


def test_default_pack_has_stable_unique_ids():
    ids = [s.section_id for s in load_default_pack()]
    assert len(ids) == len(set(ids)) >= 12
    assert {"CARD-3.1", "CARD-3.2", "CARD-3.3", "ESC-4.1", "FP-6.1", "DATA-7.1"} <= set(ids)


RETRIEVAL_EVAL = [
    ("burst of small online charges at digital goods merchants", "CARD-3.1"),
    ("large purchase in a merchant category never used, from another country", "CARD-3.2"),
    ("several gambling transactions within a few hours", "CARD-3.3"),
    ("card not present purchase at night", "CARD-3.4"),
    ("customer travelling abroad confirmed the purchase", "FP-6.1"),
    ("how fast must the analyst act on a high score", "ESC-4.1"),
    ("customer already had a confirmed fraud before", "ESC-4.2"),
    ("can we call the phone number given by the merchant", "CUST-5.1"),
    ("may notes include the full card number", "DATA-7.1"),
    ("issue a new card after blocking", "CUST-5.2"),
    ("high score but no typology matches", "ESC-4.3"),
]


@pytest.mark.parametrize(("query", "expected"), RETRIEVAL_EVAL)
def test_retrieval_eval_expected_section_in_top3(query, expected):
    """SC-201: expected section in the top 3 for every evaluation query."""
    index = BM25Index(load_default_pack())
    top = [s.section_id for s, _ in index.search(query, k=3)]
    assert expected in top, (query, top)
