"""Offline answers of the SEO agents."""

from __future__ import annotations

import json

from ...providers.base import CompletionRequest
from .request import Responder, product_of


def _keywords(request: CompletionRequest) -> str:
    product = product_of(request).casefold()
    return json.dumps(
        {
            "seed_keywords": [product, f"best {product}"],
            "clusters": [
                {
                    "name": "Buying",
                    "intent": "commercial",
                    "keywords": [f"best {product}", f"{product} review", f"buy {product}"],
                },
                {
                    "name": "How-to",
                    "intent": "informational",
                    "keywords": [f"how to clean {product}", f"{product} care"],
                },
            ],
        }
    )


def _seo_plan(request: CompletionRequest) -> str:
    product = product_of(request)
    titles = ["Buying guide", "Care guide", "Comparison", "Everyday uses"]
    return json.dumps(
        {
            "pieces": [
                {
                    "title": f"{product}: {title}"[:70],
                    "target_keyword": f"{product} {title}".casefold(),
                    "intent": "informational" if index else "commercial",
                    "outline": ["Introduction", "Main points", "Summary"],
                    "internal_links": [titles[(index + 1) % len(titles)]],
                }
                for index, title in enumerate(titles)
            ]
        }
    )


def _recommendations(request: CompletionRequest) -> str:
    return json.dumps(
        {"recommendations": ["Address the failed checks first.", "Then tighten the wording."]}
    )


RESPONDERS: dict[str, Responder] = {
    "keyword_research": _keywords,
    "seo_content_planner": _seo_plan,
    "seo_optimizer": _recommendations,
}
