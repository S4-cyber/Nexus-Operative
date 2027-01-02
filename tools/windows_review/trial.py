"""Explicit, offline review of stopped paper trials in the portable edition."""
from pathlib import Path
import re
import sqlite3
import stat
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from nexus import forward_trial_review, trial_readiness

BUNDLE = "trial-reconciliation.json"


def _reject_redirect(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Redirected evidence")


def inspect_trial(package, hours, *, pin=None, now=None, compare_local_orders=False):
    data = package / "Review data" / "Operative"
    history = data / "paper_forward.sqlite3"
    bundle = None if pin is None else data / BUNDLE
    # Check the original names before the composite reviewer canonicalizes them.
    for path in (data.parent, data, history, data / "paper_forward.owner.lock",
                 data / "paper_portfolio.sqlite3", data / "order_lifecycle.sqlite3"):
        _reject_redirect(path)
    if bundle is not None:
        _reject_redirect(bundle)
    report = trial_readiness.build(history, hours=hours, now=now,
                                   compare_local_orders=compare_local_orders,
                                   reconciliation_bundle=bundle, expected_reconciliation_sha256=pin)
    review = report["review"]
    if any(item["read_only"] is not True or any(item[k] is not False for k in forward_trial_review.FLAGS)
           for item in (report, review) if item is not None):
        raise ValueError("Unexpected authority")
    if review is None:
        if pin is not None or compare_local_orders or report["status"] != "NO_RETAINED_HISTORY":
            raise ValueError("Missing evidence")
        return "No retained paper history. No session started."
    modeled, bound, unmatched = (review[key] for key in (
        "modeled_execution_events_in_window", "bundle_bound_modeled_execution_events_in_window",
        "unreconciled_modeled_execution_events_in_window"))
    if (review["reconciliation_bundle_sha256"] != pin or (pin is None and not compare_local_orders and bound != 0)
            or (compare_local_orders and (unmatched != 0 or not report["order_capacity"]["journal_present"]))
            or any(type(n) is not int or n < 0 for n in (modeled, bound, unmatched))
            or bound + unmatched != modeled):
        raise ValueError("Inconsistent evidence")
    lines = [
        f'UTC window  {review["after"]} to {review["until"]}',
        f'Observations  {review["observations_in_window"]} in window',
        f'Paper executions  {modeled} modeled, {bound} matched, {unmatched} unmatched',
        ("Compared with current local paper orders. No detached file checked." if compare_local_orders else
         "Local bundle SHA-256 matched." if pin else "No reconciliation file selected."),
        "Coverage target met  " + ("yes" if review["declared_coverage_target_met"] else "no"),
        "Incident-free target met  " + ("yes" if review["incident_free_coverage_target_met"] else "no"),
        "Emergency cut  " + report["independent_emergency_cut"]["status"],
        "Room for another window  " + ("estimated" if report["capacity_horizon"]["requested_window_fits"]
                                       else "insufficient"),
    ]
    lines.extend("Review  " + reason for reason in review["review_reasons"])
    return "\n".join(lines)


def interactive(package, *, now=None):
    print("Local paper trial review only. No trading or release approval.")
    print("Stop paper sessions and close Operative. This command cannot restart them.")
    try:
        if input("Type CLOSED to continue > ").strip() != "CLOSED":
            raise ValueError("Cancelled")
        window = input("Hours ending now (1, 24, 72 or 168) > ").strip()
        if window not in {str(n) for n in trial_readiness.HOURS}:
            raise ValueError("Invalid window")
        print("1  Review history without reconciliation")
        print("2  Check Review data/Operative/" + BUNDLE + " with a separately recorded SHA-256")
        print(f"3  Compare current local paper orders (up to {forward_trial_review.MAX_JOURNAL_SESSIONS} sessions with executions)")
        choice = input("Choose 1, 2 or 3 > ").strip()
        pin = None
        if choice == "2":
            pin = input("Recorded SHA-256 > ").strip().lower()
            if not re.fullmatch("[a-f0-9]{64}", pin):
                raise ValueError("Invalid digest")
        elif choice not in ("1", "3"):
            raise ValueError("Cancelled")
        summary = inspect_trial(package, int(window), pin=pin, now=now, compare_local_orders=choice == "3")
    except (EOFError, KeyboardInterrupt, OSError, ValueError, RuntimeError, sqlite3.Error,
            KeyError, TypeError, ArithmeticError, MemoryError):
        print("Review stopped. Check the selection, closed state, original files and recorded SHA-256.")
        return 1
    print(summary)
    print("A local match cannot verify a market source, account, broker or sustained trial.")
    return 0


def main():
    if sys.argv[1:] == ["--check"]:
        with TemporaryDirectory(prefix="Nexus paper test ") as folder:
            package = Path(folder).resolve()
            if not inspect_trial(package, 72).startswith("No retained paper history"):
                raise RuntimeError("Unexpected history")
            try:
                inspect_trial(package, 72, pin="0"*64)
            except ValueError:
                if any(package.iterdir()):
                    raise RuntimeError("Review wrote to the package") from None
            else:
                raise RuntimeError("Missing evidence accepted")
        print("Paper trial rehearsal passed. Missing bundle rejected. No data created.")
        return 0
    if len(sys.argv) != 1:
        return 2
    return interactive(ROOT.parent)


if __name__ == "__main__":
    raise SystemExit(main())
