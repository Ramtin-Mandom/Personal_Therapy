# Job tracker performance improvements

The Job tracker felt slow: clicking a job, scrolling the list, resizing the window and dragging the divider
all stuttered or froze. With only 15 tracked jobs the data layer was never the problem. Reading the database,
the details cache and the background reader and writer threads together cost a few milliseconds. Almost all
of the time was spent inside Tk drawing the window. This note explains how the causes were found, why each
one was slow, and what changed.

## How the causes were found

1. **Profile Python first.** `cProfile` around tracker interactions showed only 2–30 ms of Python per
   interaction, while each interaction took seconds. The time was inside Tcl/Tk itself.
2. **Time single events.** Processing events one at a time with `dooneevent` showed that selecting a job
   produced one event that blocked for 1.5–2.7 seconds.
3. **Isolate operations.** Each part of the detail-pane update was timed separately. Changing a row's tag or
   the list selection took about 1,650 ms. Everything else took under 55 ms.
4. **Strip the window down.** Pages, the sidebar and panes were removed one at a time while resizing, to see
   which part of the window carried the cost.
5. **Check with small synthetic windows.** Small stand-alone Tk scripts measured the cost of each widget type
   and of nested frames. This confirmed the rule of thumb behind the remaining fixes: on Windows, each
   widget is a native window that is repainted on every layout change, and a full-size ttk frame
   double-buffers its whole area.

All measurements used fictional jobs in a temporary data folder, never the real job database.

## Results (15 jobs)

| Action | Before | After |
|---|---|---|
| Click a job | 1,500–2,700 ms | ~25 ms |
| Arrow keys through the list | stalled with the clicks | ~0.3 ms |
| Change a row in the list | ~1,650 ms | ~16 ms |
| Window resize, while dragging an edge | ~320 ms per step | ~60 ms per step, one layout on release |
| Drag the divider | ~200–360 ms per mouse move | guide line only, one layout on release |
| Switch pages | ~125 ms | ~70 ms |

## 1. The selected-row outline (the main cause)

**Reason.** The job list draws an outline around the selected row while keeping the row's status colour. It
used a ttk *image element* built from a 5×5 pixel image, stretched to fill every row. Ttk fills an image
element by tiling: it draws the image once per tile. A 3×3 pixel centre tiled across a 900×28 pixel row means
about 3,000 draws per row, and Windows blends transparent images in software. The element sat in every
row's layout, selected or not, so any repaint of the list paid that cost for each visible row. Clicking a job,
scrolling, resizing, dragging the divider, or uncovering part of the window while moving it all repainted
the list and froze the app for 1.5–2.7 seconds.

A larger image (4096×96, so each part is drawn once) cut the cost to about 16 ms. It was still slower than
necessary because Windows has to blend a large transparent image on every row.

**Fix** (`employ_me/theme.py`). The outline is now a ttk `border` element taken from the clam theme. It is
flat (invisible) by default and `solid` in the selected state:

```python
style.element_create("Tracker.rowOutline", "from", "clam", "border")
style.configure("Tracker.Treeview.Row", relief="flat", borderwidth=1, bordercolor=TEXT)
style.map("Tracker.Treeview.Row", relief=[("selected", "solid")])
```

There is no image, so nothing is tiled or blended. In a stand-alone test this resized twice as fast as the
large image, and it keeps the status colours of the selected row as before.

## 2. Nested full-size ttk frames

**Reason.** On Windows a ttk frame double-buffers: on every repaint it draws its whole area into an
off-screen bitmap and copies it to the screen. Layout containers were all ttk frames, and they were nested.
The detail pane sat under about nine full-size ttk layers: the content area, page, panes, card border, card
body, content, scroll page frame and scroll body. In a synthetic window, 8 nested ttk frames cost 66 ms per
resize and 20 cost 299 ms, while 20 classic `tk.Frame`s cost 65 ms.

