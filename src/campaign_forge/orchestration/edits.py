"""A person's edit of a deliverable, held to the contract the agent had to meet.

An edit that breaks its contract would otherwise fail a later step, after the approval
was used up. So it is checked before the run changes, and the run keeps waiting.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from pydantic import ValidationError

from ..agents.fields import BANNED_TERMS, FieldProblems
from ..agents.schemas import MODELS_BY_KIND
from ..domain.artifacts import Artifact, ProducedBy
from ..domain.origin import A_PERSON
from ..domain.provenance import Claim
from ..exceptions import EditProblem, InvalidEditError

#: Values that code took from the brief. They stay as they were.
_FROM_THE_BRIEF = ("budget",)
#: Characters of a whole deliverable. The longest that its contract allows has 110,000, and an
#: article has no limit of its own.
MAX_CHARS = 200_000


def edited_artifact(
    original: Artifact, data: Mapping[str, Any], *, banned_terms: Iterable[str] = ()
) -> Artifact:
    """``original`` with ``data`` in place of its own, or ``original`` if nothing changed.

    Values that code computes (such as warnings) are computed again. The claims are read
    from the edited text, and the evidence stays with them. For a kind without a known
    contract (from a plugin), only the names of the fields are checked.

    Raises:
        InvalidEditError: with every problem found.
    """
    check_size(data)
    model = MODELS_BY_KIND.get(original.kind)
    claims: tuple[Claim, ...] = original.claims
    if model is None:
        _refuse_unknown(set(data), set(original.data))
        if missing := sorted(set(original.data) - set(data)):
            raise InvalidEditError([EditProblem(name, "missing") for name in missing])
        checked = dict(data)
    else:
        context = {
            "evidence_ids": {e.id for e in original.evidence},
            BANNED_TERMS: list(banned_terms),
        }
        try:
            value = model.model_validate(_with_brief_of(original, data), context=context)
        except ValidationError as exc:
            raise InvalidEditError(list(_problems(exc))) from None
        checked = value.model_dump(mode="json")
        _refuse_unknown(_field_paths(data), _field_paths(checked))
        read_claims = getattr(value, "claims", None)
        if callable(read_claims):
            claims = read_claims()
    if checked == original.data:
        return original
    return Artifact(
        kind=original.kind,
        data=checked,
        claims=claims,
        evidence=original.evidence,
        produced_by=ProducedBy(agent_id=A_PERSON, agent_version="edit"),
        language=original.language,
    )


def check_size(data: Mapping[str, Any]) -> None:
    """
    Raises:
        InvalidEditError: if ``data`` is too long to be looked at.
    """
    size = 0
    parts: list[Any] = [data]
    while parts:
        part = parts.pop()
        size += len(part) if isinstance(part, str) else 1
        if isinstance(part, Mapping):
            parts += part.values()
        elif isinstance(part, (list, tuple)):
            parts += part
        if size > MAX_CHARS:
            raise InvalidEditError(
                [EditProblem("", f"The text is longer than {MAX_CHARS:,} characters.")]
            )


def _with_brief_of(original: Artifact, data: Mapping[str, Any]) -> dict[str, Any]:
    written = {name: value for name, value in data.items() if name not in _FROM_THE_BRIEF}
    kept = {name: original.data[name] for name in _FROM_THE_BRIEF if name in original.data}
    return {**written, **kept}


def _problems(exc: ValidationError) -> Iterator[EditProblem]:
    """Every problem at its field, also when one rule of the contract looks at many fields."""
    for error in exc.errors(include_url=False):
        place = ".".join(map(str, error["loc"]))
        cause = error.get("ctx", {}).get("error")
        if isinstance(cause, FieldProblems):
            for path, message in cause.places:
                yield EditProblem(f"{place}.{path}" if place else path, message)
        else:
            yield EditProblem(place, error["msg"].removeprefix("Value error, "))


def _refuse_unknown(given: set[str], known: set[str]) -> None:
    """A misspelled field would be dropped in silence, and the edit with it."""
    if unknown := sorted(given - known):
        raise InvalidEditError([EditProblem(name, "unknown field") for name in unknown])


def _field_paths(value: Any, path: str = "") -> set[str]:
    """The names of all fields, with ``[]`` for the items of a list (code may sort them)."""
    if isinstance(value, Mapping):
        paths: set[str] = set()
        for name, item in value.items():
            field = f"{path}.{name}" if path else str(name)
            paths |= {field} | _field_paths(item, field)
        return paths
    if isinstance(value, (list, tuple)):
        return set().union(*(_field_paths(item, f"{path}[]") for item in value))
    return set()
