Write the Python module `app/ui/layout.py` (standard library only, no tkinter import). Pure functions that
decide the responsive window layout.

1. `panel_modes(width: int, sessions_hidden: bool = False, progress_hidden: bool = False) -> tuple[str, str]`
   Returns (sessions_mode, progress_mode); each is "docked", "drawer" or "hidden".
   - width >= 1120: both "docked".
   - 800 <= width <= 1119: sessions "docked", progress "drawer".
   - width < 800: both "drawer".
   - Then: a panel whose mode is "docked" becomes "hidden" if its *_hidden flag is True. A "drawer" panel
     stays "drawer" regardless of the flag.

2. `drawer_width(preferred: int, viewport_width: int) -> int`
   returns min(preferred, viewport_width - 32), but never below 0.

3. `composer_lines(text_lines: int, available_height: int, line_px: int) -> int`
   The composer shows between 2 and 6 lines. The maximum is also limited to one third of the available
   height: max_lines = min(6, (available_height // 3) // line_px), but max_lines is at least 2.
   Return max(2, min(text_lines, max_lines)).
