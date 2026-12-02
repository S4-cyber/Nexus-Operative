# Emergency CLI Process-Control Design

## Goal

Prevent the installed independent emergency-stop command from reporting an
apparent success when an internal boundary raises `SystemExit(0)`, while also
preventing bare or nested process-control exceptions from exposing private
failure text.

## Boundary

Two command-line boundaries require the same conservative classification:

- `nexus.emergency_cut_tool.main`, which owns the fixed emergency result.
- `portable.desktop.main(['--emergency-stop'])`, which configures and imports
  that command in source and frozen builds.

Each boundary catches `BaseException` only long enough to classify it. Ordinary
`Exception` values and exceptions containing `KeyboardInterrupt` or
`SystemExit` map to the fixed message `NEXUS_EMERGENCY_STOP_FAILED` and status
2. The launcher classifier uses only the standard library so a missing or
corrupt Nexus module cannot break its own failure handler. Unrelated
`BaseException` values, such as `GeneratorExit`, are re-raised.
The internal `activate` path remains unchanged and continues to propagate
process control after completing its existing independent latch/halt attempts.

## Evidence

A deterministic fixture injects bare `KeyboardInterrupt`, `SystemExit(0)`,
nonzero `SystemExit`, and native nested process-control groups at both CLI
boundaries. It requires status 2, the exact fixed public line, no private error
text, and propagation of unrelated `BaseException` values. The HTTP release
profile binds the fixture with an exact schema and all provider, credential,
funds, trading, desktop, network, and release authority false.

## Non-goals

This does not claim that the emergency cut completed, retry a failed cut,
reset the latch, start the desktop, access credentials, contact a provider, or
change any Portal control. It is local CLI failure reporting, not native
Windows, broker, market, sustained-trial, cloud, or release acceptance.
