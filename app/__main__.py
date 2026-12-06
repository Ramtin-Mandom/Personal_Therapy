"""Entry point: python -m app (and the packaged Reflection.exe)."""
import sys
import tkinter as tk


def _dpi_aware():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass


def main():
    _dpi_aware()
    from app.controller import Controller
    from app.paths import data_dir
    from app.ui.app_window import AppWindow

    root = tk.Tk(className="Reflection")
    controller = Controller(data_dir())
    AppWindow(root, controller)
    root.mainloop()


if __name__ == "__main__":
    main()
