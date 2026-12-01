"""Shared pieces for lexical (keyword) search over chunk text.

Postgres splits "416,161" into the tokens 416 and 161, but keeps "416.2" whole,
so a claim phrased "$416.2 billion" never matches the filing's "416,161" table
cell. Collapsing every non-alphanumeric run to a space on both sides first
makes the two tokenize the same way, which is what gives numeric claims a
lexical signal at all.

The expression is immutable, so the same call builds the functional GIN index
in the migration and the query that uses it.
"""

import re

from django.contrib.postgres.search import SearchVector
from django.db.models import F, Func, TextField, Value

SEPARATORS = re.compile(r"[^a-zA-Z0-9]+")
CONFIG = "english"


def normalize_for_lexical(text: str) -> str:
    return SEPARATORS.sub(" ", text).strip()


def lexical_vector() -> SearchVector:
    """to_tsvector over the normalised chunk text."""
    normalized = Func(
        F("text"), Value(SEPARATORS.pattern), Value(" "), Value("g"),
        function="regexp_replace", output_field=TextField(),
    )
    return SearchVector(normalized, config=CONFIG)


def lexical_query_terms(query: str) -> str:
    """Query text as an OR-ed tsquery.

    plainto_tsquery ANDs every term, which no twelve-word claim would satisfy.
    OR plus ts_rank_cd ranks by how many terms a passage covers and how close
    together they are, which is the behaviour we want.
    """
    terms = [t for t in normalize_for_lexical(query).lower().split() if t]
    return " | ".join(terms)
