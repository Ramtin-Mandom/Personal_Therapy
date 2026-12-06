"""Theme colours (from UI design.md) and WCAG contrast checks."""
try:
    import winreg
except ImportError:
    winreg = None

ROLES = ("background", "panel", "text", "muted", "border", "accent", "focus", "paper")

LIGHT = {
    "background": "#FCFEFE",
    "panel": "#EAF6F6",
    "text": "#173638",
    "muted": "#466467",
    "border": "#718D8F",
    "accent": "#00676B",
    "focus": "#0058A3",
    "paper": "#D7EDEC",
}

DARK = {
    "background": "#102426",
    "panel": "#193335",
    "text": "#E5F5F4",
    "muted": "#ABC5C4",
    "border": "#799597",
    "accent": "#84DFDB",
    "focus": "#B3D6FF",
    "paper": "#386668",
}

def palette(name: str) -> dict:
    if name == "light":
        return LIGHT.copy()
    elif name == "dark":
        return DARK.copy()
    else:
        raise ValueError(f"Unknown palette name: {name}")

def resolve_theme(preference: str, system_is_light: bool) -> str:
    if preference == "system":
        return "light" if system_is_light else "dark"
    elif preference in ("light", "dark"):
        return preference
    else:
        return "light"

def system_is_light() -> bool:
    if winreg is None:
        return True
    
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value != 0
    except OSError:
        return True

def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    hex_color = hex_color.lstrip("#").lower()
    if len(hex_color) == 3:
        hex_color = "".join(c * 2 for c in hex_color)
    elif len(hex_color) != 6:
        raise ValueError(f"Invalid hex color format: {hex_color}")
    
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return (r, g, b)

def relative_luminance(r: int, g: int, b: int) -> float:
    def channel(c: int) -> float:
        c_norm = c / 255.0
        if c_norm <= 0.04045:
            return c_norm / 12.92
        else:
            return ((c_norm + 0.055) / 1.055) ** 2.4
    
    r_lin = channel(r)
    g_lin = channel(g)
    b_lin = channel(b)
    
    return 0.2126 * r_lin + 0.7152 * g_lin + 0.0722 * b_lin

def contrast_ratio(a: str, b: str) -> float:
    try:
        r_a, g_a, b_a = hex_to_rgb(a)
        r_b, g_b, b_b = hex_to_rgb(b)
        
        l_a = relative_luminance(r_a, g_a, b_a)
        l_b = relative_luminance(r_b, g_b, b_b)
        
        l_max = max(l_a, l_b)
        l_min = min(l_a, l_b)
        
        return (l_max + 0.05) / (l_min + 0.05)
    except Exception:
        raise ValueError(f"Invalid color arguments for contrast ratio calculation.")
