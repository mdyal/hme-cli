# CLI improvements

Keep Python, Playwright, HTTPX, and macOS Keychain. Retain browser sign-in;
app-specific passwords have no documented Hide My Email management flow.

1. Add regression tests for cookie expiry, security, domain filtering, and
   refreshed session export. Implement cookie-only storage compatible with
   existing saved sessions. Persist updates after successful calls; a storage
   failure after creation must not obscure the created address.
2. Test automatic browser completion, delayed authentication, timeout,
   cancellation, and browser cleanup. Poll authenticated service access every
   1.5 seconds with a five-minute deadline. Save only validated sessions.
3. Test and implement opt-in `doctor --online` using read-only alias access.
   Distinguish authentication, unavailable service, and network failures.
4. Test and implement case-insensitive `list --search` across email, label,
   and note, combined with existing status/output options.
5. Update README commands, authentication explanation, cookie storage,
   troubleshooting, and honest live-verification instructions. Run pytest,
   Ruff, mypy, and build. Run local diagnostics and, if a session exists,
   a read-only online check without printing aliases or credentials.

Review timeout/cancellation cleanup, cookie boundaries, session rotation,
post-create persistence errors, legacy session compatibility, and no matches.
Do not automatically retry create or reserve. Leave changes uncommitted for
review in the current checkout, as authorized by the existing conversation.

## Verification

- Implemented all five items; 51 tests pass, Ruff and mypy pass.
- Live read-only online diagnostics succeeded using an existing saved session.
- Corrected browser detection for Playwright's Chrome for Testing packaging.
- Review found cancellation during validation could still complete login;
  added failing regression tests, then fixed cancellation/deadline checks.
- Fresh interactive login remains unverified: browser launch failed and
  `nono why` confirmed denied write access to Chromium's Crashpad directory.
  No alias was created; no sandbox profile was modified.
