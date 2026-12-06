"""Where the app keeps its data and finds its bundled artwork."""
import os
import sys

from app import APP_NAME


def data_dir():
    """Per-user private app-data folder, outside the repository and synced folders.
    REFLECTION_DATA_DIR overrides it (used for tests and synthetic demos)."""
    override = os.environ.get("REFLECTION_DATA_DIR")
    if override:
        return override
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, APP_NAME)


def asset(name):
    """Path to a bundled asset; works from source and from the PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "app", "assets", name)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", name)
