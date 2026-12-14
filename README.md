# Label Fixer

Extracts a 4x6 shipping label embedded in a full-page (Letter/A4) PDF and
prints it straight to a Windows label printer (e.g. Rongta RP245) at the
printer's own native resolution — no snip/Paint/rotate steps, which is
what was blurring the barcodes.

Two ways to use it:
- `gui.py` — point-and-click app: add one or more PDFs, flip between
  them, see a side-by-side Original/Fixed preview of exactly what will
  print, pick a printer, hit Print.
- `label_print.py` — command-line version, same engine, scriptable.

Both share the same extraction/printing logic in `core.py`.

**How the label is found:** the app looks for a 4x6-shaped picture, then a
4x6-shaped frame, and opens the first page that has one (so instructions
and return slips are left out). If it finds neither, it only trims the
white margins and says so; use **Select manually...** to drag a box
around the label. Whatever is selected is scaled to fit 4x6.

## Example

Carrier PDFs (USPS/UPS/FedEx/PirateShip/Shopify, etc.) commonly hand you
a full Letter-size page with the actual 4x6 label rotated into a corner
of it — that's the part that prints tiny/fuzzy if you just hit Ctrl+P.
`examples/sample_label_raw.pdf` and `examples/sample_label_raw_2.pdf`
are synthetic labels (fake names/addresses/tracking numbers, not real
shipments) in exactly that shape, so you can try the app immediately
without needing a real label.

**Before** — the raw PDF as a carrier gives it to you:

<img src="examples/before_full_page.png" width="360" alt="Raw full-page PDF with the label rotated in the corner">

**After** — auto-cropped, rotated upright, rendered at print resolution:

<img src="examples/after_corrected_label.png" width="220" alt="Corrected, upright 4x6 label">

**The GUI**, with both sample files loaded — the "Viewing" bar lets you
flip between loaded files with **‹ Prev** / **Next ›** (or the dropdown),
the Preview card always shows **Original** next to **Fixed** so you can
see what changed before you print, and **Print** is pinned in its own
pane on the right so it's always fully visible no matter how tall the
preview gets:

<img src="examples/gui_app_label_area.png" width="720" alt="GUI showing the file switcher, side-by-side original/fixed preview, the rotate and label-area buttons, and the Print pane on the right">

Try it yourself:
```
uv run python gui.py
```
then **Add files...** and select both `examples/sample_label_raw.pdf`
and `examples/sample_label_raw_2.pdf` to try the file switcher.

## Setup (one time)

1. In Windows, set your label printer's default paper size to 4x6 in
   (Devices & Printers → your printer → Printing Preferences).
2. Install [uv](https://docs.astral.sh/uv/), then sync dependencies:
   ```
   uv sync
   ```
   (`pywin32` is only pulled in on Windows, for the actual printing step.)

## GUI

```
uv run python gui.py
```
or double-click **LabelFixer.bat**.

1. **Add files...** to load one or more shipping-label PDFs (multi-select
   is supported).
2. Use the **Viewing** bar to flip between loaded files with **‹ Prev**
   / **Next ›**, jump directly via the dropdown, or **Remove** the one
   currently shown.
3. The **Preview** card shows **Original (as received)** next to
   **Fixed (what will print)** for whichever file is selected. If the
   rotation guessed wrong, nudge it 90° at a time with the **↶ / ↷**
   rotate buttons and both previews update. If the wrong area was picked,
   click **Select manually...**, drag a box around the label and click
   **Use this area**. **Back to auto** undoes it.
4. The **Print** pane on the right holds the **Printer** and **Copies**
   controls. Check **Print all pages in this file** for a multi-page
   PDF, or **Print every loaded file** to batch through everything
   you've added, then click **Print**.
5. **Save corrected PDF...** exports a cropped/rotated vector PDF for
   the currently viewed file as a fallback you can print from any PDF
   viewer at "Actual Size / 100%".

## CLI

Run everything through `uv run` so it uses the project's own environment:

```
# See installed printers and confirm the exact name Windows uses
uv run python label_print.py --list-printers

# Sanity-check the crop/rotation before printing anything (safe on any OS)
uv run python label_print.py examples/sample_label_raw.pdf --preview check.png --no-print

# Print to the default printer
uv run python label_print.py label.pdf

# Print to a specific printer, 2 copies
uv run python label_print.py label.pdf --printer "Rongta RP245" --copies 2

# Multi-label PDF (one label per page)
uv run python label_print.py batch.pdf --all-pages --printer "Rongta RP245"

# Save a corrected vector PDF as a fallback (open in any PDF viewer and
# print at "Actual Size / 100%, no scaling")
uv run python label_print.py label.pdf --save-pdf corrected.pdf --no-print
```

Without `--page`, the CLI prints the first page where it detects a label.
Manual area selection is GUI-only.

Override rotation with `--rotate cw | ccw | 180 | none` if auto-detect
guesses wrong (some carriers lay labels out differently).

## Standalone .exe (optional)

Don't want to install uv/Python on the machine that prints labels?
Grab the prebuilt `LabelFixer.exe` from the
[Releases page](https://github.com/bsparker418-creator/Label_fixer/releases/latest) —
no setup needed, just download and double-click.

Or build it yourself: a single self-contained `LabelFixer.exe` (icon
included, no console window):

```
build_exe.bat
```

This runs on Windows only (PyInstaller builds for whatever OS it runs
on) and drops the result in `dist\LabelFixer.exe` — copy that one file
anywhere and double-click it.

## How it avoids the fuzzy-barcode problem

1. The PDF is cropped to just the label (detected or hand-selected, with
   white space trimmed) and rotated upright — done in **vector** space with PyMuPDF, not
   by rasterizing and rotating a bitmap.
2. The app asks Windows for the printer's actual native DPI
   (`GetDeviceCaps`) instead of guessing.
3. It rasterizes the label **once**, directly at that DPI and sized to
   fit 4x6, then
   converts to pure black/white (no dithering) so barcode bar edges stay
   sharp.
4. The bitmap is blitted to the printer 1:1 — no further scaling, which
   is the step a screenshot + Paint + driver "fit to page" pipeline
   normally does two or three times.

## Dev

```
uv run ruff check .     # lint
uv run ty check .       # type check
uv run pytest           # tests
```
Note: `ty` will flag `win32print`/`win32ui` as unresolved when run on
non-Windows machines — that's expected, they're Windows-only modules
guarded behind runtime imports.
