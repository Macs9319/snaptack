# Releasing Snaptack

Ubuntu's updater gets Snaptack from a PPA on Launchpad. The package adds that
source when it is installed, so people who double-click the `.deb` from GitHub
get later versions without a terminal. Removing Snaptack removes the source.

Two different keys are involved:

- **Your signing key** proves to Launchpad that an upload is yours. You make it
  and must back it up.
- **The PPA's key** signs what users download. Launchpad makes and keeps it. Its
  public half is in `debian/ppa.sources`.

## Once: account, key and PPA

The name and email address in your key become public. Use ones you are happy to
show.

1. Create an account at <https://login.launchpad.net>. Your Launchpad name becomes
   part of the PPA's address and is awkward to change later.
2. Install the tools:

   ```bash
   sudo apt install build-essential debhelper dh-python dput lintian
   ```

3. Make a key, and choose a strong passphrase when asked. The email address must
   be one that you confirmed on Launchpad.

   ```bash
   gpg --quick-generate-key "NAME <EMAIL>" rsa4096 sign,cert 3y
   gpg --quick-add-key FINGERPRINT rsa4096 encr 3y
   ```

   The first command prints the 40-character fingerprint. Launchpad sends an
   encrypted message to check the key, which is what the second part is for.
4. **Back up the key** now, before using it. See [below](#back-up-the-signing-key).
5. Publish its public half, then add the fingerprint on your Launchpad page under
   *OpenPGP keys*. It can take a few minutes until Launchpad finds it.

   ```bash
   gpg --keyserver hkps://keyserver.ubuntu.com --send-keys FINGERPRINT
   ```

   Launchpad emails you an encrypted message. Save it as `message.txt`, run
   `gpg --decrypt message.txt` and open the link inside.
6. Sign the Ubuntu Code of Conduct, which Launchpad requires for uploads. The link
   is on your Launchpad page.
7. On your Launchpad page choose *Create a new PPA* and give it the URL name
   `snaptack`.
8. Launchpad makes the PPA's key some minutes later, or after the first upload.
   Then run this and commit `debian/ppa.sources`:

   ```bash
   packaging/ppa-source LAUNCHPAD-NAME
   ```

## Back up the signing key

```bash
gpg --export-secret-keys --armor FINGERPRINT > snaptack-signing-key.asc
```

Store that file in two places away from this computer, such as a password manager
and a USB stick, with the passphrase kept separately. Also keep the revocation
certificate `~/.gnupg/openpgp-revocs.d/FINGERPRINT.rev`. Then delete the exported
file here. Never put any of them in this repository.

Check the backup by reading it from where you stored it. It must show your
fingerprint:

```bash
gpg --show-keys snaptack-signing-key.asc
```

If you lose the key, users are not affected: add a new one on Launchpad. If
somebody else may have it, remove it on Launchpad at once.

## Every release

1. Set the version in `snaptack/__init__.py` and at the top of `debian/changelog`.
   There, describe the changes, replace `UNRELEASED` with `resolute` and set the
   date (`date -R`). Launchpad never accepts the same version twice.
2. Run `python3 -m unittest`, then commit.
3. Build the package and try it. Check that `debian/ppa.sources` exists first,
   because without it the package brings no updates.

   ```bash
   dpkg-buildpackage --build=binary --no-sign
   ```

4. Build the signed source package and upload it:

   ```bash
   packaging/build-source FINGERPRINT
   dput ppa:LAUNCHPAD-NAME/snaptack dist/source-VERSION/snaptack_VERSION_source.changes
   ```

5. Launchpad emails whether it accepted the upload, then builds it. The PPA's page
   shows when it is published, which can take an hour.
6. Push the commit, and create a GitHub release with the tag `vVERSION`, the
   `.deb` from step 3 and notes on what changed.

## Check that updates arrive

Do this once, with two versions. 0.2.0 does not know the PPA, so start with 0.2.1
or later.

1. On a clean Ubuntu 26.04, install the older version by double-clicking it.
2. Publish the newer version in the PPA.
3. Open *Software Updater*. It should offer Snaptack.
4. Install the update, restart Snaptack, and check `snaptack --version`.

Ubuntu looks for updates about once a day by itself. People who have 0.2.0 must
install one newer version by hand.
