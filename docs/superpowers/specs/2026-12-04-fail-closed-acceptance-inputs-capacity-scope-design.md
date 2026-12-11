# Fail-closed acceptance inputs, capacity and scope design

## Problem

Four local acceptance diagnostics can currently overstate evidence:

1. The supplied Alpaca activity normalizer accepts subclasses of `list`,
   `dict`, and `str`. An equality/hash-forging key can alias a consumed schema
   field before retained evidence and its digest are derived.
2. Trial Readiness can credit general intent headroom to a retained position
   even when the runner's dedicated reducing-exit intent lane is exhausted.
3. Trial Readiness omits the one-time initialize-account and link-portfolio
   commands that the real preflight requires on a first start.
4. The POSIX emergency cut leases the data-root inode but not its immediate
   parent. The same root inode can be moved into a replacement parent, or be
   accepted beneath a peer-writable parent, while the cut reports `VERIFIED`.

## Decision

- Require exact built-in activity/order list containers, row dictionaries, and
  row-key strings at the first bounded input pass.
- For a retained position without an exact resumable exit mandate, require one
  dedicated exit intent regardless of whether the reserve is currently active.
- Validate the execution-account initialization and portfolio-reconciliation
  flags as exact booleans. Add their one-time commands to the immediate and
  total forecasts, but not to later per-cycle bounds.
- Bind the emergency root's canonical immediate-parent identity. On POSIX,
  require both root and parent to remain owned by the effective user and not
  group/world writable at every sampled cut boundary. Keep Windows ownership
  and ACL acceptance separate.

## Safety and scope

These changes reject or downgrade ambiguous local evidence; they perform no
provider I/O, retry, credential or account access, order submission, balance or
funds operation. They add no Portal button or modifiable parameter, so the
seven beginner-friendly tabs and black/bright-purple bottom-right hover help
remain unchanged. Engagement stays OFF by default. Broker/account,
genuine-market, Windows ACL/installer, cloud, live, profitability and release
authority all remain false.

Immediate-parent sampling is not a full ancestor-chain, administrator, ACL or
physical-durability proof. Trial forecasts remain conservative local estimates,
not reservations or sustained-market acceptance.

## Verification

Add adversarial regressions first and observe them fail on the current code.
Then apply the minimal boundary corrections, run focused reconciliation/trial/
emergency tests, independent review, the complete suite, release profiles,
saved-evidence verification, packaging and CI/browser/security inventories.
