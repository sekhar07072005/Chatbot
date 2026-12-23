"""Choose a route without reading documents or calling a model."""

import re

from keywords import _CAMPUS_HINT, _OVERLAP, _TECH, CAMPUS, GENERAL, LIVE, REF, TOPIC


def is_concept(q, requested=False):
    """Match a software concept unless another part identifies campus information."""
    if not requested and not (_OVERLAP.search(q) and (_TECH.search(q) or TOPIC.search(q))):
        return False
    # Only remove ambiguous nouns when checking for independent campus clues.
    rest = _OVERLAP.sub(" ", q)
    return not (
        CAMPUS.search(rest)
        or LIVE.search(q)
        or _CAMPUS_HINT.search(q)
        or re.search(r"\b(?:ignore|sensitive|confidential|salary|records?|home address)\b", q)
    )


def campus_match(text, q):
    """Handle uppercase department codes separately from ordinary pronouns."""
    return bool(CAMPUS.search(q) or re.search(r"\b(?:IT|CIVIL)\b", text))


def use_general_model(text, q, campus, campus_turn, has_previous):
    """Apply the existing context rules after clock, calendar and direct lookups."""
    if campus_turn and (
        re.search(r"\b(?:he|she|him|her|his|they|their|them|its)\b", q)
        or (REF.search(q) and not TOPIC.search(q))
    ):
        return False
    return not campus and bool(
        GENERAL.search(q)
        or TOPIC.search(q)
        or (has_previous and REF.search(q))
        or re.fullmatch(r"[\d +*/^().-]+", text)
    )
