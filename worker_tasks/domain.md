Write the Python module `app/domain.py` (standard library only).

1. `class Feeling(enum.Enum)` with members DEPRESSED="depressed", TIRED="tired", LOST="lost", SAD="sad", READY="ready" (in that order).
2. `class Depth(enum.Enum)` with LIGHT="light", STANDARD="standard", DEEP="deep".
3. `class Approach(enum.Enum)` with SUPPORTIVE="supportive", SOLUTION_FOCUSED="solution_focused".
4. Each of the three enums has a read-only `label` property:
   - Feeling: the value capitalised ("Depressed", "Tired", "Lost", "Sad", "Ready").
   - Depth: "Light", "Standard", "Deep".
   - Approach: SUPPORTIVE -> "Supportive reflection", SOLUTION_FOCUSED -> "Solution-focused".
5. `@dataclass(frozen=True) class SessionSettings` with fields in this order:
   `feeling: Feeling | None = None`, `depth: Depth = Depth.STANDARD`, `approach: Approach = Approach.SUPPORTIVE`.
   Methods:
   - `to_json(self) -> str`: `json.dumps({"feeling": <value or None>, "depth": <value>, "approach": <value>})`.
   - `@classmethod from_json(cls, text: str) -> SessionSettings`: parse JSON. Missing keys use the defaults
     above (missing or null feeling -> None). An unknown value raises ValueError (calling the enum with a bad
     value already raises ValueError; let it propagate).
   - `replace(self, **changes) -> SessionSettings`: returns a copy with the given fields changed
     (use `dataclasses.replace`).
6. `def all_combinations() -> list[SessionSettings]`: every combination of the 5 feelings x 3 depths x
   2 approaches (30 items, feeling never None), ordered by feeling, then depth, then approach.
