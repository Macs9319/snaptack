import os
import signal
import sys

# Wayland gives apps no way to place windows or keep them on top; XWayland does.
os.environ["GDK_BACKEND"] = "x11"

import gi  # noqa: E402

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")

from .app import main  # noqa: E402

signal.signal(signal.SIGINT, signal.SIG_DFL)
sys.exit(main())
