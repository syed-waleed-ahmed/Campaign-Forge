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


def written_by(version: ContentVersion) -> str:
    """Who wrote this version, such as "AI (gemini-2.5-flash), edited by a person"."""
    model = version.artifact.produced_by.model
    writer = "the offline demo" if version.simulated else f"AI ({model})" if model else "AI"
    if version.origin is VersionOrigin.GENERATED:
        return writer
    if version.origin is VersionOrigin.RESTORED:
        return f"{writer}, restored from version {version.restored_from}"
    return f"{writer}, edited by a person"


def source_type(version: ContentVersion) -> str:
    """The IPTC term for this version. Empty for the offline demo, which is no model."""
    if version.simulated:
        return ""
    return BY_A_MODEL if version.origin is VersionOrigin.GENERATED else BY_BOTH
