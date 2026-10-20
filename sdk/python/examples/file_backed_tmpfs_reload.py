# Copyright (c) 2026 Ant Group Corporation.
# SPDX-License-Identifier: Apache-2.0

"""Validate managed file-backed tmpfs rollback on a compatible runsc node.

Requires sandboxd's fileBackedTmpfsMounts support, a complete compatible gVisor
bundle, and live/checkpoint directories on the same reflink-capable filesystem.
The Execd Unix socket is an internal integration interface, not a public SDK API.
"""

import json
import os
import shlex

from akernel_sdk import Sandbox


def main() -> None:
    socket = shlex.quote(
        os.environ.get("AKERNEL_TEST_CHECKPOINT_SOCKET", "/run/akernel/execd.sock")
    )
    with Sandbox(
        image=os.environ.get("AKERNEL_TEST_IMAGE"),
        runtime="runsc",
        cpu=2000,
        memory=2048,
        storage_mb=1024,
        failover=True,
        extra_config={
            "fileBackedTmpfsMounts": [{"target": "/var/lib/managed-work", "sizeMB": 64}]
        },
    ) as sandbox:

        def run(command: str, timeout: int = 60) -> str:
            result = sandbox.commands.run(command, timeout=timeout)
            if result.exit_code != 0:
                raise RuntimeError(result.stderr or result.stdout)
            return result.stdout.strip()

        run(
            "command -v curl >/dev/null || (apt-get update && "
            "DEBIAN_FRONTEND=noninteractive apt-get install -y "
            "--no-install-recommends curl)",
            timeout=300,
        )
        run(
            "printf before > /var/lib/managed-work/marker && "
            "ln /var/lib/managed-work/marker /var/lib/managed-work/alias && "
            "printf root-before > /root-marker"
        )
        response = run(
            "curl --fail-with-body --silent --show-error "
            f"--unix-socket {socket} --header 'Content-Type: application/json' "
            "--data '{\"timeoutSeconds\":120}' http://localhost/checkpoint",
            timeout=150,
        )
        if json.loads(response) != {"status": "completed"}:
            raise RuntimeError("checkpoint was not acknowledged as completed")
        identity = sandbox.id
        for iteration in range(2):
            run(
                f"printf after-{iteration} > /var/lib/managed-work/marker && "
                "printf root-after > /root-marker"
            )
            if not sandbox.reload() or sandbox.id != identity:
                raise RuntimeError("reload did not preserve the logical sandbox")
            if run("cat /var/lib/managed-work/marker") != "before":
                raise RuntimeError("managed tmpfs contents were not rolled back")
            if run("cat /root-marker") != "root-before":
                raise RuntimeError("root contents were not rolled back")
            run("test /var/lib/managed-work/marker -ef /var/lib/managed-work/alias")
        print("Managed tmpfs and root rolled back twice; hardlink identity preserved.")


if __name__ == "__main__":
    main()
