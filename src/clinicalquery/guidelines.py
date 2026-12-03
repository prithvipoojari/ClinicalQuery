"""Small, static corpus of public USPSTF guidance excerpts."""

import os
import re
from dataclasses import dataclass

_USPSTF = "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/"


@dataclass(frozen=True)
class Guideline:
    slug: str
    title: str
    excerpt: str
    keywords: frozenset[str]


_GUIDELINES = (
    Guideline(
        slug="screening-for-prediabetes-and-type-2-diabetes",
        title="USPSTF · Prediabetes and Type 2 Diabetes Screening (2021)",
        excerpt=(
            "Prediabetes and type 2 diabetes can be detected by measuring fasting plasma glucose "
            "or HbA1c level, or with an oral glucose tolerance test."
        ),
        keywords=frozenset({"prediabetes", "diabetes", "glucose", "a1c", "hba1c"}),
    ),
    Guideline(
        slug="hypertension-in-adults-screening",
        title="USPSTF · Hypertension in Adults Screening (2021)",
        excerpt="This recommendation applies to adults 18 years or older without known hypertension.",
        keywords=frozenset({"hypertension", "pressure", "obpm", "bp"}),
    ),
    Guideline(
        slug="colorectal-cancer-screening",
        title="USPSTF · Colorectal Cancer Screening (2021)",
        excerpt="The risks and benefits of different screening tests vary.",
        keywords=frozenset({"colorectal", "colon", "colonoscopy", "sigmoidoscopy", "stool"}),
    ),
    Guideline(
        slug="breast-cancer-screening",
        title="USPSTF · Breast Cancer Screening (2024)",
        excerpt=(
            "For the current recommendation, the USPSTF recommends biennial screening mammography "
            "for women aged 40 to 74 years."
        ),
        keywords=frozenset({"breast", "mammogram", "mammograms", "mammography"}),
    ),
)

GUIDELINE_EXCERPTS = {
    f"{_USPSTF}{source.slug}": {
        "title": source.title,
        "url": f"{_USPSTF}{source.slug}",
        "excerpt": source.excerpt,
    }
    for source in _GUIDELINES
}
GUIDELINE_URLS = frozenset(GUIDELINE_EXCERPTS)


def guidelines_enabled() -> bool:
    return os.getenv("CLINICALQUERY_GUIDELINES", "").strip().lower() in {"1", "true", "yes", "on"}


def search_guidelines(query: str) -> dict:
    """Rank excerpts by the count of distinct matching keywords."""
    if not query.strip() or len(query) > 500:
        raise ValueError("Search must contain between 1 and 500 characters.")

    terms = set(re.findall(r"[a-z0-9]+", query.casefold()))
    scores = [(len(terms & source.keywords), source.slug) for source in _GUIDELINES]
    scores.sort(key=lambda match: (-match[0], match[1]))
    return {
        "matches": [
            dict(GUIDELINE_EXCERPTS[f"{_USPSTF}{slug}"]) for score, slug in scores[:3] if score
        ]
    }
