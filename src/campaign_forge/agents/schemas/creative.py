"""Contracts of the art director: visual concepts with image prompts."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from ..fields import Short, Text, cell, clip

VISUALS_KIND = "creative.visual_concepts@1"


class VisualConcept(BaseModel):
    name: Short
    description: Text
    image_prompt: str = Field(max_length=1000)
    mood: Short
    palette: list[Short] = Field(min_length=1, max_length=6)
    aspect_ratio: str = Field(default="1:1", pattern=r"^\d{1,2}:\d{1,2}$")

    @field_validator("image_prompt")
    @classmethod
    def _single_line_and_specific(cls, value: str) -> str:
        line = " ".join(value.split())
        if len(line.split()) < 8:
            raise ValueError(
                "image_prompt must be a specific single-line prompt of at least 8 words"
            )
        return line


class VisualConcepts(BaseModel):
    concepts: list[VisualConcept] = Field(min_length=3, max_length=5)

    def digest(self) -> str:
        return "\n".join(f"- {c.name}: {clip(c.description, 120)}" for c in self.concepts)

    def to_markdown(self) -> str:
        return "\n\n".join(
            f"### Concept {i}: {cell(c.name)}\n\n{c.description}\n\n"
            f"- **Mood:** {cell(c.mood)}\n- **Palette:** {cell(', '.join(c.palette))}\n"
            f"- **Format:** {c.aspect_ratio}\n- **Image prompt:** `{c.image_prompt}`"
            for i, c in enumerate(self.concepts, 1)
        )
