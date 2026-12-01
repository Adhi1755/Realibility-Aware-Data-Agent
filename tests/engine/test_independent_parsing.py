"""The verifier parses dates and booleans with its own code; pin it to the executor so the two cannot drift apart."""

import pandas as pd
import pytest

from app.engine import verifier
from app.services.profiling import BOOLEAN_TOKENS, TRUE_TOKENS

DATES = [
    "2024-01-05", "2024-01-05 13:45:09", "2024-01-05T13:45:09", "2024-01-05 13:45", "2024/01/05", "2024/01/05 08:00:00",
    "01/05/2024", "12/31/2023", "01/05/2024 13:45:09", "01/05/2024 13:45", "05-Jan-2024", "5 Jan 2024", "05 January 2024",
    "Jan 5, 2024", "January 5, 2024", "Jan 5 2024", "2024-02-29", "1999-12-31", "2000-02-29 23:59:59",
]


@pytest.mark.parametrize("text", DATES)
def test_independent_parser_agrees_with_pandas(text):
    own = verifier.parse_date_independent(text)
    assert own is not None, f"verifier should parse {text!r} itself"
    assert own == pd.to_datetime(text, format="mixed").to_pydatetime()


@pytest.mark.parametrize("text", ["13/01/2024", "not a date", "2024-13-45", "", "01/05/24", "2024-01-05T13:45:09Z", "2024-01-05 13:45:09.123"])
def test_unsupported_text_is_left_to_the_fallback(text):
    assert verifier.parse_date_independent(text) is None


def test_boolean_tokens_match_the_executor():
    assert verifier._TRUE_TOKENS == frozenset(TRUE_TOKENS)
    assert verifier._TRUE_TOKENS | verifier._FALSE_TOKENS == frozenset(BOOLEAN_TOKENS)
    assert not verifier._TRUE_TOKENS & verifier._FALSE_TOKENS
    assert verifier._bool(" YES ") is True and verifier._bool("n") is False and verifier._bool("maybe") is None


def test_date_reader_falls_back_for_what_it_cannot_parse():
    assert verifier._date("2024-03-09") == verifier.parse_date_independent("2024-03-09")
    assert verifier._date("2024-01-05 13:45:09.123") is not None  # handled by the pandas fallback
    assert verifier._date("garbage") is None
