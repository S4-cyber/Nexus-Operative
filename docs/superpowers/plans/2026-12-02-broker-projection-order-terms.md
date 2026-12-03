# Broker Projection Order-Term Consistency Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent contradictory normalized order terms or individual limit-violating executions from passing disconnected fee projection consistency.

**Architecture:** Tighten the existing pure record boundary, then reject each linked execution before it enters projected balances. Keep malformed snapshot terms as fixed exceptions and cross-record contradictions as non-authoritative review reasons.

**Tech Stack:** Python 3.10+, `Decimal`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-broker-projection-order-terms-design.md`

## Global Constraints

- No external IO or authority.
- Require normalized `requested_quantity` and `limit_price` for direct fee
  projection while preserving the legacy REST replay compatibility path.
- Never admit a limit-violating execution into balances, notional, or fee coverage.
- Preserve all existing OFF-by-default permissions and release gates.
- Keep version below 1.0; no accepted stage follows from tests.

## Review Focus

- Buy and sell comparisons must use the correct inequality.
- Equal-to-limit executions remain valid.
- Canceled or pending-cancel snapshots may retain a partial fill.
- Exact requested quantity cannot remain `partially_filled`.
- Missing terms cannot produce a locally consistent report.

---

### Task 1: Enforce normalized order terms and per-execution limits

**Files:**
- Modify: `nexus/broker_fee_projection.py`
- Test: `tests/test_broker_fee_projection.py`

**Interfaces:**
- Consumes: normalized order dictionaries from `alpaca_paper_contract.normalize`.
- Produces: `order_record(raw, *, require_terms=False)`, strict direct
  projection admission with `require_terms=True`, and the review reason
  `EXECUTION_LIMIT_PRICE_DISAGREEMENT` from `_project(...)`.

- [ ] **Step 1: Write failing tests**

Add parameterized cases for missing terms, cumulative overfill, `filled` below
request, `partially_filled` at request, buy/sell average beyond limit, and one
buy/sell execution beyond limit offset by another execution to keep the order
average compliant. Assert malformed snapshots raise fixed projection/order
diagnostics and per-execution violations set `input_consistency_ok=False`, do
not admit the violating execution, and include
`EXECUTION_LIMIT_PRICE_DISAGREEMENT`.

- [ ] **Step 2: Run focused tests and observe RED**

Run: `python -m pytest -q tests/test_broker_fee_projection.py -k 'terms or status or limit or overfill'`

- [ ] **Step 3: Implement the minimum boundary checks**

Require and normalize both terms when `order_record(..., require_terms=True)`;
apply the existing paper contract's quantity/status and average/limit rules in
that strict mode. Keep the default legacy mode replay-readable. Direct
`_project` calls strict mode, then compares each execution price to its linked
order limit before admission and continues after recording the fixed reason on
violation.

- [ ] **Step 4: Verify focused and adjacent suites**

Run `tests/test_broker_fee_projection.py`, `tests/test_broker_cash_path.py`,
`tests/test_broker_balance_review.py`, `tests/test_retained_balance_review.py`,
and projection timestamp tests.

- [ ] **Step 5: Commit**

Commit production and tests as one reviewed behavioral increment.

### Task 2: Bind evidence, version, and durable roadmap

**Files:**
- Modify the mandatory release-trial fixture/schema and saved evidence only if
  needed to make the new checks explicit.
- Synchronize `pyproject.toml`, app/status, installer, `ROADMAP.md`,
  `LAUNCH_DRIVE.md`, `VERSIONING.md`, and `AGENTS.md` to `0.340.445`.

**Interfaces:**
- Consumes: Task 1's strict projection behavior.
- Produces: source-fingerprinted 16-profile offline evidence with every external authority false.

- [ ] **Step 1: Add an exact mandatory boolean treatment for the new projection boundary.**
- [ ] **Step 2: Demonstrate schema/treatment tests RED, then implement the minimum fixture/evidence change.**
- [ ] **Step 3: Regenerate all 16 profiles to a fresh path and independently revalidate them.**
- [ ] **Step 4: Synchronize version and generated roadmap without changing the 38% / 0-of-9 baseline.**
- [ ] **Step 5: Run affected, version, roadmap, packaging, secret, and complete split regression checks; commit.**
