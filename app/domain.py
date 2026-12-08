"""Session settings: the three independent controls a user picks.

The reflection approach is stored as a stable ID from `app.approaches`; its text is resolved when a reply
is requested. Unknown or legacy IDs read from storage fall back to the default approach.
"""
import dataclasses
import enum
import json
from dataclasses import dataclass

from app import approaches


class Feeling(enum.Enum):
    DEPRESSED = "depressed"
    TIRED = "tired"
    LOST = "lost"
    SAD = "sad"
    READY = "ready"

    @property
    def label(self) -> str:
        return self.value.capitalize()


class Depth(enum.Enum):
    LIGHT = "light"
    STANDARD = "standard"
    DEEP = "deep"

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(frozen=True)
class SessionSettings:
    feeling: Feeling | None = None
    depth: Depth = Depth.STANDARD
    approach: str = approaches.DEFAULT_ID   # an ID from app.approaches
    style: str | None = None                # yapping sessions only: an ID from app.yapping

    def to_json(self) -> str:
        obj = {
            "feeling": self.feeling.value if self.feeling is not None else None,
            "depth": self.depth.value,
            "approach": self.approach,
        }
        if self.style is not None:
            obj["style"] = self.style
        return json.dumps(obj)

    @classmethod
    def from_json(cls, text: str) -> "SessionSettings":
        obj = json.loads(text)
        feeling_value = obj.get("feeling")
        if feeling_value is not None:
            feeling = Feeling(feeling_value)
        else:
            feeling = None
        depth = Depth(obj.get("depth", "standard"))
        approach = approaches.resolve(obj.get("approach")).id
        return cls(feeling=feeling, depth=depth, approach=approach, style=obj.get("style"))

    def replace(self, **changes) -> "SessionSettings":
        return dataclasses.replace(self, **changes)


def all_combinations() -> list[SessionSettings]:
    feelings = [f for f in Feeling]
    depths = [d for d in Depth]
    approach_ids = [a.id for a in approaches.APPROACHES]
    result = []
    for f in feelings:
        for d in depths:
            for a in approach_ids:
                result.append(SessionSettings(feeling=f, depth=d, approach=a))
    return result
