# Native WebKit compatibility spike

Experimental standalone probe, separate from `hme login`. Requires macOS,
Swift command-line tools, and the project's Python environment. Uses only
AppKit, WebKit, Foundation, and the existing Python HTTP client. It does not
import Playwright or download a browser.

Run the local window/rendering/cookie API smoke test:

```sh
uv run python experiments/wkwebview-login/run.py --smoke
```

Run the real iCloud compatibility check:

```sh
uv run python experiments/wkwebview-login/run.py
# Or: append --region china
```

Complete Apple sign-in and 2FA in the native window. The probe reads cookies
from an isolated, nonpersistent WebKit data store and checks them with the
existing Python session-validation and alias-list requests. No alias is
created, no aliases or credentials are printed, and no Keychain item is read
or replaced. Cookies travel only over the helper's private stdout pipe and
remain in memory. Always use the Python runner, never run the helper directly
or redirect its stdout to a file.

The probe waits for the landing page's English `Sign In` control and activates
it automatically. Other locales may require manual navigation. Optional
`--diagnostics` records frame readiness, element counts, hostnames, and HTTP
statuses without field values, request bodies, or cookie values.
`--safari-identity` appends the installed Safari version to the WebKit user
agent for a controlled comparison; it is off by default.

The window provides standard Edit-menu shortcuts for undo, redo, cut, copy,
paste, and select all, including Command-V for pasting into sign-in fields.

The binary and Swift module cache are built under the ignored `.venv/`
directory. Closing the window or pressing Ctrl+C cancels the test. A passing
local smoke test does not establish real Apple sign-in compatibility.

This is a throwaway compatibility spike, not a replacement login backend.

## Results: 2026-11-05

- Swift compilation and warnings-as-errors type checking passed.
- The local HTML-load and secure-cookie round-trip smoke test passed.
- iCloud's public landing page loaded. Automatically activating its `Sign In`
  control opened an `idmsa.apple.com` iframe with HTTP 200. The frame's DOM
  contained input controls, but the window appeared blank to the user.
- Appending Safari's identity did not resolve the blank frame. A clean run
  without diagnostic JavaScript hooks also remained blank.
- The user subsequently reported successful authentication when running the
  probe directly from Terminal outside the sandbox. This establishes a working
  native sign-in path in that environment; the earlier sandboxed runs remained
  blank. The final read-only validation result was not independently observed.
  No alias was created and the existing Keychain session was not changed.

The environment emitted sandbox-extension permission warnings. `nono why`
reported the concrete probe/font paths and authentication/telemetry hosts
as allowed. Nono sandbox unconfirmed; this permission failure needs a
non-sandbox diagnosis. The warnings do not establish the cause of the blank
authentication frame. No permissions or sandbox profiles were changed.

Playwright remains the existing login backend. The successful external test
supports continuing the native experiment; production integration and
verification of the final read-only validation are still outstanding.
