"""Throwaway WKWebView compatibility probe; no persistent session changes."""

from __future__ import annotations

import argparse
import json
import queue
import subprocess
import threading
import time
from pathlib import Path

from hme.icloud import ICloudAuthenticationError, ICloudClient, ICloudError
from hme.session import Region, SessionState
from hme.transport import http_client_for_session


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="Local window and cookie API test")
    parser.add_argument("--region", choices=("global", "china"), default="global")
    parser.add_argument("--diagnostics", action="store_true", help="Log redacted page diagnostics")
    parser.add_argument(
        "--safari-identity",
        action="store_true",
        help="Append Safari identity to WebKit's default user agent",
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    build_dir = root / ".venv" / "wkwebview-spike"
    build_dir.mkdir(parents=True, exist_ok=True)
    binary = build_dir / "hme-webkit-probe"
    source = Path(__file__).with_name("Login.swift")
    if not binary.exists() or source.stat().st_mtime > binary.stat().st_mtime:
        print("Compiling native WebKit probe…", flush=True)
        subprocess.run(
            [
                "swiftc",
                "-swift-version",
                "5",
                "-module-cache-path",
                str(build_dir / "ModuleCache"),
                str(source),
                "-o",
                str(binary),
            ],
            check=True,
        )

    command = [str(binary)]
    if args.smoke:
        command.append("--smoke")
    if args.region == "china":
        command.append("--china")
    if args.safari_identity:
        command.append("--safari-identity")
    if args.diagnostics:
        command.append("--diagnostics")
    print("Opening native WebKit window…", flush=True)
    if not args.smoke:
        print("Complete Apple sign-in and 2FA there. Close the window or press Ctrl+C to cancel.")
        print(
            "Cookies stay in memory; this test does not change your saved CLI session.", flush=True
        )
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    events: queue.Queue[str | None] = queue.Queue()

    def read_events() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            events.put(line)
        events.put(None)

    threading.Thread(target=read_events, daemon=True).start()
    deadline = time.monotonic() + (30 if args.smoke else 320)
    region: Region = "china" if args.region == "china" else "global"
    try:
        while time.monotonic() < deadline:
            try:
                line = events.get(timeout=1)
            except queue.Empty:
                continue
            if line is None:
                print("FAIL: native helper exited before verification.")
                return 1
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                print("FAIL: invalid helper message (contents suppressed).")
                return 1
            kind = event.get("event")
            if kind == "window_ready":
                print("Native window initialized.", flush=True)
            elif kind == "page_loaded":
                print("WebKit loaded a page.", flush=True)
            elif kind == "sign_in_opened":
                print("Opened Apple's Sign In control.", flush=True)
            elif kind == "smoke_pass":
                print("PASS: native WebKit loaded HTML and round-tripped a secure test cookie.")
                return 0
            elif kind == "cookies":
                session = SessionState(region, {"cookies": event["cookies"]})
                client = ICloudClient(http_client_for_session(session), region)
                try:
                    client.validate_session()
                    client.list_aliases()
                except ICloudAuthenticationError:
                    continue
                except ICloudError as error:
                    print(f"Read-only check: {error}", flush=True)
                    continue
                finally:
                    client.close()
                if process.poll() is not None or time.monotonic() >= deadline:
                    print("FAIL: window closed or deadline elapsed during verification.")
                    return 1
                assert process.stdin is not None
                process.stdin.write("success\n")
                process.stdin.flush()
                print("PASS: WKWebView cookies work with the existing Python iCloud client.")
                print(
                    "Session validation and read-only alias listing succeeded. No aliases created."
                )
                return 0
            elif kind in {"cancelled", "timeout", "smoke_failed", "web_process_failed"}:
                print(f"FAIL: {kind}.")
                return 1
            elif kind == "navigation_failed":
                print(f"WebKit navigation failed (code {event.get('code')}).", flush=True)
            elif kind == "diagnostics":
                print(
                    f"Page diagnostics: {json.dumps(event['summary'], sort_keys=True)}", flush=True
                )
            elif kind == "frame_diagnostics":
                print(
                    f"Frame diagnostics: {json.dumps(event['summary'], sort_keys=True)}", flush=True
                )
            elif kind in {"navigation", "navigation_response"}:
                print(f"Navigation: {json.dumps(event, sort_keys=True)}", flush=True)
            elif kind == "diagnostics_failed":
                print(f"WebKit diagnostics failed (code {event.get('code')}).", flush=True)
        print("FAIL: timed out waiting for native WebKit.")
        return 1
    except KeyboardInterrupt:
        print("Cancelled.")
        return 130
    finally:
        if process.stdin is not None:
            process.stdin.close()
        if process.poll() is None:
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        if process.stdout is not None:
            process.stdout.close()


if __name__ == "__main__":
    raise SystemExit(main())
