"""Colours, fonts, ttk styles and themed artwork.

Performance rules carried over from the Employ Me tracker work (EM_improvement.md):
- Layout containers are classic tk.Frame widgets painted in a surface colour, never nested
  full-size ttk frames (a ttk frame double-buffers its whole area on every repaint).
- No ttk image elements: selection and focus use the clam theme's flat `border` elements, so
  nothing is tiled or alpha-blended per row.
- Long text (the transcript) lives in one tk.Text widget instead of one label per message.
"""
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from app.paths import asset
from app.ui.palette import palette, resolve_theme, system_is_light

FONT_FAMILIES = ("Source Sans 3", "Segoe UI")


class Theme:
    def __init__(self, root, preference="light", text_scale=100):
        self.root = root
        self.preference = preference
        self.mode = resolve_theme(preference, system_is_light())
        self.c = palette(self.mode)
        self.px = max(1.0, root.winfo_fpixels("1i") / 96.0)   # display scaling factor
        self.text_scale = text_scale
        available = set(tkfont.families(root))
        self.family = next((f for f in FONT_FAMILIES if f in available), "TkDefaultFont")
        self.fonts = {}
        self._images = {}
        self._tk_widgets = []     # (widget, {option: role}) for classic tk widgets
        self._image_users = []    # (widget, option, image name)
        self._listeners = []
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self._make_fonts()
        self._configure_styles()

    # ------------------------------------------------------------------ sizes and fonts
    def s(self, value):
        """Logical pixels at 100% to device pixels."""
        return int(round(value * self.px))

    def _font_px(self, size):
        return -max(8, int(round(size * self.px * self.text_scale / 100)))

    def _make_fonts(self):
        spec = {"body": (17, "normal"), "label": (15, "normal"), "label_bold": (15, "bold"),
                "meta": (14, "normal"), "title": (20, "bold"), "speaker": (14, "bold"),
                "heading": (17, "bold")}
        for name, (size, weight) in spec.items():
            if name in self.fonts:
                self.fonts[name].configure(family=self.family, size=self._font_px(size), weight=weight)
            else:
                self.fonts[name] = tkfont.Font(self.root, family=self.family, size=self._font_px(size),
                                               weight=weight)

    def line_px(self):
        return self.fonts["body"].metrics("linespace") + self.s(6)

    # ------------------------------------------------------------------ artwork
    def image(self, name):
        """Theme variant of an artwork file, e.g. image('send') -> send-light.png."""
        key = (name, self.mode)
        if key not in self._images:
            self._images[key] = tk.PhotoImage(master=self.root, file=asset(f"{name}-{self.mode}.png"))
        return self._images[key]

    def use_image(self, widget, name, option="image"):
        widget.configure(**{option: self.image(name)})
        self._image_users = [u for u in self._image_users if not (u[0] is widget and u[1] == option)]
        self._image_users.append((widget, option, name))

    # ------------------------------------------------------------------ classic widgets
    def paint(self, widget, **roles):
        """Colours a classic tk widget from palette roles and keeps it in sync on theme changes,
        e.g. paint(frame, bg="panel") or paint(text, bg="background", fg="text")."""
        self._tk_widgets.append((widget, roles))
        self._apply_one(widget, roles)
        return widget

    def _apply_one(self, widget, roles):
        try:
            widget.configure(**{opt: self.c[role] for opt, role in roles.items()})
        except tk.TclError:
            pass

    def frame(self, parent, role="background", **kw):
        kw.setdefault("highlightthickness", 0)
        kw.setdefault("bd", 0)
        f = tk.Frame(parent, **kw)
        return self.paint(f, bg=role)

    def on_change(self, callback):
        self._listeners.append(callback)

    # ------------------------------------------------------------------ switching
    def set_preference(self, preference=None, text_scale=None):
        if preference is not None:
            self.preference = preference
        if text_scale is not None:
            self.text_scale = text_scale
        self.mode = resolve_theme(self.preference, system_is_light())
        self.c = palette(self.mode)
        self._make_fonts()
        self._configure_styles()
        alive = []
        for widget, roles in self._tk_widgets:
            if widget.winfo_exists():
                self._apply_one(widget, roles)
                alive.append((widget, roles))
        self._tk_widgets = alive
        users = []
        for widget, option, name in self._image_users:
            if widget.winfo_exists():
                widget.configure(**{option: self.image(name)})
                users.append((widget, option, name))
        self._image_users = users
        for cb in self._listeners:
            cb()

    # ------------------------------------------------------------------ ttk styles
    def _configure_styles(self):
        c, st, f = self.c, self.style, self.fonts
        pad = (self.s(12), self.s(6))
        st.configure(".", background=c["background"], foreground=c["text"], font=f["label"],
                     bordercolor=c["border"], lightcolor=c["background"], darkcolor=c["background"],
                     troughcolor=c["panel"], focuscolor=c["focus"], selectbackground=c["accent"],
                     selectforeground=c["background"], fieldbackground=c["background"],
                     insertcolor=c["text"], arrowcolor=c["text"])
        for surface, bg in (("", c["background"]), ("Panel.", c["panel"])):
            st.configure(f"{surface}TLabel", background=bg, foreground=c["text"])
            st.configure(f"{surface}Muted.TLabel", background=bg, foreground=c["muted"], font=f["meta"])
            st.configure(f"{surface}Heading.TLabel", background=bg, foreground=c["text"], font=f["label_bold"])
            st.configure(f"{surface}Title.TLabel", background=bg, foreground=c["text"], font=f["title"])
            # clam draws the radio dot and check mark with indicatorforeground (black unless set), which is
            # invisible on the dark background. It has no indicatorcolor option.
            for kind in ("TRadiobutton", "TCheckbutton"):
                st.configure(f"{surface}{kind}", background=bg, foreground=c["text"],
                             indicatorbackground=c["background"], indicatorforeground=c["accent"])
                st.map(f"{surface}{kind}", background=[("active", bg)],
                       indicatorforeground=[("disabled", c["muted"])])
            # Quiet text buttons (links, secondary actions) on each surface.
            st.configure(f"{surface}Link.TButton", background=bg, foreground=c["accent"], borderwidth=0,
                         relief="flat", padding=(self.s(6), self.s(4)), font=f["label"], focusthickness=2,
                         anchor="w")
            st.map(f"{surface}Link.TButton", background=[("active", c["panel"] if bg == c["background"]
                                                          else c["background"])],
                   foreground=[("disabled", c["muted"])])
        st.configure("TButton", background=c["background"], foreground=c["text"], bordercolor=c["border"],
                     lightcolor=c["background"], darkcolor=c["background"], relief="solid", borderwidth=1,
                     padding=pad, focusthickness=2, focuscolor=c["focus"])
        st.map("TButton", background=[("pressed", c["panel"]), ("active", c["panel"])],
               foreground=[("disabled", c["muted"])])
        st.configure("Accent.TButton", background=c["accent"], foreground=c["background"],
                     bordercolor=c["accent"], lightcolor=c["accent"], darkcolor=c["accent"],
                     font=f["label_bold"])
        st.map("Accent.TButton", background=[("disabled", c["border"]), ("pressed", c["text"]),
                                             ("active", c["text"])],
               foreground=[("disabled", c["background"])])
        st.configure("TEntry", fieldbackground=c["background"], foreground=c["text"], bordercolor=c["border"],
                     lightcolor=c["background"], darkcolor=c["background"], padding=self.s(6))
        st.map("TEntry", bordercolor=[("focus", c["focus"])], lightcolor=[("focus", c["focus"])])
        st.configure("TCombobox", fieldbackground=c["background"], background=c["background"],
                     foreground=c["text"], bordercolor=c["border"], arrowcolor=c["text"], padding=self.s(4))
        st.map("TCombobox", fieldbackground=[("readonly", c["background"])],
               foreground=[("readonly", c["text"])], bordercolor=[("focus", c["focus"])],
               selectbackground=[("readonly", c["background"])], selectforeground=[("readonly", c["text"])])
        self.root.option_add("*TCombobox*Listbox.background", c["background"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["accent"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", c["background"])
        self.root.option_add("*TCombobox*Listbox.font", f["label"])
        st.configure("Vertical.TScrollbar", background=c["panel"], troughcolor=c["background"],
                     bordercolor=c["background"], lightcolor=c["panel"], darkcolor=c["panel"],
                     arrowcolor=c["muted"], gripcount=0)
        st.map("Vertical.TScrollbar", background=[("active", c["border"])])
        # Session list and other lists: flat rows; selection by fill colour, no image elements.
        st.configure("Treeview", background=c["panel"], fieldbackground=c["panel"], foreground=c["text"],
                     bordercolor=c["panel"], lightcolor=c["panel"], darkcolor=c["panel"], borderwidth=0,
                     rowheight=self.s(34), font=f["label"])
        st.map("Treeview", background=[("selected", c["background"])], foreground=[("selected", c["text"])])
        st.configure("Plain.Treeview", background=c["background"], fieldbackground=c["background"],
                     bordercolor=c["border"], borderwidth=1)
        st.configure("Treeview.Heading", background=c["panel"], foreground=c["muted"], font=f["meta"],
                     relief="flat", bordercolor=c["border"])
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("Menubutton.TMenubutton", background=c["background"], foreground=c["text"],
                     bordercolor=c["border"], arrowcolor=c["text"], relief="solid", borderwidth=1,
                     padding=(self.s(10), self.s(5)))
        st.map("Menubutton.TMenubutton", background=[("active", c["panel"])])
        st.configure("TSeparator", background=c["border"])

    def menu(self, parent):
        """A native popup menu coloured for the theme."""
        m = tk.Menu(parent, tearoff=False, font=self.fonts["label"])
        self.paint(m, bg="background", fg="text", activebackground="panel", activeforeground="text",
                   selectcolor="accent")
        return m
