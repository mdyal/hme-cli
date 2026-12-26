# Native login implementation plan

Goal: replace Playwright with the successfully tested native WebKit login.
Architecture: Swift AppKit helper with an ephemeral WKWebView sends selected-region cookie snapshots to Python over a private pipe. Python validates read-only access and returns refreshed cookies to the existing service, which saves to Keychain only on success. Release wheels bundle a macOS 11+ executable for the wheel architecture; source builds require Swift command-line tools.

Approved scope: native default login, Keychain persistence, remove Playwright/browser installation, README and doctor updates, packaged helper. Implement in this checkout to preserve the ongoing uncommitted work.

Constraints: no cookie logs or browser profiles; no aliases created by verification; retain five-minute timeout and cancellation; no account mutations beyond the existing explicitly invoked CLI commands.

## Tasks
1. Write subprocess-boundary tests for cookie filtering, validation retries/refreshed sessions, cancellation including during validation, deadline, malformed messages, startup failure, and cleanup. Run RED. Replace login.py with NativeLogin and a private helper process protocol; run GREEN.
2. Promote the minimal tested Swift helper, keeping standard Edit menu, automatic sign-in and nonpersistent storage; omit spike diagnostic hooks. Add a macOS architecture-specific wheel build hook, remove Playwright from dependencies, and update CLI doctor and removal of install-browser. Cover readiness and CLI changes; run suite.
3. Update README, build sdist/wheel, inspect platform tag and helper architecture/permissions, install wheel into an isolated environment, run doctor offline, typecheck Swift and run full Python checks. Request independent review and address substantive findings.

## Review focus
- Window closes or deadline expires while synchronous validation is running: no saved session.
- Invalid/oversized helper messages and raw stderr: no credentials exposed.
- Rejected cookies unchanged after transient network failure: retry validation.
- Source and wheel installations: helper available, architecture tags, macOS-only tag.
- China region: only selected-region cookie scope retained.

## Progress
Planning complete; implementation pending.

Packaging decision: local Swift compatibility libraries lack x86_64 slices, confirmed by linker output. Build arm64 and x86_64 wheels on corresponding CI hosts instead of cross-compiling a universal binary. macOS 11 deployment target retained. Intel build remains to be exercised by CI.
Task 1 complete: native subprocess tests RED (missing NativeLogin) then GREEN; 57 tests pass with CLI integration.

Task 2 complete: CLI uses NativeLogin, install-browser removed, Playwright/greenlet/pyee removed from environment and lock. Swift production helper includes editing menu and ephemeral cookie pipe; no diagnostics injected. Architecture-specific wheel and source distribution built successfully on arm64.
Review: fixed invalid CI setup-uv indentation; fixed missing success acknowledgement with failing subprocess regressions, then 60/60 tests GREEN. Parent now waits for native verified event before returning a session. No other substantive findings.
Task 3 verification in progress: final artifact rebuild, isolated wheel installation, offline doctor, helper smoke and final checks. Intel CI execution and full production sign-in outside sandbox are manual verification boundaries.

Task 3 repository verification complete: 60 tests, Ruff, mypy and Swift warnings-as-errors typecheck passed. Built sdist and arm64 wheel; inspected executable mode, macOS architecture tag, dependency metadata, sdist Swift/build hook inclusion and binary exclusion. Wheel installed in isolated environment, offline doctor passed without Swift in PATH, and installed native helper local HTML/secure-cookie smoke passed. Intel execution awaits CI; full production login awaits external Terminal validation.
Global installation unfinished: old hide-my-email-cli tool was from this checkout. uv tool uninstall removed its environment but failed to remove /Users/mdy/.local/bin/hme; uv tool install populated the new hme-cli environment but failed to create that launcher. nono why --self --path /Users/mdy/.local/bin/hme --op write returned DENIED insufficient_access, user_tools grants read only. Reported to user; finishing launcher installation requires restart with directory capability. No session or alias mutations performed.

Follow-up HTTP421 regression: production login treated setup validation 421 as fatal, unlike the prototype which kept polling on ICloudError. Added failing endpoint and service/subprocess regressions; map only POST setup /validate HTTP421 to ICloudAuthenticationError so login keeps waiting and saved-session checks request reauthentication. Other endpoint 421 behavior stays unchanged. Global and China validation cases covered; full suite 64/64, Ruff/mypy/diff checks pass. Rebuild wheel and provide external reinstall command; do not attempt global launcher changes from current nono session.
