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
- **Copy text** out of a snip or pin, without sending anything online.
- **Kept**: pins come back after you log out or restart, unless you choose
  otherwise.
- **Quiet**: no flash or shutter sound for Snaptack's own captures.

## Requirements

Ubuntu 26.04 with its standard GNOME 50 desktop, which always uses Wayland. The
package installs anything else that is missing.

## Install

Download the `.deb` file from the
[latest release](https://github.com/Macs9319/snaptack/releases/latest),
double-click it and choose *Install*. Then start Snaptack from your apps. A
window welcomes you and sets up shortcuts and starting at login.

Log out and back in once so GNOME loads the extension that silences the flash and
shutter sound. The first snip asks for permission to take screenshots.

To update, install the newer file the same way. A running copy keeps working, and
the new version is used the next time Snaptack starts.

If you installed Snaptack with its earlier install script, just install the
package and start it. It removes the old copy and keeps your pins, settings and
shortcuts. Ubuntu asks for the screenshot permission again, and *Faster snips* has
to be turned on again.

| Default shortcut | Action |
| --- | --- |
| Ctrl+Alt+S | Snip |
| Ctrl+Alt+V | Pin the clipboard (image, image file or text) |
| Ctrl+Alt+H | Hide or show pins |

### Remove

1. To delete your pins and settings too, choose *Delete all my Snaptack data…* in
   the [Settings window](#settings) first. Every user of the computer has their
   own.
2. Right-click Snaptack in your apps, choose *App Details*, then *Uninstall*. Or
   run `sudo apt remove snaptack`.

Without the first step, pins stay on the disk **unencrypted** in
`~/.local/state/snaptack`, and settings in `~/.config/snaptack`. You can also
delete those two folders by hand.

## Snipping

Drag to select, or click for the whole monitor. Drag the handles to resize.

| Key | Action |
| --- | --- |
| 1 to 9 | Rectangle, ellipse, line, arrow, pen, highlighter, pixelate, text, step |
| Scroll | Stroke width |
| Shift while drawing | Square, circle or 15° angles |
| Arrows | Move the selection 1 px (Ctrl grows, Shift shrinks) |
| Enter or double-click | Copy |
| Ctrl+Shift+C | [Copy text](#copy-text) |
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

## Copy text

Press Ctrl+Shift+C in a snip or on a pin, or choose *Copy text* in the toolbar or
the pin's menu. Snaptack reads the text in the image and puts it on the clipboard.
A notification says how much it found, but not what. If there is no text, the
clipboard stays as it is.

Everything happens on your computer, with a program called Tesseract. It reads the
image as you see it, so text you covered or pixelated in a snip is not copied.
Press Esc to stop a reading in a snip. It gives up by itself after 20 seconds.

Expect to correct a few characters. It works best on normal screen text that is
upright. It is weak on handwriting, photos and low contrast, and the indentation
of code is lost.

### Other languages

Snaptack reads English and the language of your desktop. Apart from English, each
language is a package that you install once. For example, for German:

```bash
sudo apt install tesseract-ocr-deu
```

This command lists all languages:

```bash
apt search --names-only '^tesseract-ocr-'
```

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
| Ctrl+Shift+C | [Copy text](#copy-text) |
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
stored for you, gives back shortcuts it took over, and quits. Use it before you
uninstall Snaptack.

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

*Copy text* hands the image to Tesseract and gets the text back directly, so neither
is written to a file.

The app runs through XWayland because Wayland gives apps no way to place windows
or keep them on top. The GNOME Shell extension in `shell-extension/` takes no
screenshots: it only skips the flash and sound for Snaptack's next capture.

## Development

```bash
bin/snaptack snip                   # run without installing
bin/snaptack snip --image some.png  # use a file as the screen
python3 -m unittest
```

Run `snaptack quit` first if an installed copy is running, because only one
instance runs at a time. Both use the same pins and settings. Shortcuts and
starting at login that you set up from a checkout run that checkout. *Quiet snips*
needs the package.

*Copy text* needs the packages `tesseract-ocr` and `tesseract-ocr-eng`. Without them,
the tests that use it are skipped.

To build the package, install the tools once with
`sudo apt install build-essential debhelper dh-python`. Then run this, which puts
`snaptack_<version>_all.deb` in the folder above:

```bash
dpkg-buildpackage --build=binary --no-sign
```

The version is in `snaptack/__init__.py` and `debian/changelog`.

## Licence

Copyright (C) 2026 Macs9319

Snaptack is free software: you can redistribute it and/or modify it under the
terms of the GNU General Public License version 3, as published by the Free
Software Foundation. It comes with no warranty. See [LICENSE](LICENSE).
