from __future__ import annotations

from dataclasses import dataclass

from ._validation import require_string

__all__ = ["Suspect"]


@dataclass(frozen=True, slots=True)
class Suspect:
    suspect_id: str
    name: str
    occupation: str
    background: str
    public_description: str
    relationship_to_victim: str
    speech_style: str
    age: int | None = None
    personality_traits: tuple[str, ...] = ()
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in (
            "suspect_id",
            "name",
            "occupation",
            "background",
            "public_description",
            "relationship_to_victim",
            "speech_style",
            "schema_version",
        ):
            require_string(name, getattr(self, name))

        age = self.age
        if age is not None:
            if isinstance(age, bool) or not isinstance(age, int):
                raise TypeError(f"'age' must be an int or None, got {type(age).__name__}.")
            if age <= 0:
                raise ValueError(f"'age' must be a positive integer, got {age}.")

        traits = self.personality_traits
        if not isinstance(traits, tuple):
            raise TypeError(f"'personality_traits' must be a tuple, got {type(traits).__name__}.")
        seen: set[str] = set()
        for index, trait in enumerate(traits):
            require_string(f"personality_traits[{index}]", trait)
            if trait in seen:
                raise ValueError(f"'personality_traits' contains duplicate trait: {trait!r}.")
            seen.add(trait)
