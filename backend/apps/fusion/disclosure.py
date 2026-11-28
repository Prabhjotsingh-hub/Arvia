import re

from apps.core.exceptions import NonAdvisoryViolation

DISCLOSURE_TEXT = (
    "ARVIA provides research and analytics support for licensed professionals. It is not investment advice, "
    "a recommendation, or a solicitation, and ARVIA is not a SEBI-registered Investment Adviser or Research "
    "Analyst. Outputs are model-generated, may be wrong, and must be reviewed by a qualified analyst before "
    "any use."
)

SHORT_DISCLOSURE = "Research and analytics support only. Not investment advice."

ADVISORY_PATTERN = re.compile(
    r"\b(buy|sell|hold|short[- ]sell|go long|go short|accumulate|book profits?|add to (the )?position|"
    r"exit (the )?position|strong buy|strong sell|should (invest|purchase|trade))\b",
    re.IGNORECASE,
)


def contains_advisory_language(text):
    return bool(ADVISORY_PATTERN.search(text or ""))


def assert_non_advisory(*texts):
    for text in texts:
        if contains_advisory_language(text):
            raise NonAdvisoryViolation(f"Advisory phrasing detected: {ADVISORY_PATTERN.search(text).group(0)!r}")
    return True


def sanitize_output(text):
    return ADVISORY_PATTERN.sub("[advisory phrasing removed]", text or "")