**Fix** (`employ_me/editors.py`, `employ_me/ui.py`, `employ_me/tracker_view.py`). A new helper,
`plain_frame(parent, prefix)`, returns a classic `tk.Frame` painted in the surface colour (`Card`, `Sidebar`,
`Banner`, `Border` or the page background). `frame()`, `card()`, `window()`, `FixedPage`, `ScrollPage`, the
app's content area, sidebar and setup banner, and the tracker's two panes now use it. `surface()` also reads
a `surface_style` marker on these frames, so labels and buttons inside them still pick the Card or Sidebar
styles. Asymmetric ttk padding was replaced with pack padding, and in `ScrollPage` with an offset of the
body inside its canvas. The scroll maths now uses `content_height()`, the body height plus padding. Every
page benefits, not only the tracker.

## 3. Count cards and the job facts grid drawn on canvases

**Reason.** Each widget is a native window with its own repaint cost. The six count cards at the top of the
tracker used about 25 widgets (border frame, body frame and two labels each). The facts grid in the detail
pane used three widgets per fact, about 24 for a typical job.

**Fix** (`employ_me/tracker_view.py`). `build_stats` draws the six cards (rectangle, number and caption) on
one `tk.Canvas` and repositions them when its width changes. A new `FactGrid` class draws the caption and
value pairs in two columns as canvas text, wrapping values to the column width, and sets its height to fit.
`tracker.stats[...]` and `tracker.facts[...]` remain `StringVar`s, so the rest of the code and the tests are
unchanged. The facts no longer need wrap-length updates on every resize. About 48 native windows are gone.

## 4. Dragging the divider

**Reason.** The `ttk.Panedwindow` re-lays out both panes on every mouse move during a drag. With the detail
pane full of widgets, that was 200 ms or more per move.

**Fix** (`employ_me/tracker_view.py`). The divider is now a classic `tk.PanedWindow` with
`opaqueresize=False`. A thin guide line in the border colour follows the mouse, and the panes are laid out
once when the button is released. `sashpos` became `sash_place`, and the 3:2 pane weights became
`stretch="always"` on both panes.

## 5. Resizing the window by dragging an edge

**Reason.** Even after the fixes above, laying out the whole tracker takes Tk on Windows about 300 ms, because
every visible widget is repainted (the job table costs about 35 ms and each text box about 15 ms). During a
live edge drag Windows asks for a layout at every step, so the window updated at about three frames a second.

**Fix** (`employ_me/ui.py`). Pages are now placed in the content area with `place(relwidth=1, relheight=1)`
instead of being packed. When the content area changes size while a mouse button is physically held
(`mouse_button_held()`, using `GetAsyncKeyState` on Windows), `content_resized` holds the page at its current
size. A 50 ms poll (`finish_resize`) waits for the button to be released and then restores the relative size,
so the page is laid out once. A drag step now costs about 60 ms instead of about 320 ms. Resizes without a
held button (maximize, snapping, resizes made in code and the tests) still lay out immediately. On other
platforms `mouse_button_held()` returns `False` and nothing changes. The pending poll is cancelled when the
app closes.

The hold was checked by simulating a drag in code; it has not yet been tried with a real mouse drag.

## What did not need changing

- **Database reads, the in-memory job cache, and the reader and writer threads** were already fast: a refresh
  decodes only the jobs that changed, and searching is done in memory.
- **The Windows file-drop hook** on the job list sends that list's messages through a Python callback.
  Measured with and without it, the difference was within noise.
- **Moving the window** was already cheap (about 3 ms), because Windows does not repaint the content. It felt
  slow before only because uncovering part of the window repainted the list, which was cause 1.

## Remaining cost

One full layout of the tracker still takes about 150–300 ms. This happens after a resize is released or when
switching pages, and it is the cost of repainting about 90 native widgets with Tk on Windows. Going further
would mean drawing more of the detail pane on canvases or text widgets instead of separate labels and
buttons.
