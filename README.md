# hme-cli

A macOS command-line client for creating and listing iCloud Hide My Email
aliases. It is built for personal use and automation: `create` writes only the
new address to standard output, so it composes cleanly with shell scripts.

> [!WARNING]
> This project is not affiliated with or endorsed by Apple. It uses an
> undocumented iCloud web-service flow that Apple may change or remove at any
> time. Use it only with an account you control, and expect to sign in again
> after iCloud invalidates a session.

## Requirements

- macOS 11 or later with access to the system Keychain
- Python 3.11 or later
- An Apple ID with iCloud Hide My Email available
- [`uv`](https://docs.astral.sh/uv/) or `pipx` for installation
- For source installs: Apple command-line tools (`xcode-select --install`)

## Install from source

```sh
git clone https://github.com/mdyal/hme-cli.git
cd hme-cli
uv tool install .
hme doctor
```

Source installation compiles a small native login helper using Swift. Built
macOS wheels include a helper for their architecture (Apple Silicon or Intel).
Installing a wheel does not require Swift or Apple command-line tools. No browser download
is needed. The helper uses the system WebKit with a temporary browser session
and never reads or reuses your Safari, Chrome, or Firefox profile.

If upgrading an existing source install, run `uv tool install --force .` from
this checkout to replace the installed CLI.

## Sign in and use

```sh
# Opens a native WebKit window. Complete normal Apple sign-in and 2FA.
# Login finishes automatically once Hide My Email access is verified.
hme login

# Create one alias. The label is prompted for if it is omitted.
hme create --label "Example service" --note "Signup"

# Use the new alias in another command.
alias=$(hme create --label "Another service")

# Opt into JSON or clipboard output.
hme create --label "Example service" --json
hme create --label "Example service" --copy

# Inspect aliases.
hme list
hme list --pretty
hme list --active --json
hme list --search "example" --pretty

# Check local prerequisites, or verify the saved session with iCloud.
hme doctor
hme doctor --online

# Remove only this tool's saved session.
hme logout
```

Use `hme login --region china` for accounts that use iCloud China.
Login waits for up to five minutes; close the native window or press Ctrl+C
to cancel. A request already in progress can take additional time to finish.
The existing saved session is replaced only after successful verification.
The temporary WebKit session is discarded when the window closes. For the
Apple "Trust this browser?" prompt, choosing "Don’t Trust" is sufficient;
this tool does not preserve a browser profile between logins.

Search is a case-insensitive substring match across the address, label, and
note. It combines with `--active`, `--inactive`, `--json`, and `--pretty`.

## Why browser sign-in?

Apple documents [app-specific passwords](https://support.apple.com/en-us/102654)
for third-party access to iCloud Mail, Calendar, and Contacts. There is no
documented app-specific-password flow for creating or managing Hide My Email
aliases. This CLI instead uses an authenticated iCloud web session.

The native WebKit window is used only for sign-in. Normal list and
create commands make HTTP requests using the saved cookies and do not launch
a browser. Apple Account passwords and two-factor codes stay in Apple's
sign-in page; the CLI does not collect them.

## Diagnostics and troubleshooting

`hme doctor` checks local prerequisites without contacting iCloud. An
available Keychain session means saved data exists, not that Apple accepts it.
Native login readiness means the packaged helper exists and is executable; it
does not open a window or prove that the current environment permits WebKit to
run.

`hme doctor --online` validates the saved session and reads the alias list
without displaying any aliases or creating an address. Successful checks
also save refreshed session cookies.

- **Native login missing:** reinstall the CLI. Source builds require Apple
  command-line tools; built wheels already contain the helper. An existing
  valid session can still be used without the helper.
- **Blank sign-in window:** the prototype worked in a normal Terminal session
  but remained blank inside the development sandbox. Try `hme login` directly
  in Terminal outside that sandbox. The exact restriction was not identified;
  helper readiness does not diagnose rendering or sandbox compatibility.
- **Saved session rejected:** run `hme login` to authenticate again.
- **Hide My Email service unavailable:** check that Hide My Email is available
  for the signed-in account. Apple's undocumented service may also have changed.
- **Could not contact iCloud:** check connectivity and try a read-only command
  again. Do not automatically retry an uncertain create operation.
- **Refreshed cookies could not be saved:** a completed operation still returns
  its result, with a warning on standard error. Keep the returned address;
  do not repeat creation. Restore Keychain access and sign in again if needed.

Exit codes: `0` success, `1` iCloud/service error, `2` local prerequisite or
browser login error, `3` network failure, `4` missing/invalid/rejected session,
and `5` an uncertain create outcome. Ctrl+C uses the CLI's cancellation exit.

## Security and failure behavior

- Apple ID passwords and two-factor codes are entered only in Apple’s visible
  sign-in page. The CLI never asks for, logs, or stores them.
- During sign-in, the helper captures cookies for the selected iCloud region
  and passes them through a private pipe to the local Python process. The
  Python client sends them to Apple to validate the session and read the alias
  list. Cookie values are never printed or written to project files.
- After successful validation, cookies are retained as a single macOS Keychain
  item. The CLI fails closed if the native macOS Keychain backend is not active;
  it is not written to project files, a browser profile, or command output.
- Cookie expiry, secure transport, HttpOnly metadata, and host/domain scope are
  preserved. Refreshed cookies are saved after successful operations. Existing
  browser-state sessions remain readable and become cookie-only on the next
  successful operation; browser local storage is not retained in new saves.
- `hme create` generates and reserves exactly one alias. It never retries a
  timed-out create request: iCloud may have completed it, so the command exits
  with code `5` and asks you to inspect `hme list`.
- Reauthentication failures exit with code `4`; network failures exit with
  code `3`; other iCloud errors exit with code `1`.
- This initial release intentionally excludes browser autofill, aliases’
  deactivate/reactivate/delete operations, forwarding-address changes, iOS
  bridges, and Shortcuts.

## Development

```sh
uv sync --all-groups
.venv/bin/pytest -q
.venv/bin/ruff check .
.venv/bin/mypy src
.venv/bin/python -m build
```

Automated tests use mocked HTTP, Keychain, and clipboard boundaries, plus
local subprocess fixtures for the native helper protocol. No test requires an Apple account or creates an alias.

Wheel builds compile a helper for the build machine’s architecture and tag the
result for macOS 11+ arm64 or x86_64. CI builds on both Mac architectures. The source distribution contains Swift source rather
than a prebuilt executable. These helpers use ad-hoc code signing, not Developer
ID signing or notarization. After changing `src/hme/native/Login.swift`, run
`uv sync --reinstall-package hme-cli` to rebuild the development helper.

For a manual integration check, run `hme login` followed by
`hme doctor --online`. This verifies real Apple authentication and read-only
Hide My Email access; passing mocked tests does not establish either. Test
`hme create` separately only when you intend to create an address.

## License

[MIT](LICENSE)
