# Changelog

## [0.2.0-beta.1] - 2026-12-17

> [!WARNING]
> Hold off on new pairings. Firmware 7596 may keep the first CA through Wi-Fi
> resets and prevent official pairing. This beta can't recover a lost signing
> key or clear the purifier's CA. See [issue #2](https://github.com/walero-moon/winix-local/issues/2).

Back up your entire `/config/winix_local/<MAC>/` folder privately before updating.
If your purifier works, update HA and check telemetry without pairing again.
Use the [beta instructions](https://github.com/walero-moon/winix-local/blob/v0.2.0-beta.1/README.md)
for matching downloads. v0.1.10 remains the stable release.

- Identify the product group and firmware versions. Use the group in MQTT topics.
  Older installations default to Air01.
- Renew certificates using the original CA. HA checks its fingerprint, keeps
  the device identity and backs up the original installation.
- Keep generated signing keys and warn before pairing, as in v0.1.10.
- Serve separate registration and MQTT CA URLs and check both before setup.
  Match the TLS certificate format used in the 5510 lab.

## [0.1.10] - 2026-12-16

> [!WARNING]
> Hold off on new pairings. On firmware 7596, a Wi-Fi reset may leave a
> previously installed CA in place and official pairing may fail.
> See [issue #2](https://github.com/walero-moon/winix-local/issues/2).

- Removed **Replace an existing installation** from Home Assistant. Removing
  the HA entry leaves the saved files in place for reuse.
- HA keeps the signing key for newly generated CAs. Imported keys remain
  opt-in. Protect your backups, as keys are stored unencrypted.
- Added warnings in HA and the setup tool.

Existing users can update without pairing again. Back up the entire
`/config/winix_local/<MAC>/` folder privately. This release cannot recover a
lost signing key or reset a purifier's trust store.

## [0.1.9] - 2026-11-16

- Fix registration TLS negotiation with stock Winix firmware on newer Python
  runtimes. The listener now accepts AES256-SHA256 and AES128-SHA256 alongside
  the existing modern cipher suites.
- Keep TLS 1.2 as the minimum version and preserve OpenSSL's security level.
  Existing certificates remain usable.
- Add HTTPS registration tests for both purifier cipher suites and verify the
  same negotiation through the built HACS integration.

## [0.1.8] - 2026-11-16

- Fix the setup-file download links opening HA's dashboard instead of downloading
  the files. Links now use normal browser requests and bypass HA's page router.
- Add a regression check for both download links in the built HACS ZIP.

The setup executables are unchanged from 0.1.3.

## [0.1.7] - 2026-11-16

- Add an explicit replacement option for saved installations, with a separate
  confirmation explaining the broker and purifier setup required afterward.
- Prepare new credentials before backing up the complete old installation in a
  private, uniquely named directory. Restore the old files if the swap fails.
- Show the backup path in Configure and document replacement and manual rollback.
- Test replacement consent, backup contents and permissions, repeated backups,
  failure recovery, and the setup flow through Home Assistant.

The setup executables are unchanged from 0.1.3.

## [0.1.6] - 2026-11-16

- Make the certificate-generation screen easier to scan, with separate off/on
  explanations for saving the CA signing key and a short backup reminder.
- Replace the installation-confirmation paragraph with a settings summary and
  numbered next steps. Link to the current setup commands, which start on the
  computer's usual Wi-Fi network.
- HA-only releases reuse verified setup executables when their source and build
  inputs are unchanged. They run Linux and HA checks without rebuilding unchanged
  tools on Windows and macOS.

The setup executables are unchanged from 0.1.3. Tags 0.1.4 and 0.1.5 were not
published as releases.

## [0.1.3] - 2026-11-16

- Fix the "Unknown error occurred" message after submitting local connection
  settings. The certificate-choice menu now has the handler HA requires.
- Add a regression test that follows setup through HA's flow manager, from the
  first menu to certificate selection and confirmation.

## [0.1.2] - 2026-11-16

- HA suggests its internal hostname or IPv4 address for the registration host.
  The field stays editable and remains blank if no suitable address is available.
- Setup keeps entered values after validation errors. An overridden address is
  used in both the provisioning configuration and registration-server certificate.
- README setup instructions clarify certificate choices and broker configuration.
  Platform compatibility, manual MAC lookup and BSSID help are under Troubleshooting.
- HA runtime tests cover address suggestions, fallback behavior and overrides.
  The artifact import check also handles macOS temporary-directory aliases.

Device support and the pending real-device setup/reconnection checks are unchanged.

## [0.1.1] - 2026-11-16

- Standalone setup executables for Windows x64, macOS Intel/Apple Silicon, and
  Linux x64/ARM64. Python no longer needs to be installed on the setup computer.
- Shell and PowerShell commands download the correct executable, verify its
  release checksum, and run identification or guided provisioning.
- A read-only `identify` command replaces the Python snippet for finding the
  purifier MAC and model.
- Native executable and launcher checks gate releases alongside the existing
  wheel, protocol and HA checks. Each binary ships with bundled software notices.
- HACS is the main HA installation method in the README. The repository is public.

The binaries are unsigned by Apple/Microsoft. Device support and the pending
real-device HA setup/reconnection checks are unchanged from 0.1.0.

## [0.1.0] - 2026-11-16

First experimental release.

- Local registration and MQTT control for stock Winix firmware, without a Winix
  account or hardware modification.
- HA setup forms for generating certificates, importing a CA/signing key, or
  importing issued certificates. CA signing-key retention defaults to off.
- Broker-neutral certificate downloads and per-device topic requirements.
- Guided Wi-Fi provisioning for Windows, macOS and Linux, including MAC discovery.
- A HACS-format integration ZIP, Python wheel, source archive and SHA-256 checksums.

Local registration, certificate trust, MQTT telemetry and low/medium fan control
were physically verified on a 5510_US. The complete new HA UI setup and normal
restart/reconnection still need a real-device walkthrough. Other model entries
are catalog metadata, not a supported-device list.

The repository was private when 0.1.0 was first released.
