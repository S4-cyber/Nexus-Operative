"""Private, offline comparison of two user-selected portable observations."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
from uuid import UUID

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nexus import encrypted_observation, paper_observation_review as review
from nexus import portable_paper_observation as portable
from nexus import sqlite_journal_guard as guard

PREFIX = "PAPER_PAIR_"
LABELS = ("USD cash", "Non-marginable buying power (USD)", "BTC total",
          "BTC available", "BTC unavailable difference")


if sys.platform == "win32":
    import ctypes

    def _check_windows_drive(path: Path) -> None:
        # Reject UNC, mapped network drives, device names and alternate streams
        # before walking any component of the path.
        if len(path.drive) != 2 or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError("Select a local drive.")
        reserved = getattr(os.path, "isreserved", lambda part: Path(part).is_reserved())
        for part in path.parts[1:]:
            if ":" in part or part.endswith((" ", ".")) or reserved(part):
                raise ValueError("Invalid filename.")


def _local(path):
    if (not path.is_absolute() or str(path).startswith(("//", "\\\\"))
            or ".." in path.parts or path.suffix.lower() != ".json"
            or any(ord(c) < 32 for c in str(path))):
        raise ValueError("Select an ordinary local JSON file.")
    if sys.platform == "win32":
        _check_windows_drive(path)
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Select files outside redirected folders.")


def compare_files(opening, closing, expected_account):
    """Expose only normalized samples and changes, excluding account IDs and paths."""
    account = str(UUID(expected_account))
    if account != expected_account.lower():
        raise ValueError("Expected canonical account UUID.")
    paths = (opening, closing)
    limits = (portable.MAX_BYTES,) * 2
    for path in paths:
        _local(path)
    guard.check_path_set(paths, PREFIX)
    pinned = guard.capture_file_fingerprints(paths, limits, PREFIX)
    observations = []
    for path, fingerprint in zip(paths, pinned):
        raw = encrypted_observation._read(path, portable.MAX_BYTES)
        if hashlib.sha256(raw).hexdigest() != fingerprint[-1]:
            raise ValueError("File changed.")
        obs = portable.loads(raw)
        if obs["account_id"] != account or not obs["observed_inventory"]["scope_supported"]:
            raise ValueError("Account or holdings outside scope.")
        observations.append(obs)
    first, last = observations
    if first["source"] != last["source"]:
        raise ValueError("Declared sources differ.")
    windows = tuple(tuple(review._instant(obs["read_timing"][key])
                          for key in ("started_at", "completed_at")) for obs in observations)
    if (windows[0][1] >= windows[1][0]
            or windows[1][1] > review._instant(str(time.time()))):
        raise ValueError("Two strictly ordered completed read windows are required.")
    changes = review._changes(first["observed_inventory"], last["observed_inventory"])
    for path in paths:
        _local(path)
    guard.require_file_fingerprints(paths, limits, pinned, PREFIX)
    return dict(source=first["source"], windows=windows, changes=changes, read_only=True,
                checks=tuple(o["checks"] for o in observations),
                open_orders=tuple(o["open_order_count"] for o in observations),
                **dict.fromkeys(review.REVIEW_AUTHORITY_FLAGS, False))


def summary(result):
    lines = ["Unverified paper observations   /   " + result["source"], ""]
    for i, title in enumerate(("Opening", "Closing")):
        start, end = result["windows"][i]
        lines.extend([f"{title}   ·   {result['open_orders'][i]} open orders   ·   {result['checks'][i]}",
                      f"{start}   to   {end}", ""])
    lines.append("Reported change   ·   closing minus opening")
    for label, key in zip(LABELS, portable.AMOUNTS):
        amount = result["changes"][key]
        lines.append(f"{label}     {amount if amount is not None else 'unknown'}")
    lines.extend(["", "Reads are sequential. Activity during or between reads may be missing.",
                  "Balances, fees, holds and spendable funds remain unverified.",
                  "No profit calculation, reconciliation or trading permission."])
    return "\n".join(lines)


def _show(root, result):
    from tkinter import ttk
    root.title("Nexus Operative   /   Paper observations")
    ttk.Label(root, text=summary(result), padding=20, justify="left").pack()
    ttk.Button(root, text="Close", command=root.destroy).pack(pady=(0, 16))
    root.deiconify()


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog
    root = tk.Tk()
    root.withdraw()
    if sys.argv[1:] == ["--check"]:
        account = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        with tempfile.TemporaryDirectory() as temp:
            paths = [Path(temp).resolve() / name for name in ("opening.json", "closing.json")]
            for i, path in enumerate(paths):
                sample = review._fixture_observation(account, str(10+i), "1", 1+2*i, 2+2*i)
                path.write_text(json.dumps(sample), encoding="utf-8")
            result = compare_files(paths[0], paths[1], account)
            if result["changes"]["cash"] != "1" or any(result[k] for k in review.REVIEW_AUTHORITY_FLAGS):
                raise ValueError("Rehearsal failed.")
            _show(root, result)
            root.update()
            root.destroy()
        print("Offline observation comparison rehearsal passed.")
        return 0
    if sys.argv[1:]:
        root.destroy()
        return 2
    expected = simpledialog.askstring("Compare paper observations",
        "Expected paper account UUID from a trusted record\nNever enter an API key or password.",
        parent=root, show="*")
    if not expected:
        root.destroy()
        return 0
    selected = []
    for label in ("opening", "closing"):
        name = filedialog.askopenfilename(parent=root, title=f"Select {label} paper observation",
                                           filetypes=[("Observation JSON", "*.json")])
        if not name:
            root.destroy()
            return 0
        selected.append(Path(name))
    try:
        result = compare_files(selected[0], selected[1], expected)
    except (OSError, ValueError, RuntimeError):
        messagebox.showerror("Cannot compare observations",
            "Check the account UUID, local JSON exports, supported holdings and read order. "
            "Use two unchanged observations with the same source and separate completed windows.",
            parent=root)
        root.destroy()
        return 1
    _show(root, result)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
