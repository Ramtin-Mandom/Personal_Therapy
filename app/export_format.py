import json


def to_json(data: dict, exported_utc: str) -> str:
    """Build a JSON export string from the provided data dictionary."""
    payload = {
        "format": "reflection-export",
        "schema_version": 2,
        "exported_utc": exported_utc,
        "sessions": data.get("sessions", []),
        "contexts": data.get("contexts", []),
        "goals": data.get("goals", []),
        "memories": data.get("memories", [])
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def to_markdown(data: dict, exported_utc: str) -> str:
    """Build a Markdown export string from the provided data dictionary."""
    lines = []

    # Header
    lines.append("# Reflection export")
    lines.append("")  # blank line
    lines.append(f"Exported {exported_utc}. This file contains private reflections.")
    lines.append("")  # blank line

    # Contexts section
    lines.append("## Contexts")
    lines.append("")
    contexts = data.get("contexts", [])
    if not contexts:
        lines.append("None.")
        lines.append("")
    for c in contexts:
        lines.append(f"### {c['name']}")
        lines.append("")
        lines.append(c["body"] or "(empty)")
        lines.append("")
    names = {c["id"]: c["name"] for c in contexts}

    # Goals section
    lines.append("## Goals")
    lines.append("")  # blank line
    
    goals = data.get("goals", [])
    if not goals:
        lines.append("None.")
    else:
        for goal in goals:
            text = goal["text"]
            status = goal["status"]
            entries = goal.get("progress", [])
            
            lines.append(f"### {text} ({status})")
            lines.append("")  # blank line
            if goal.get("outcome"):
                lines.append(f"Outcome: {goal['outcome']}")
            if goal.get("completed_utc"):
                lines.append(f"Completed: {goal['completed_utc'][:10]}")
            linked = [names[c] for c in goal.get("context_ids", []) if c in names]
            if linked:
                lines.append(f"Contexts: {', '.join(linked)}")
            for m in goal.get("milestones", []):
                done = "x" if m["status"] == "met" else " "
                crit = f" (done when: {m['criteria']})" if m.get("criteria") else ""
                lines.append(f"- [{done}] {m['title']}{crit}")
            if goal.get("outcome") or goal.get("completed_utc") or linked or goal.get("milestones"):
                lines.append("")
            
            if not entries:
                lines.append("No entries yet.")
            else:
                for entry in entries:
                    entry_date = entry["entry_date"]
                    kind = entry["kind"]
                    note = entry["note"]
                    kind_label = {"progress": "Progress", "setback": "Setback"}.get(kind, "Note")
                    lines.append(f"- {entry_date} · {kind_label} · {note}")
            
            lines.append("")  # blank line after each goal

    # Memories section
    lines.append("## Approved memory")
    lines.append("")  # blank line
    
    memories = data.get("memories", [])
    if not memories:
        lines.append("None.")
    else:
        for memory in memories:
            kind = memory["kind"]
            text = memory["text"]
            origin = memory["origin"]
            
            kind_labels = {
                "pattern": "Pattern",
                "preference": "Preference",
                "helpful_strategy": "Helpful strategy",
                "unhelpful_strategy": "Unhelpful strategy",
                "next_step": "Next step"
            }
            origin_labels = {
                "user_entry": "written by you",
                "user_statement": "your statement",
                "model_inference": "suggested by the model, approved by you"
            }
            
            lines.append(f"- {kind_labels[kind]}: {text} ({origin_labels[origin]})")
        
        # One blank line after the whole list of memories
        lines.append("")

    # Sessions section
    lines.append("## Sessions")
    lines.append("")  # blank line
    
    sessions = data.get("sessions", [])
    if not sessions:
        lines.append("None.")
    else:
        for session in sessions:
            title = session["title"]
            summary = session.get("summary")
            turns = session.get("turns", [])
            
            lines.append(f"### {title}")
            lines.append("")  # blank line
            
            if summary:
                lines.append(f"Summary: {summary}")
                lines.append("")  # blank line
            
            if not turns:
                lines.append("No turns.")
                lines.append("")  # blank line
            else:
                for turn in turns:
                    role = turn["role"]
                    text = turn["text"]
                    
                    speaker_map = {
                        "user": "You",
                        "assistant": "Reflection",
                        "journal": "Journal"
                    }
                    lines.append(f"**{speaker_map[role]}:** {text}")
                    lines.append("")  # blank line

    # Remove trailing blank lines so the output ends with exactly one "\n"
    while len(lines) > 0 and lines[-1] == "":
        lines.pop()
    
    return "\n".join(lines) + "\n"
