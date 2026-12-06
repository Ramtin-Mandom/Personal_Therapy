Write the Python module `app/ui/palette.py` (standard library only, no tkinter import).

1. `ROLES = ("background", "panel", "text", "muted", "border", "accent", "focus", "paper")`
2. `LIGHT` and `DARK` dicts mapping every role to an uppercase hex colour:
   background #FCFEFE / #102426, panel #EAF6F6 / #193335, text #173638 / #E5F5F4, muted #466467 / #ABC5C4,
   border #718D8F / #799597, accent #00676B / #84DFDB, focus #0058A3 / #B3D6FF, paper #D7EDEC / #386668
   (first value LIGHT, second DARK).
3. `palette(name: str) -> dict`: "light" -> a copy of LIGHT, "dark" -> a copy of DARK, otherwise ValueError.
4. `resolve_theme(preference: str, system_is_light: bool) -> str`: "light" -> "light", "dark" -> "dark",
   "system" -> "light" if system_is_light else "dark"; anything else -> "light".
5. `system_is_light() -> bool`: on Windows read the DWORD `AppsUseLightTheme` from
   HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize with `winreg`
   and return value != 0. If winreg is unavailable or anything fails (OSError, ImportError), return True.
6. `contrast_ratio(a: str, b: str) -> float`: WCAG 2 contrast ratio of two hex colours. Accept "#RRGGBB" and
   "#RGB" (expand each digit), any case. Relative luminance: for each channel c = value/255;
   c = c/12.92 if c <= 0.04045 else ((c+0.055)/1.055) ** 2.4; L = 0.2126 R + 0.7152 G + 0.0722 B.
   Ratio = (Lmax + 0.05) / (Lmin + 0.05).
