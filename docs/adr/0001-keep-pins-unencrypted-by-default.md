# Keep pins by default, in unencrypted files

Pins used to exist only in memory, so logging out lost them. Every pin is now a
kept pin unless the user makes it temporary or turns the feature off, and kept
pins are stored unencrypted in a folder only that user account can open.

We chose this knowing that pins can show private information. Keeping only
marked pins would be more private, but people would discover the option after
losing a pin. Encrypting the files would not stop programs running as the same
user, and it would add a key to manage.

## Consequences

- Anyone who can read the disk directly, and any program running as the user,
  can read kept pins. The README must say so.
- Closing a pin, making it temporary or turning the feature off deletes its
  stored copy at once, so that what is on disk matches what the user expects.
