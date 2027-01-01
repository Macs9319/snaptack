# Distribute as a .deb, and keep user data on removal

Snaptack is for any Ubuntu user, including people who never open a terminal. It
will be a `.deb` package, which replaces the install script. Only Ubuntu 26.04
is supported at first.

A snap in App Center would be easier to find. But a sandboxed one would need its
shortcuts and shell extension reworked, and an unsandboxed one needs manual
approval. A Flatpak has similar limits, and Ubuntu does not set it up by default.

The install script deleted kept pins when uninstalling. A package is removed for
everyone on the computer and should not touch personal folders, so kept pins now
stay until the user deletes them in Snaptack's settings.

## Consequences

- Unencrypted kept pins can outlive Snaptack. The README must say so and point
  to the button that deletes them.
- Shortcuts, starting at login and the shell extension belong to each user, so
  Snaptack sets them up on first start instead of during installation.
- Updates are manual until there is a PPA, which version 1.0 requires. Snaptack
  does not check for updates itself, because it makes no network connections.
