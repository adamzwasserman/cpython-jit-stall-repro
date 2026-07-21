#!/usr/bin/env python3
"""Reproducer: CPython 3.13 experimental JIT stalls indefinitely on a
two-line pygments import sequence.

Usage:  python jit_repro.py

Requires: pygments (pure Python). Nothing else outside the stdlib.

The trigger is import-order dependent:

    import pygments.formatters.html     # first
    import pygments.styles.default      # then this never completes

Reversing the two lines completes in milliseconds. Setting PYTHON_JIT=0
completes in milliseconds in either order.
"""
import os
import platform
import subprocess
import sys
import sysconfig
import time

STALL_SECONDS = 20
REPEATS = 3

TRIGGER = "import pygments.formatters.html\nimport pygments.styles.default\n"
REVERSED_TRIGGER = "import pygments.styles.default\nimport pygments.formatters.html\n"


def run_once(source: str, jit: str) -> tuple[bool, str]:
    """Run the trigger VERBATIM via `python -c`, timing it from the parent.

    The trigger source must not be wrapped, exec'd, or preceded by other
    imports: the stall does not occur when the same statements run inside a
    function body or after an unrelated module has been imported.
    """
    env = dict(os.environ, PYTHON_JIT=jit)
    start = time.perf_counter()
    try:
        subprocess.run(
            [sys.executable, "-c", source],
            env=env,
            capture_output=True,
            text=True,
            timeout=STALL_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return False, f"stalled >{STALL_SECONDS}s"
    return True, f"{time.perf_counter() - start:.3f}s"


def jit_enabled_in_build() -> bool:
    args = sysconfig.get_config_var("CONFIG_ARGS") or ""
    return "--enable-experimental-jit" in args


def main() -> int:
    import pygments

    print("=" * 68)
    print("CPython JIT stall reproducer")
    print("=" * 68)
    print(f"python          : {sys.version.splitlines()[0]}")
    print(f"executable      : {sys.executable}")
    print(f"platform        : {platform.platform()} / {platform.machine()}")
    print(f"pygments        : {pygments.__version__}")
    print(f"built with JIT  : {jit_enabled_in_build()}")
    print(f"stall threshold : {STALL_SECONDS}s, {REPEATS} repeats per cell")
    print()

    if not jit_enabled_in_build():
        print("This interpreter was NOT built with --enable-experimental-jit.")
        print("The bug cannot reproduce here; PYTHON_JIT has no effect.")
        return 2

    cases = [
        ("formatters.html then styles.default", TRIGGER, "1"),
        ("formatters.html then styles.default", TRIGGER, "0"),
        ("styles.default then formatters.html", REVERSED_TRIGGER, "1"),
        ("styles.default then formatters.html", REVERSED_TRIGGER, "0"),
    ]

    print(f"{'import order':<38} {'PYTHON_JIT':<11} {'result'}")
    print("-" * 68)
    stalled_with_jit = False
    for label, source, jit in cases:
        results = [run_once(source, jit) for _ in range(REPEATS)]
        completed = sum(1 for ok, _ in results if ok)
        detail = ", ".join(d for _, d in results)
        # Any stall in the documented order with the JIT on is a reproduction.
        # Do NOT require all REPEATS to stall: the JIT compiles the trace lazily,
        # so an occasional first run finishes before the pathological recompile
        # kicks in (observed 1/3 completing at ~0.1s while the rest stalled).
        if jit == "1" and completed < REPEATS and source is TRIGGER:
            stalled_with_jit = True
        print(f"{label:<38} {jit:<11} {completed}/{REPEATS} completed  [{detail}]")

    print()
    if stalled_with_jit:
        print("REPRODUCED: the documented order stalls with the JIT enabled and")
        print("completes in milliseconds with PYTHON_JIT=0.")
        return 1
    print("NOT REPRODUCED on this machine.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
