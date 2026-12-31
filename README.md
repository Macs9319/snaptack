# Snaptack

Snip, annotate and pin screenshots on Ubuntu (GNOME, Wayland or X11).
It uses only packages that ship with Ubuntu Desktop.

## Install

    python3 install.py                 # for your user only, no sudo
    python3 install.py --uninstall     # removes it and restores shortcuts

| Default shortcut | Action |
| --- | --- |
| Ctrl+Alt+S | Snip |
| Ctrl+Alt+V | Pin the clipboard (image, image file or text) |
| Ctrl+Alt+H | Hide or show pins |

Change them with `--snip-key`, `--pin-key` and `--toggle-key`, for example
`--snip-key F1`. A shortcut that is already in use is left alone unless you add
`--replace-keys`. Snaptack starts at login unless you pass `--no-autostart`.

The first snip asks for permission to take screenshots.

A small GNOME Shell extension (`shell-extension/`) skips the flash and shutter
sound for Snaptack's own captures. It loads after you log out and back in once.

## Snipping

Drag to select, or click for the whole screen. Drag the handles to resize.

| Key | Action |
| --- | --- |
| 1 to 9 | Rectangle, ellipse, line, arrow, pen, highlighter, pixelate, text, step |
| Scroll | Stroke width |
| Shift while drawing | Square, circle or 15° angles |
| Arrows | Move the selection 1 px (Ctrl grows, Shift shrinks) |
| Enter or double-click | Copy |
| Ctrl+T / Ctrl+S | Pin / save |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| R | Reuse the last region |
| C / X | Copy the colour under the pointer / switch hex and RGB |
| Right-click / Esc | Clear the selection / cancel |

In the text tool, click elsewhere or press Ctrl+Enter to finish.
Pixelated text can sometimes be reconstructed; cover real secrets with something solid.

## Pins

Drag to move, scroll to zoom, Ctrl+scroll to fade, double-click or Esc to close.
Keys 1/2 rotate, 3/4 flip, 0 resets the size. Right-click for everything else.

## Limits

- Wayland does not tell apps where other windows are, so there is no automatic
  window detection.
- Pins are not kept after you quit Snaptack.

## Development

    python3 -m snaptack snip                   # run from this folder
    python3 -m snaptack snip --image some.png  # use a file as the screen
    python3 -m unittest
