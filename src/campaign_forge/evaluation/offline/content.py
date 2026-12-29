"""Offline answers of the content and creative agents."""

from __future__ import annotations

import json
import re
from itertools import product as pairs

from ...agents.channels import ad_channels, social_channels
from ...agents.schemas import calendar_weeks, last_send_day
from ...providers.base import CompletionRequest
from .options import duration_of, follow_options, items_of
from .request import Responder, channels_of, product_of, prompt_of


def _copy(request: CompletionRequest) -> str:
    product = product_of(request)
    return json.dumps(
        {
            "tagline": f"{product}: made to last",
            "primary_message": f"{product} keeps up with your day, every day, for years.",
            "headlines": [f"Meet {product}", "Built for every day", "Buy once, use for years"],
            "body_copy": " ".join(
                [
                    f"{product} is designed for people who want things that simply work.",
                    *items_of(request, "key_messages"),
                ]
            ),
            "call_to_action": f"Get {product} today",
        }
    )


def _ads(request: CompletionRequest) -> str:
    product = product_of(request)
    variants = []
    points = ("is built for every day. Try it now.", "is made to last. See it in the shop.")
    for point, channel in pairs(points, ad_channels(channels_of(request))):
        variants.append(
            {
                "platform": channel,
                "headline": f"Meet {product}"[:30],
                "primary_text": f"{product} {point}"[:120],
                "description": "Made to last."[:90],
                "call_to_action": "Shop now",
            }
        )
    return json.dumps({"variants": variants})


def _social(request: CompletionRequest) -> str:
    product = product_of(request)
    channels = social_channels(channels_of(request))
    weeks = calendar_weeks(duration_of(request))
    posts = [
        {
            "platform": channels[i % len(channels)],
            "day": day,
            "format": ("post", "reel", "story")[i % 3],
            "caption": f"Day {day}: why {product} belongs in your routine."[:200],
            "hashtags": ["#launch", product.replace(" ", "")],
            "visual_idea": f"{product} in everyday use",
        }
        for i, day in enumerate(1 + i * weeks * 7 // 4 for i in range(4))
    ]
    return json.dumps({"weeks": weeks, "posts": posts})


def _email(request: CompletionRequest) -> str:
    product = product_of(request)
    last = last_send_day(duration_of(request) or 2)
    emails = [
        {
            "send_day": min(day, last),
            "purpose": purpose,
            "subject": f"{subject} {product}"[:58],
            "preview_text": "A quick note from the team.",
            "body": body,
            "call_to_action": "Learn more",
        }
        for day, purpose, subject, body in (
            (0, "Introduce", "Meet", f"Here is why {product} is worth a look."),
            (3, "Educate", "How to use", f"Three ways to use {product} on an ordinary day."),
            (7, "Convert", "Time to try", f"This is a good week to try {product}."),
        )
    ]
    return json.dumps({"name": f"{product} launch sequence", "emails": emails})


def _visuals(request: CompletionRequest) -> str:
    product = product_of(request)
    concepts = [
        {
            "name": name,
            "description": f"{product} shown {setting}.",
            "image_prompt": f"{product} {setting}, natural light, clean composition, warm "
            "colours, editorial photography style",
            "mood": mood,
            "palette": ["warm white", "sage green"],
            "aspect_ratio": ratio,
        }
        for name, setting, mood, ratio in (
            ("Morning routine", "on a kitchen counter at sunrise", "calm", "4:5"),
            ("On the move", "in a commuter's bag on a city street", "energetic", "9:16"),
            ("Detail", "in a close-up studio shot", "premium", "1:1"),
        )
    ]
    return json.dumps({"concepts": concepts})


def _landing(request: CompletionRequest) -> str:
    product = product_of(request)
    return json.dumps(
        {
            "headline": f"{product}: built for every day"[:70],
            "subheadline": f"{product} is made for people who want gear that simply works.",
            "benefits": [
                {"title": "Lasts for years", "text": "Built to be used daily without wearing out."},
                {"title": "Easy to carry", "text": "Fits your bag and your routine."},
                {"title": "Simple to clean", "text": "Takes seconds at the end of the day."},
            ],
            "proof": [
                {"kind": "testimonial", "text": "[Customer quote to be supplied]"},
                {"kind": "feature", "text": f"{product} is designed for daily use."},
            ],
            "faq": [
                {"question": "How do I clean it?", "answer": "Rinse with warm water."},
                {"question": "Does it come with a warranty?", "answer": "See the product page."},
                {"question": "How long is delivery?", "answer": "See the shipping details."},
            ],
            "cta_text": f"Get {product} today.",
            "cta_button": "Get yours now",
        }
    )


def _product_copy(request: CompletionRequest) -> str:
    product = product_of(request)
    return json.dumps(
        {
            "title": f"{product} - built for every day"[:150],
            "short_description": f"{product}: dependable, easy to carry, made to last."[:160],
            "long_description": f"{product} is designed for people who want gear that simply "
            "works, day after day.",
            "bullets": ["Made to last for years", "Easy to carry", "Simple to clean"],
            "seo_title": f"{product} | Built to last"[:60],
            "meta_description": f"Discover {product}: dependable, easy to carry and made to last."[
                :160
            ],
        }
    )


def _repurposed(request: CompletionRequest) -> str:
    product = product_of(request)
    return json.dumps(
        {
            "source": "the campaign's core copy",
            "pieces": [
                {
                    "format": "x_thread",
                    "content": f"Meet {product}.\n\nBuilt for every day, made to last for "
                    "years.\n\nWhat would you take with you?",
                },
                {
                    "format": "linkedin_post",
                    "content": f"We built {product} for people who want gear that simply works.",
                },
                {
                    "format": "newsletter_blurb",
                    "content": f"This week: why {product} keeps up with your day.",
                },
            ],
        }
    )


def _blog(request: CompletionRequest) -> str:
    product = product_of(request)
    text = prompt_of(request)
    if "outline a helpful blog article" in text:
        return json.dumps(
            {
                "title": f"How to choose gear like {product}"[:70],
                "meta_description": f"A practical guide to choosing everyday gear such as "
                f"{product}: what matters, what to skip and how to decide."[:160],
                "sections": [
                    {"heading": "What matters most", "points": ["Durability", "Ease of use"]},
                    {"heading": "What to skip", "points": ["Gimmicks"]},
                    {"heading": "How to decide", "points": ["Match it to your routine"]},
                ],
            }
        )
    match = re.search(r"Section: (.+)", text)
    heading = match.group(1).strip() if match else "This section"
    sentence = (
        f"When it comes to {heading.lower()}, {product} is a useful example of what to look "
        "for. Think about how you will use it every day, how long it needs to last, and how "
        "easy it is to keep in good shape. "
    )
    return sentence * 5


_WRITERS: dict[str, Responder] = {
    "copywriter": _copy,
    "ad_copy": _ads,
    "social_media": _social,
    "email_marketing": _email,
    "landing_page": _landing,
    "product_description": _product_copy,
    "repurposer": _repurposed,
    "blog_writer": _blog,
}
RESPONDERS: dict[str, Responder] = {
    **{agent: follow_options(responder) for agent, responder in _WRITERS.items()},
    "art_director": _visuals,
}
