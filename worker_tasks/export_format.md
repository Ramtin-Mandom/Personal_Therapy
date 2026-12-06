Write the Python module `app/export_format.py` (standard library only). It formats already-loaded records as
a JSON export and a human-readable Markdown export. It does not touch files or databases.

Input `data` is a dict with lists "sessions", "goals", "memories" (each may be empty):
- session: {"id", "title", "summary" (str or None), "turns": [{"id", "role", "text", ...}], ...}
  role is "user", "assistant" or "journal".
- goal: {"id", "text", "status", "progress": [{"kind": "progress" or "setback", "note", "entry_date"}], ...}
- memory: {"id", "kind", "text", "origin", ...}; kind is one of pattern, preference, helpful_strategy,
  unhelpful_strategy, next_step; origin is user_entry, user_statement or model_inference.

1. `to_json(data: dict, exported_utc: str) -> str`
   Build {"format": "reflection-export", "schema_version": 1, "exported_utc": exported_utc,
   "sessions": data.get("sessions", []), "goals": data.get("goals", []), "memories": data.get("memories", [])}
   and return json.dumps(..., indent=2, ensure_ascii=False) + "\n".

2. `to_markdown(data: dict, exported_utc: str) -> str`. Build a list of lines and return "\n".join(lines) + "\n".
   Exactly this structure (blank lines matter):
   ```
   # Reflection export
   <blank>
   Exported {exported_utc}. This file contains private reflections.
   <blank>
   ## Goals
   <blank>
   ```
   If there are no goals: "None." then a blank line. Otherwise for each goal:
   "### {text} ({status})", blank, then either "No entries yet." or one line per progress entry in the
   given order: "- {entry_date} · {Kind} · {note}" where Kind is "Progress" or "Setback"; then a blank line.
   (The separator " · " is space, U+00B7 middle dot, space.)

   Then "## Approved memory", blank. If none: "None.", blank. Otherwise one line per memory:
   "- {Kind label}: {text} ({origin label})" then ONE blank line after the whole list.
   Kind labels: pattern "Pattern", preference "Preference", helpful_strategy "Helpful strategy",
   unhelpful_strategy "Unhelpful strategy", next_step "Next step".
   Origin labels: user_entry "written by you", user_statement "your statement",
   model_inference "suggested by the model, approved by you".

   Then "## Sessions", blank. If none: "None." (this is the last line). Otherwise for each session:
   "### {title}", blank; if summary is truthy: "Summary: {summary}", blank; if there are no turns:
   "No turns.", blank; else for each turn: "**{Speaker}:** {text}", blank, where Speaker is "You" for user,
   "Reflection" for assistant, "Journal" for journal.
   Finally remove trailing blank lines so the output ends with exactly one "\n".
