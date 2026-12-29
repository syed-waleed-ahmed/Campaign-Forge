"""How a text came to be, in words and for machines (ADR-057).

Exports say it in every format that has a place for it. The terms are those of the IPTC, which
pictures and videos already use to say that a model made them.
"""

from __future__ import annotations

from .campaign import ContentVersion, VersionOrigin

_TERMS = "http://cv.iptc.org/newscodes/digitalsourcetype/"
#: A model wrote it, and nobody changed it.
BY_A_MODEL = _TERMS + "trainedAlgorithmicMedia"
#: A model wrote it, and a person worked on it.
BY_BOTH = _TERMS + "compositeWithTrainedAlgorithmicMedia"

#: The ``agent_id`` of what a person changed. The model is not known any more then.
A_PERSON = "human"


def written_by(version: ContentVersion) -> str:
    """Who wrote this version, such as "AI (gemini-2.5-flash)" or "AI, edited by a person"."""
    model = version.artifact.produced_by.model
    words = ["the offline demo" if version.simulated else f"AI ({model})" if model else "AI"]
    if _edited(version):
        words.append("edited by a person")
    if version.origin is VersionOrigin.RESTORED:
        words.append(f"restored from version {version.restored_from}")
    return ", ".join(words)


def source_type(version: ContentVersion) -> str:
    """The IPTC term for this version. Empty for the offline demo, which is no model."""
    if version.simulated:
        return ""
    return BY_BOTH if _edited(version) else BY_A_MODEL


def _edited(version: ContentVersion) -> bool:
    """Whether a person changed the text: here, before it was restored or copied, or at an
    approval."""
    if version.artifact.produced_by.agent_id == A_PERSON:
        return True
    taken = (VersionOrigin.GENERATED, VersionOrigin.RESTORED, VersionOrigin.COPIED)
    return version.origin not in taken
