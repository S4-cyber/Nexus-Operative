"""Operator-initiated offline maintenance for an extracted Windows review."""
import os
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

APP = "Operative"
DATA_FOLDER = "Operative"
SCOPE = "Copies the entire portable Operative data folder, including private records."


def make_backup(package, source, destination):
    from nexus.recovery_bundle import backup

    return backup(source, destination, application_closed=True)["manifest_sha256"]


def verify(backup, pin):
    from nexus.recovery_bundle import verify as verify_bundle

    verify_bundle(backup, expected_manifest_sha256=pin)


def check_copy(backup, directory, pin, *, create):
    from nexus.recovery_bundle import restore, verify_restored_state

    if create:
        restore(backup, directory, application_closed=True, expected_manifest_sha256=pin)
    verify_restored_state(backup, directory, application_closed=True, expected_manifest_sha256=pin)


def seed_fixture(data):
    from nexus.durable_orders import DurableOrderGateway

    data.mkdir(parents=True)
    orders = DurableOrderGateway(data / "order_lifecycle.sqlite3")
    orders.submit("offline-example", "BTC-USD", "BUY", 25)
    orders.simulate_event("offline-example", "fill", 1, "FILL", "10", ".01")
    orders.emergency_halt()


def check_fixture(data):
    from nexus.durable_orders import DurableOrderGateway

    report = DurableOrderGateway(data / "order_lifecycle.sqlite3").recovery_report()
    if report["halted"] is not True or len(report["orders"]) != 1:
        raise ValueError("Paper journal or halt missing")


def _folder(prompt):
    value = input(prompt).strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    path = Path(value)
    if (not path.is_absolute() or value.startswith(("//", "\\\\")) or ".." in path.parts
            or len(path.parts) < 2 or not path.parent.is_dir()):
        raise ValueError("Use an absolute local folder with an existing parent")
    return path


def _closed():
    if input("After closing the application, type CLOSED to proceed > ") != "CLOSED":
        raise ValueError("Operation cancelled")


def interactive(package):
    print(f"Nexus {APP} offline recovery")
    print(SCOPE)
    print("Use a trusted encrypted local drive. The backup itself is not encrypted.")
    print("Halt and close the app first. No existing data will be replaced or started.")
    print("1  Back up this copy of Nexus")
    print("2  Verify an existing backup")
    print("3  Restore into a new folder and verify it")
    print("4  Check a restored folder before first use")
    choice = input("Choose 1 to 4 > ")
    if choice == "1":
        source = package / "Review data" / DATA_FOLDER
        print(f"Source folder  {source}")
        target = _folder("New backup folder > ")
        _closed()
        pin = make_backup(package, source, target)
        print("Backup verified. Save this SHA-256 separately from the backup.")
        print(pin)
    elif choice in ("2", "3", "4"):
        backup = _folder("Existing backup folder > ")
        pin = input("Previously recorded SHA-256 > ").strip()
        if not re.fullmatch("[0-9a-f]{64}", pin):
            raise ValueError("Expected the separately recorded SHA-256")
        if choice == "2":
            verify(backup, pin)
            print("Backup matches the recorded SHA-256.")
        else:
            restored = _folder("New restore folder > " if choice == "3" else "Restored folder > ")
            _closed()
            check_copy(backup, restored, pin, create=choice == "3")
            print("Restored files verified. Nothing was launched or resumed.")
    else:
        raise ValueError("Operation cancelled")
    return pin


def rehearse():
    """Use a new disposable layout even if an actual user profile exists."""
    with TemporaryDirectory(prefix="Nexus test ") as temporary:
        package = Path(temporary).resolve()
        data = package / "Review data" / DATA_FOLDER
        backup, restored = package / "Closed copy", package / "Test restore"
        (package / "REVISIONS.txt").write_text(f"Nexus-{APP}   " + "a"*40 + "\n", encoding="ascii")
        seed_fixture(data)
        pin = make_backup(package, data, backup)
        verify(backup, pin)
        wrong = ("0" if pin[0] != "0" else "1") + pin[1:]
        try:
            check_copy(backup, restored, wrong, create=True)
        except ValueError:
            if os.path.lexists(restored):
                raise ValueError("Unverified restore created a folder") from None
        else:
            raise ValueError("Unexpected backup accepted")
        check_copy(backup, restored, pin, create=True)
        check_fixture(restored)
        verify(backup, pin)
    print(f"Recovery rehearsal passed for {APP}. Wrong selection rejected. Halt preserved.")


def main():
    if sys.argv[1:] == ["--check"]:
        rehearse()
        return 0
    if len(sys.argv) != 1:
        return 2
    try:
        interactive(ROOT.parent)
    except (EOFError, KeyboardInterrupt, OSError, ValueError, sqlite3.Error, RuntimeError):
        print("Recovery stopped. Keep the original. Check the folder, closed state, "
              "recorded SHA-256 and available space. Do not use an unverified copy.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
