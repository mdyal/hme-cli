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

- macOS with access to the system Keychain
- Python 3.11 or later
- An Apple ID with iCloud Hide My Email available
- [`uv`](https://docs.astral.sh/uv/) or `pipx` for installation

## Install from source

```sh
git clone https://github.com/mdyal/hme-cli.git
cd hme-cli
uv tool install .
hme install-browser
hme doctor
```

`install-browser` downloads a dedicated Playwright Chromium browser after
confirmation. It never reads or reuses a Safari, Chrome, or Firefox profile.

## Sign in and use

```sh
# Opens a dedicated visible browser. Complete normal Apple sign-in and 2FA,
# then return to the terminal and press Enter.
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

# Remove only this tool's saved session.
hme logout
```

Use `hme login --region china` for accounts that use iCloud China.

## Security and failure behavior

- Apple ID passwords and two-factor codes are entered only in Apple’s visible
  sign-in page. The CLI never asks for, logs, or stores them.
- The captured authenticated browser state is stored as a single macOS Keychain
  item. The CLI fails closed if the native macOS Keychain backend is not active;
  it is not written to project files, a browser profile, or command output.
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

All automated tests use mocked HTTP, Keychain, clipboard, and browser
boundaries. No test requires an Apple account or creates an alias.

## License

[MIT](LICENSE)
