from typing import Tuple

def panel_modes(width: int, sessions_hidden: bool = False, progress_hidden: bool = False) -> Tuple[str, str]:
    """
    Determines the layout mode for sessions and progress panels based on window width and hidden flags.
    
    Args:
        width: The current viewport width in pixels.
        sessions_hidden: Boolean flag indicating if the sessions panel should be hidden when docked.
        progress_hidden: Boolean flag indicating if the progress panel should be hidden when docked.
        
    Returns:
        A tuple (sessions_mode, progress_mode) where each mode is "docked", "drawer", or "hidden".
    """
    # Determine base modes based on width
    if width >= 1120:
        sessions_base = "docked"
        progress_base = "docked"
    elif 800 <= width <= 1119:
        sessions_base = "docked"
        progress_base = "drawer"
    else: # width < 800
        sessions_base = "drawer"
        progress_base = "drawer"

    # Apply hidden flags. 
    # Rule: A panel whose mode is "docked" becomes "hidden" if its *_hidden flag is True.
    # Rule: A "drawer" panel stays "drawer" regardless of the flag.
    
    sessions_mode = "hidden" if (sessions_base == "docked" and sessions_hidden) else sessions_base
    progress_mode = "hidden" if (progress_base == "docked" and progress_hidden) else progress_base
    
    return (sessions_mode, progress_mode)

def drawer_width(preferred: int, viewport_width: int) -> int:
    """
    Calculates the effective width for a drawer panel.
    
    Args:
        preferred: The preferred width for the drawer.
        viewport_width: The total available width of the viewport.
        
    Returns:
        The calculated width, which is min(preferred, viewport_width - 32), but never below 0.
    """
    max_allowed = viewport_width - 32
    return max(0, min(preferred, max_allowed))

def composer_lines(text_lines: int, available_height: int, line_px: int) -> int:
    """
    Calculates the number of lines to display in the composer.
    
    Args:
        text_lines: The total number of lines of text available.
        available_height: The total height available for the composer area.
        line_px: The pixel height of a single line.
        
    Returns:
        The number of lines to show, constrained between 2 and 6, and also limited by available height.
    """
    # Calculate max lines based on height constraint
    # max_lines = min(6, (available_height // 3) // line_px)
    height_constrained_max = (available_height // 3) // line_px
    
    # The effective maximum is the minimum of 6 and the height-constrained value
    effective_max = min(6, height_constrained_max)
    
    # Final result is max(2, min(text_lines, effective_max))
    return max(2, min(text_lines, effective_max))
