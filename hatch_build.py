"""Bundle the native login helper in platform-specific macOS wheels."""

from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class NativeBuildHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        if sys.platform != "darwin":
            raise RuntimeError(
                "hme-cli wheels must be built on macOS with Swift command-line tools."
            )
        source = Path(self.root) / "src/hme/native/Login.swift"
        output = source.with_name("hme-login")
        with tempfile.TemporaryDirectory(prefix="hme-native-") as temporary:
            root = Path(temporary)
            architecture = platform.machine()
            if architecture not in {"arm64", "x86_64"}:
                raise RuntimeError(f"Unsupported macOS architecture: {architecture}")
            try:
                binary = root / "hme-login"
                subprocess.run(
                    [
                        "xcrun",
                        "swiftc",
                        "-swift-version",
                        "5",
                        "-O",
                        "-target",
                        f"{architecture}-apple-macos11.0",
                        "-module-cache-path",
                        str(Path(self.root) / "build/native/ModuleCache"),
                        str(source),
                        "-o",
                        str(binary),
                    ],
                    check=True,
                )
                subprocess.run(
                    ["codesign", "--force", "--sign", "-", str(binary)],
                    check=True,
                    capture_output=True,
                )
                # Stage beside the destination so replacement is atomic across volumes.
                with tempfile.NamedTemporaryFile(
                    dir=output.parent, prefix=".hme-login-", delete=False
                ) as temporary_output:
                    staging = Path(temporary_output.name)
                try:
                    staging.write_bytes(binary.read_bytes())
                    staging.chmod(0o755)
                    os.replace(staging, output)
                finally:
                    staging.unlink(missing_ok=True)
            except (OSError, subprocess.CalledProcessError) as error:
                raise RuntimeError(
                    "Could not build native login. Install Apple command-line tools "
                    "with xcode-select --install."
                ) from error
        build_data["pure_python"] = False
        build_data["tag"] = f"py3-none-macosx_11_0_{architecture}"
        build_data["artifacts"].append("src/hme/native/hme-login")
