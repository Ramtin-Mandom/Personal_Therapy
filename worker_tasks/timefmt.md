Write the Python module `app/timefmt.py` (standard library only). Use English names written out in code;
do not depend on the system locale (do not use strftime("%A") or "%b").

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]  (index = date.weekday())
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

1. `part_of_day(hour: int) -> str`
   - 5..11 -> "morning", 12..16 -> "afternoon", 17..21 -> "evening", 22..23 and 0..4 -> "night".
   - hour outside 0..23 raises ValueError.

2. `session_title(local_dt: datetime, existing_titles) -> str`
   `existing_titles` is any iterable of strings (list, set or tuple).
   - base = f"{weekday name} {part_of_day(local_dt.hour)}", e.g. "Monday evening".
   - If base is not in existing_titles, return base.
   - Else dated = f"{base} · {local_dt.day} {month abbreviation}" (the separator is " · ", a space, the
     middle dot U+00B7, a space; the day has no leading zero), e.g. "Monday evening · 7 Dec".
     If dated is not in existing_titles, return dated.
   - Else try f"{dated} (2)", f"{dated} (3)", ... and return the first one not in existing_titles.

3. `day_label(entry: date, today: date) -> str`
   - entry == today -> "Today"; entry == today - 1 day -> "Yesterday".
   - entry 2..6 days before today -> the weekday name, e.g. "Wednesday".
   - otherwise (older, or in the future): if entry.year == today.year -> f"{entry.day} {month abbr}" like
     "30 Nov"; else f"{entry.day} {month abbr} {entry.year}" like "31 Dec 2025".

4. `entry_line(entry: date, note: str, today: date) -> str`
   returns f"{day_label(entry, today)} · {note.strip()}".
