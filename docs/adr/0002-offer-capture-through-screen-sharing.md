# Offer capture through screen sharing

The portal's screenshots arrive as PNG files. GNOME needs about two seconds to
compress three high-resolution screens, which is most of the time between the
shortcut and the overlay. The portal's screen sharing delivers plain pixels, so
Snaptack can take one picture per screen that way.

It is off until the user turns it on, because its permission is broader: it
allows recording the screen, not only taking screenshots. The permission dialog
therefore appears when the user ticks the option, never in the middle of a snip.

We also considered reading pixels in our GNOME Shell extension. GNOME 50 does
not return them to JavaScript, and the extension would have had to bypass the
portal. Capturing only one screen does not help, because one large screen takes
about as long to compress as all of them.

## Consequences

- There are two ways to capture. Every failure of the faster one must end in a
  normal screenshot, so that the shortcut always works.
- Permissions are remembered per monitor setup.
- It uses GStreamer's PipeWire support, which GNOME Shell already installs.
