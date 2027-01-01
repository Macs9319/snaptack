# Snaptack

Snip, annotate and pin screenshots on Ubuntu.

Press a key to freeze the screen, drag out a region, draw on it, then copy it,
save it, or pin it so it floats above your other windows.

![Snaptack annotating a sample window with a box, an arrow, text, a numbered step and pixelated contact details, with the toolbar below the selection](docs/screenshot.png)

- **Snip** any region or a whole monitor, with a magnifier and colour picker.
- **Annotate** with rectangles, ellipses, lines, arrows, pen, highlighter,
  pixelation, text and numbered steps, with undo and redo.
- **Pin** snips, images or clipboard text on top of everything. Move, zoom,
  fade, rotate and flip them, or let clicks pass through.
- **Kept**: pins come back after you log out or restart, unless you choose
  otherwise.
- **Quiet**: no flash or shutter sound for Snaptack's own captures.
- **No extra packages** on a standard Ubuntu Desktop install.

## Requirements

Ubuntu 26.04 with its standard GNOME 50 desktop, which always uses Wayland. It
needs Python 3, GTK 3, PyGObject and pycairo, and XWayland for pins. Ubuntu
Desktop includes all of them.

## Install

```bash
git clone https://github.com/Macs9319/snaptack.git
cd snaptack
python3 install.py
```

This installs for your user only and does not need `sudo`. Log out and back in
once so GNOME loads the extension that silences the flash and shutter sound.
The first snip asks for permission to take screenshots.

| Default shortcut | Action |
| --- | --- |
| Ctrl+Alt+S | Snip |
| Ctrl+Alt+V | Pin the clipboard (image, image file or text) |
| Ctrl+Alt+H | Hide or show pins |

### Installer options

| Option | Effect |
| --- | --- |
| `--snip-key F1` | Use another shortcut; also `--pin-key` and `--toggle-key` |
| `--replace-keys` | Take over shortcuts that something else already uses |
| `--no-autostart` | Do not start at login |
| `--uninstall` | Remove Snaptack and its kept pins, and restore any shortcuts it replaced |

Without `--replace-keys`, a shortcut that is already in use is left alone.
To update, run `git pull`, then `python3 install.py` with the same options, then
`snaptack quit`. The next snip starts the new version.

## Snipping

Drag to select, or click for the whole monitor. Drag the handles to resize.

| Key | Action |
| --- | --- |
| 1 to 9 | Rectangle, ellipse, line, arrow, pen, highlighter, pixelate, text, step |
| Scroll | Stroke width |
| Shift while drawing | Square, circle or 15° angles |
| Arrows | Move the selection 1 px (Ctrl grows, Shift shrinks) |
| Enter or double-click | Copy |
| Ctrl+T | Pin |
| Ctrl+S | Save as PNG or JPEG |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| R | Reuse the last region |
| C | Copy the colour under the pointer |
| X | Switch between hex and RGB |
| Right-click | Clear the selection |
| Esc | Cancel |

In the text tool, click elsewhere or press Ctrl+Enter to finish.

### Faster snips

With several or very large monitors, a snip can take a few seconds to appear,
because GNOME compresses every screenshot. Tick *Faster snips (uses screen
sharing)* in the Settings window to avoid that. Ubuntu then asks which monitors to
share: choose all of them and let it remember your choice.

Snaptack takes one picture of each monitor and stops sharing at once. GNOME may
briefly show its screen sharing icon, which can end up in the snip. The
permission covers the monitors connected at that moment, so tick it again for
another setup. If sharing fails, Snaptack uses a screenshot instead. After three
failures in a row, *Faster snips* turns itself off for that setup.

If screenshots take over a second, Snaptack suggests *Faster snips* once for each
monitor setup.

> [!WARNING]
> Pixelated text can sometimes be reconstructed. Crop out real secrets instead.

## Pins

