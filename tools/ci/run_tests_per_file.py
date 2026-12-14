"""Run each tests/test_*.py in its own pytest process and summarise.

Used by the Windows CI job. One process per file sidesteps the known
single-process hang (see CLAUDE.md, "Running tests") and keeps one file's
crash from hiding every result after it. The trade-off, also in CLAUDE.md:
it cannot catch a crash that needs earlier tests to have run.

Exit status is 1 if any file failed, errored, crashed or timed out.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

TIMEOUT_S = 600

# pytest exit codes: 0 ok, 1 tests failed, 5 nothing collected (all skipped
# at module level counts as ok here).
_OK = {0, 5}


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    files = sorted((root / "tests").glob("test_*.py"))
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    bad: list[tuple[str, str]] = []
    t0 = time.monotonic()
    for f in files:
        rel = f.relative_to(root).as_posix()
        print(f"::group::{rel}", flush=True)
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", rel, "-q", "-rfE",
                 "-p", "no:cacheprovider"],
                cwd=root, env=env, timeout=TIMEOUT_S)
            code = proc.returncode
            if code not in _OK:
                why = "tests failed" if code == 1 else f"exit {code}"
                if code < 0 or code > 5:
                    why = f"crashed (exit {code})"
                bad.append((rel, why))
        except subprocess.TimeoutExpired:
            bad.append((rel, f"timed out after {TIMEOUT_S}s"))
        print("::endgroup::", flush=True)

    mins = (time.monotonic() - t0) / 60
    print(f"\n{len(files)} test files in {mins:.1f} min; {len(bad)} not clean.")
    for rel, why in bad:
        print(f"  {rel}: {why}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Tests on {sys.platform}\n\n")
            fh.write(f"{len(files)} files, {len(bad)} not clean.\n\n")
            for rel, why in bad:
                fh.write(f"- `{rel}`: {why}\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
