"""Harmless subprocess fixture for testing RunManager real pipe/gate/tree-cleanup paths."""

from __future__ import annotations

import os
import subprocess
import sys
import time

AGENT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from core.audit import AuditLog  # noqa: E402
from core.notify import Notifier  # noqa: E402


def main() -> int:
    runs_dir = os.environ["HUSH_TEST_RUNS_DIR"]
    run_id = os.environ.get("HUSH_TEST_RUN_ID", "20261208-210000")
    run_dir = os.path.join(runs_dir, run_id)
    os.makedirs(run_dir, exist_ok=True)

    audit = AuditLog(run_dir, run_id, mode="demo", genesis_seed="panel-fixture-seed")
    audit.log("run_start", idea="panel subprocess fixture")

    notifier = Notifier(
        topic=None,
        audit=audit,
        prompt_timeout_seconds=12.0,
        pyautogui=False,
    )
    reply = notifier.ask_human("Fixture approval required?")
    print(f"UNBLOCKED:{reply}", flush=True)

    # Spawn a sleeping grandchild in its own process group so stop() must clean
    # up the descendant tree explicitly rather than relying on console-group broadcast.
    gc_kwargs: dict[str, object] = {}
    if sys.platform == "win32":
        gc_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        gc_kwargs["start_new_session"] = True
    grandchild = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(20)"],
        **gc_kwargs,  # type: ignore[arg-type]
    )

    pid_path = os.path.join(run_dir, "grandchild.pid")
    tmp_path = pid_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(str(grandchild.pid))
    os.replace(tmp_path, pid_path)
    print(f"GRANDCHILD_PID:{grandchild.pid}", flush=True)

    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        time.sleep(0.1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
