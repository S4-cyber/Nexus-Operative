# Protect a portable Operative review before upgrading

Use a local, encrypted drive you control. The backup itself is unencrypted.
Keep it outside the extracted application, version control and shared folders.
Never upload it for support. Keep your original data and previous app intact.

1. Halt and close Operative. Wait for any workers and the app window to exit.
   Open `Recovery Operative.cmd` beside `Start Operative.cmd`.
2. Choose **1**. Confirm the source folder. Enter a new absolute folder
   such as `D:\Private\BeforeUpgrade` on a trusted drive with an existing
   parent. Type `CLOSED` only if the app is closed. Save the printed
   SHA-256 separately in a trusted location.
3. Reopen the tool. Choose **2** and give the backup folder and saved
   SHA-256. A mismatch means stop and check the original selection.
4. Choose **3** to restore into a different new folder. The tool also
   verifies the copy. Use **4** to repeat that check before opening
   the restored copy. Opening the app can legitimately change its files.

To test the new version, extract a separate copy. Create its empty
`Review data` **parent** folder, then choose the following new restore
destination inside that copy before its first launch.

```text
Review data\Operative
```

The launcher never replaces your existing installation, starts the
application, or resumes a task. If a check stops, keep the originals and
avoid using any partial folder. Review storage health and remaining space.
To roll back a rehearsal, close the test copy and return to the untouched
previous installation. Do not merge divergent histories automatically.

## Scope and limits

Operative copies the files in `Review data/Operative`. This can include
sensitive account data. Files outside the folder are excluded. Do not
back up while the app is open. The tool relies on your confirmation,
checks for SQLite sidecars and compares the source again before publishing.
Use the paper recovery report to check the halt state, orders, fills and
portfolio before considering any restart. Byte equality alone cannot
prove that the original trading state was correct or halted.

The backup retains the v1 manifest format. The separately recorded value
is the SHA-256 of the exact manifest bytes, including line endings.
Keep it unchanged. Existing backups with the original Windows line
endings remain readable. Manifest processing is limited to 4 MiB.
Verification refuses missing, unreadable or unexpected files, linked
files, ambiguous metadata and invalid SQLite databases. Empty folders
are outside the inventory. Use the same OS for recovery.

From a source checkout, `python -m nexus.recovery_bundle backup SOURCE NEW
--confirm-application-closed` returns `manifest_sha256`. Supply it with
`--expected-manifest-sha256 PIN` on `verify BACKUP`, `restore BACKUP NEW`
and `verify-restored BACKUP NEW`. The last two require
`--confirm-application-closed`. Only the source CLI retains the option of
an unpinned verify or restore for compatibility with older workflows.

Use trusted, stable local folders. The checks cannot prevent a malicious
filesystem writer, guarantee survival of a power cut, authenticate a
publisher or authorize any external action. In a command window, run
`"Recovery Operative.cmd" --check` for a disposable rehearsal with invented
data. Owner-machine upgrade and rollback review are still required.
