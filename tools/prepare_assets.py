"""Copies the runtime artwork from logos/ into app/assets/ at the sizes the UI shows.

Tk can only shrink images by whole-number factors, so illustrations are resampled here once
(with Pillow, a development dependency) instead of at every start. Run after changing logos/:
    .venv\\Scripts\\python tools\\prepare_assets.py
"""
import os
import shutil

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "logos")
DST = os.path.join(ROOT, "app", "assets")

ICONS = ["new-session", "session-history", "settings", "sidebar-toggle", "send", "stop", "goals", "progress",
         "next-step", "summary", "privacy", "schedule-connection", "mic"]
FEELINGS = ["depressed", "tired", "lost", "sad", "ready"]
ILLUSTRATIONS = {"welcome-chat": (270, 162), "empty-goals": (192, 120), "empty-progress": (160, 100),
                 "session-complete": (192, 120), "goal-milestone": (192, 120)}


def main():
    os.makedirs(DST, exist_ok=True)
    for theme in ("light", "dark"):
        for name in ICONS:
            shutil.copyfile(os.path.join(SRC, "ui-icons", f"{name}-{theme}.png"),
                            os.path.join(DST, f"{name}-{theme}.png"))
        for name in FEELINGS:
            shutil.copyfile(os.path.join(SRC, "emotions", f"{name}-{theme}.png"),
                            os.path.join(DST, f"{name}-{theme}.png"))
        for name, size in ILLUSTRATIONS.items():
            with Image.open(os.path.join(SRC, "illustrations", f"{name}-{theme}.png")) as im:
                im.convert("RGBA").resize(size, Image.LANCZOS).save(os.path.join(DST, f"{name}-{theme}.png"))
        with Image.open(os.path.join(SRC, "brand", f"page-fold-{theme}.png")) as im:
            im.convert("RGBA").resize((64, 64), Image.LANCZOS).save(os.path.join(DST, f"mark-{theme}.png"))
        for size in (16, 32, 48):
            shutil.copyfile(os.path.join(SRC, "app-icons", f"page-fold-{theme}-{size}.png"),
                            os.path.join(DST, f"app-{theme}-{size}.png"))
        # Icons on filled accent buttons are tinted to the theme background colour (logos/README.md).
        canvas = {"light": (0xFC, 0xFE, 0xFE), "dark": (0x10, 0x24, 0x26)}[theme]
        for name in ("send",):
            with Image.open(os.path.join(SRC, "ui-icons", f"{name}-{theme}.png")) as im:
                alpha = im.convert("RGBA").getchannel("A")
                tinted = Image.new("RGBA", im.size, canvas + (0,))
                tinted.putalpha(alpha)
                tinted.save(os.path.join(DST, f"{name}-onaccent-{theme}.png"))
    shutil.copyfile(os.path.join(SRC, "app-icons", "page-fold-light.ico"), os.path.join(DST, "app.ico"))
    print(f"assets written to {DST}: {len(os.listdir(DST))} files")


if __name__ == "__main__":
    main()
