# CPython experimental-JIT stall on a two-line pygments import

A CPython built with `--enable-experimental-jit` stalls indefinitely (observed
>7 minutes, 100% CPU) on this import sequence:

```python
import pygments.formatters.html
import pygments.styles.default
```

Reversing the two lines completes in ~47 ms. Setting `PYTHON_JIT=0` completes in
~20 ms in either order. Nothing else changes.

## Reproduce

```bash
python jit_repro.py    # exit 1 = reproduced, 0 = not, 2 = not a JIT build
```

The script needs `pygments` and the stdlib. It reports the interpreter,
platform, pygments version, and whether the build has `--enable-experimental-jit`;
it refuses to run on a non-JIT build rather than reporting a misleading pass.

The CI workflow builds CPython from source (the JIT is off in stock builds) and
runs the script on `v3.13.6` and `main`, on both linux-x86_64 and macos-arm64.

## Must run verbatim

The stall does **not** occur if the two imports run inside a function, via
`exec()`, or after unrelated modules have been imported. They must be top-level
statements in a fresh interpreter. An earlier version of this harness wrapped
them and reported a false negative.

## Observed locally

```
python   : 3.13.6 (main, Aug  9 2025) [Clang 18.1.8]
platform : macOS-15.3.2-arm64 / arm64
pygments : 2.20.0

import order                           PYTHON_JIT  result
formatters.html then styles.default    1           0/3 completed  [stalled >20s x3]
formatters.html then styles.default    0           3/3 completed  [0.058s, 0.047s, 0.043s]
styles.default then formatters.html    1           3/3 completed  [0.047s, 0.048s, 0.056s]
styles.default then formatters.html    0           3/3 completed  [0.047s, 0.049s, 0.052s]
```

Row 3 is the control: same JIT, same modules, reversed order, 47 ms. So this is
not "pygments is slow" and not "this machine is slow."

## Profile of a stalled process

`sample(1)` on a stalled interpreter, 4279 samples over 5 s — 2692 of them
inside the JIT compiler, not inside executed code:

```
_PyEval_EvalFrameDefault
 └ 2692  _PyOptimizer_Optimize
   └ 2577  uop_optimize
     └ 2542  make_executor_from_uops
       ├ 1167 _PyJIT_Compile → sys_icache_invalidate   (1164)
       ├  724 _PyJIT_Compile → emit__START_EXECUTOR …
       ├  379 _PyJIT_Compile → __mprotect
       └  248 _PyJIT_Compile → mmap
```

The Python-level frame underneath is `StyleMeta.__new__` (`pygments/style.py:96`),
a triple-nested loop over exactly 80 token types — far too small to explain
minutes of CPU on its own, and it completes in milliseconds with the JIT off.

Attributing the stall to repeated trace compilation is an inference from this
one profile; it has not been confirmed against CPython's source.

## Impact that surfaced it

`pytest --version` — no tests collected, no conftest — took **6 min 54 s**
(195 s user + 214 s system) on an affected interpreter, via `pytest-bdd` →
`mako.exceptions` → pygments. With `PYTHON_JIT=0`: **0.56 s**.
