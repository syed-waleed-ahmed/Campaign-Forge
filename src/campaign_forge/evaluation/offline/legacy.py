"""Offline answers of the four agents behind the 1.x API."""

from __future__ import annotations

import json

from ...providers.base import CompletionRequest
from . import content
from .request import Responder, product_of


def _research(request: CompletionRequest) -> str:
    return f"## Audience\n- Buyers of {product_of(request)}\n\n## Angles\n- Value"


def _prompts(request: CompletionRequest) -> str:
    concepts = json.loads(content.RESPONDERS["art_director"](request))["concepts"]
    return json.dumps({"image_prompts": [c["image_prompt"] for c in concepts]})


def _manager(request: CompletionRequest) -> str:
    product = product_of(request)
    body = (
        f"{product} is introduced to its audience with a consistent message about reliability, "
        "supported by clear visuals and a measured rollout across the brief's channels."
    )
    titles = (
        "Overview",
        "Target Audience & Insights",
        "Positioning & Key Messages",
        "Example Headlines & Copy",
        "Visual Direction",
        "Deliverables",
    )
    return f"# Campaign Brief - {product}\n\n" + "\n\n".join(f"## {t}\n\n{body}" for t in titles)


RESPONDERS: dict[str, Responder] = {
    "legacy.research": _research,
    "legacy.copywriter": content.RESPONDERS["copywriter"],
    "legacy.art_director": _prompts,
    "legacy.manager": _manager,
}
