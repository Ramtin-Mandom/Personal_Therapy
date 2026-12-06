"""Locale-independent labels for session titles and dated progress entries."""
from datetime import date, datetime, timedelta

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def part_of_day(hour: int) -> str:
    if not 0 <= hour <= 23:
        raise ValueError("hour must be between 0 and 23")
    
    if 5 <= hour <= 11:
        return "morning"
    if 12 <= hour <= 16:
        return "afternoon"
    if 17 <= hour <= 21:
        return "evening"
    # 22..23 and 0..4 -> night
    return "night"


def session_title(local_dt: datetime, existing_titles) -> str:
    weekday_name = WEEKDAYS[local_dt.weekday()]
    part_of_day_str = part_of_day(local_dt.hour)
    
    base = f"{weekday_name} {part_of_day_str}"
    
    if base not in existing_titles:
        return base
    
    day = local_dt.day
    month_abbr = MONTHS[local_dt.month - 1]
    dated = f"{base} · {day} {month_abbr}"
    
    if dated not in existing_titles:
        return dated
    
    suffix = 2
    while True:
        candidate = f"{dated} ({suffix})"
        if candidate not in existing_titles:
            return candidate
        suffix += 1


def day_label(entry: date, today: date) -> str:
    delta = (today - entry).days
    
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Yesterday"
    
    if 2 <= delta <= 6:
        return WEEKDAYS[entry.weekday()]
    
    # Otherwise (older, or in the future)
    if entry.year == today.year:
        return f"{entry.day} {MONTHS[entry.month - 1]}"
    else:
        return f"{entry.day} {MONTHS[entry.month - 1]} {entry.year}"


def entry_line(entry: date, note: str, today: date) -> str:
    day_str = day_label(entry, today)
    return f"{day_str} · {note.strip()}"
