"""The English word rules."""

from __future__ import annotations

import re

from ...domain.notes import SafetyCategory
from .phrases import DIGITS, MONEY, any_of

# "Free for 3 users" says nothing about who bought it, "3,000 users" does.
_COUNT = (
    r"(?:(?:\d{3,}|\d{1,3}(?:[.,]\d{3})+)\+?|\d+(?:k\b|m\b|\+)\+?|"
    rf"{DIGITS} (?:thousand|million)|"
    r"hundreds of|thousands of|millions of)"
)
_TEN = r"(?:\d+|six|seven|eight|nine|ten)"
_CUSTOMERS = r"(?:customers|users|buyers|clients|reviews|guests|members|companies|teams|families)"
_ILLS = (
    r"(?:pain|headaches?|migraines?|anxiety|stress|insomnia|acne|eczema|arthritis|allerg\w+|"
    r"bloating|colds?|flu|inflammation|blood pressure|cholesterol|disease|illness)"
)
_DOCTORS = r"(?:doctors|dermatologists|dentists|pharmacists|nutritionists)"
_DAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"

PATTERNS: dict[SafetyCategory, re.Pattern[str]] = {
    "health": any_of(
        [
            # "cure" as a noun or a name ("The Cure") says nothing about an illness.
            r"cures(?: \w+)?",
            r"(?:can|will|to|and|help|helps) cure",
            rf"cure (?:for )?(?:your |all |any )?(?:\w+ )?{_ILLS}",
            r"heals?",
            rf"(?:treats?|relieves?|ends?|stops?|eliminates?|prevents?|fights?|lowers?) "
            rf"(?:your )?(?:\w+ )?{_ILLS}",
            r"(?:clinically|scientifically|medically) (?:proven|tested)",
            r"(?:doctor|dermatologist|dentist)~(?:recommended|approved|tested)",
            rf"(?:recommended|approved|trusted|tested|used) by {_DOCTORS}",
            r"detox(?:es|ifies)?",
            r"boosts? (?:your )?immun\w*(?: system)?",
            r"(?:lose|drop) \d+\s?(?:kg|kilos?|pounds|lbs?)",
            r"burns? (?:\w+ )?fat",
        ]
    ),
    "finance": any_of(
        [
            r"guaranteed (?:returns?|income|profits?|earnings)",
            r"(?:returns?|income|profits?|earnings) (?:is|are) guaranteed",
            r"(?:risk~free|no~risk|zero~risk|without risk)(?! of)",
            r"get rich",
            r"(?:double|triple|multiply) your (?:money|savings|investment|income)",
            rf"(?:earn|make) (?:up to )?{MONEY} (?:a|per|every) (?:day|week|month)",
        ]
    ),
    "environmental": any_of(
        [
            r"(?:eco|environmentally|environment|climate|planet|earth|carbon)~friendly",
            r"environmentally (?:safe|sound|conscious|responsible|correct)",
            r"(?:eco~conscious|ecological(?:ly)?)",
            r"(?:carbon|climate|co2|net|planet)~"
            r"(?:neutral|negative|positive|zero|compensated|offset(?:s|ting)?)",
            r"zero~(?:waste|emissions?|carbon|impact)",
            r"(?:reduced|lower|low|limited|minimal|smaller) (?:climate|carbon|co2|environmental) "
            r"(?:impact|footprint|emissions)",
            r"100\s?% (?:sustainable|recyclable|natural|green|biodegradable)",
            r"(?:biodegradable|bio~based)",
            r"(?:good|better|kind|kinder|gentle|gentler) (?:for|to|on) "
            r"(?:the |our )?(?:planet|environment|earth|nature)",
            r"nature's friend",
            r"(?:conscious|responsible) (?:choice|products?|packaging|fashion)",
            r"respect(?:s|ful)? (?:for |of |to )?(?:the |our )?(?:planet|environment|earth|nature)",
            # "sustainable growth" is about money, and "green" is a colour first.
            r"sustainabl[ey](?! (?:pace|growth|business|revenue|rate|income|routine|habits?)\b)",
            r"(?:go|going) green",
            r"green(?:er)? (?:choice|products?|alternative|packaging|commute|energy|living|way|"
            r"future)",
        ]
    ),
    "superlative": any_of(
        [
            r"(?<!tip\s)(?<!day\s)(?<!step\s)(?<!rule\s)(?<!week\s)(?<!reason\s)#1",
            r"number one(?!:)(?! (?:rule|priority|reason|question|tip|thing|mistake))",
            r"world's (?:first|best|\w+est|most \w+|leading)",
            r"(?:best~in~class|industry~leading|market leader)",
            r"(?:nobody|no one|nothing(?: else)?) (?:beats|comes close)",
            r"the only \w+ (?:that )?you(?:'ll| will)? (?:ever )?need",
            r"the leading(?! (?:edge|cause|role|actors?|question)\b)",
            r"the best(?! (?:time|way|ways|part|parts|moment|place|places|thing|things|day|days|of|"
            r"you|fit|results?|version|seat|size)\b)",
            r"the most (?:effective|powerful|advanced|trusted|popular|comfortable|reliable)",
            r"unbeatable",
            r"unmatched",
            r"unrivall?ed",
            r"guaranteed",
            r"(?:best|lowest|cheapest) prices?",
            r"the (?:cheapest|fastest|safest|strongest|lightest)",
        ]
    ),
    "price": any_of(
        [
            rf"(?:save|saving) (?:up to |over )?(?:\d+\s?%|{MONEY})",
            r"\d+\s?% (?:off|less|cheaper|discount|savings?)",
            rf"{MONEY} (?:off|discount)",
            rf"(?:was|were|before|instead of|down from|reduced from) {MONEY}",
            r"(?:reduced|discounted|cut|slashed) prices?",
            r"prices? (?:cut|drop|reduced|slashed)",
            r"half~price",
            r"(?:two|three|2|3) for (?:the price of )?(?:one|two|1|2)",
            r"buy (?:one|two|1|2),? get (?:one|two|1|2)",
            r"(?:on sale|sale (?:ends|starts|now on|prices?)|everything must go)",
            r"discounts?",
            r"(?:special|introductory|exclusive|launch|promotional) (?:offers?|deals?|prices?)",
            r"(?:black friday|cyber monday)(?: (?:deals?|offers?|sale|prices?))?",
            r"(?:summer|winter|spring|autumn|january|holiday|clearance|flash|season) sale",
        ]
    ),
    "scarcity": any_of(
        [
            r"only (?:\d+|one|two|three|four|five|a few|a handful)(?: \w+)? "
            r"(?:left|remaining|available|in stock)",
            r"last (?:chance|call|few (?:pieces|places|seats|spots|units|items))",
            r"final (?:hours|days|call)",
            r"limited~(?:time|stock|availability|quantit(?:y|ies)|places|seats|spots|supply|edition)",
            r"while (?:stocks?|supplies|supply) lasts?",
            r"(?:stocks?|supplies|supply) (?:is|are) (?:running )?(?:low|out|limited)",
            # "Before your supplies run out" is about what the reader has at home.
            r"(?:before|until|till|once) (?:(?:the|our|this|these|all|current|remaining|limited) )*"
            r"(?:stocks?|supplies|supply) runs? out",
            r"(?:the )?first \d[\d.,]* (?:orders|customers|buyers|people|subscribers|sign~ups)",
            r"(?:almost|nearly) (?:gone|sold out)",
            r"(?:selling (?:out )?|going )fast",
            r"(?:offer |sale |deal )?(?:ends|expires) "
            r"(?:today|tonight|tomorrow|soon|at midnight|in \d+ (?:hours?|days?))",
            rf"(?:offer|sale|deal|discount|it) (?:ends|expires) (?:on )?{_DAY}",
            r"(?:do not|don't) miss (?:out|it)",
            r"today only",
            r"before (?:it is|it's|they are|they're) gone",
            r"hurry",
        ]
    ),
    "reviews": any_of(
        [
            r"\d(?:[.,]\d)?\s?(?:/\s?5|out of (?:5|five)|stars?)",
            r"(?:five|four|5|4)~star",
            rf"{_COUNT} (?:happy |satisfied |loyal |five~star |verified )?{_CUSTOMERS}",
            rf"(?:loved|trusted|chosen|used) by (?:over |more than )?(?:{_COUNT}|\w+ of thousands)",
            rf"(?:join (?:over |more than )?{_COUNT}(?: \w+)?|{_COUNT} sold)",
            rf"{_TEN} (?:out of|in) {_TEN} (?:\w+ )?"
            rf"(?:people|women|men|parents|doctors|owners|{_CUSTOMERS})",
            rf"\d+ (?:happy|satisfied) {_CUSTOMERS}",
            rf"\d+\s?% of (?:our )?(?:people|women|men|parents|{_CUSTOMERS})",
            r"(?:customers|buyers|users|people|reviewers) (?:(?:cannot|can't) stop )?"
            r"(?:love|rav(?:e|ing)|agree|swear|talking)",
            r"(?:top|best|highest)~rated",
            r"(?:award~winning|\w+ of the year|(?:customer|fan|crowd) favou?rite)",
            r"best~sell(?:er|ers|ing)",
        ]
    ),
}