| Input | Action |
| --- | --- |
| Drag, or arrow keys | Move |
| Scroll, or + and - | Zoom |
| Ctrl+scroll | Fade |
| 1 / 2 | Rotate left / right |
| 3 / 4 | Flip horizontally / vertically |
| 0 or middle-click | Original size |
| Ctrl+C / Ctrl+S | Copy / save |
| Double-click or Esc | Close |
| Right-click | All options, including click-through |

A click-through pin ignores the mouse. Use *Make pins clickable again* in the
tray menu to get it back.

Pins come back where you left them after you quit Snaptack, log out or restart.
Click-through is switched off when they return. Closing a pin deletes its stored
copy. Pins that were hidden return hidden, and a notification tells you which
shortcut shows them. A pin from a monitor that is no longer connected moves onto
the nearest monitor and stays there.

If pins cannot be stored, for example because the disk is full, a notification
says so. They stay on screen, and Snaptack tries again at the next change.

To make one pin temporary, right-click it and tick *Don't keep this pin*. Its
stored copy is deleted at once, its border becomes dashed, and it is gone once
Snaptack stops. Untick it to keep the pin again.

To never store pins, turn off *Keep pins after restart* in the Settings window. This
deletes all stored copies at once. Open pins stay on screen, but they and any
new pins are temporary. Turning it back on keeps all open pins except those with
*Don't keep this pin* ticked.

> [!IMPORTANT]
> Kept pins are stored **unencrypted** in `~/.local/state/snaptack/pins`. Other
> ordinary user accounts cannot open that folder. Programs you run,
> administrators of the computer, and anyone who can read its disk directly can.
> Close pins that show private things, or make them temporary.

## Settings

Choose *Settings…* in the tray menu. Changes take effect at once.

| Setting | Effect |
| --- | --- |
| Shortcuts | Change or remove the shortcut for each action. If something else uses one, Snaptack says what, and takes it over only if you agree. It goes back when Snaptack stops using it. |
| Keep pins after restart | See [Pins](#pins) |
| Faster snips | See [Faster snips](#faster-snips) |
| Start at login | Shortcuts answer faster, and pins come back by themselves |
| Quiet snips | Skip the flash and shutter sound for Snaptack's own captures, using a small GNOME extension. Log out and back in once after first turning it on. |

On the first start, the same window welcomes you. It changes no shortcuts and
nothing else on your desktop until you choose *Start using Snaptack*.

*Report a problem…* opens a form on GitHub in your browser, with the versions of
Snaptack, Ubuntu and GNOME filled in. Nothing is sent until you submit it.

*Delete all my Snaptack data…* closes all pins, deletes everything Snaptack
stored for you, gives back shortcuts it took over, and quits.

## Command line

```bash
snaptack snip              # start a snip
snaptack snip --delay 3    # wait first, for example to open a menu
snaptack pin picture.png   # pin an image file
snaptack paste             # pin the clipboard
snaptack toggle            # hide or show pins
snaptack quit
```

## Limits

- Wayland does not tell apps where other windows are, so there is no automatic
  window detection.
- The quiet extension is marked for GNOME 50. On other versions GNOME ignores
  it and the flash and sound return; everything else keeps working.

## How it works

Screenshots go through the desktop portal, so Ubuntu's screenshot permission
applies. A snip is held in memory unless you save or pin it, and the file the
portal creates is deleted as soon as it has been read. *Faster snips* uses the
portal's screen sharing instead, which has its own permission and creates no
file. Snaptack makes no network connections.

The app runs through XWayland because Wayland gives apps no way to place windows
or keep them on top. The GNOME Shell extension in `shell-extension/` takes no
screenshots: it only skips the flash and sound for Snaptack's next capture.

## Development

```bash
python3 -m snaptack snip                   # run without installing
python3 -m snaptack snip --image some.png  # use a file as the screen
python3 -m unittest
```

Run `snaptack quit` first if an installed copy is running, because only one
instance runs at a time.

## Licence

Copyright (C) 2026 Macs9319

Snaptack is free software: you can redistribute it and/or modify it under the
terms of the GNU General Public License version 3, as published by the Free
Software Foundation. It comes with no warranty. See [LICENSE](LICENSE).
