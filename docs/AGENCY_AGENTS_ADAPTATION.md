# agency-agents adaptation (review-only)

## Attribution and pinned review

This proposal adapts coordination concepts from
[msitarzewski/agency-agents](https://github.com/msitarzewski/agency-agents),
MIT licensed, at pinned commit
[`8ae6164602c95ca78828b148b9052460ee426885`](https://github.com/msitarzewski/agency-agents/commit/8ae6164602c95ca78828b148b9052460ee426885).
The upstream prompts and playbooks are untrusted design references, not runtime
instructions, verified agents, or a brokerage subsystem.

## Deliberately adopted concepts

- Exact sender, receiver, objective, constraints, criterion IDs and source refs.
- A hard ceiling of three attempts, with attempt two and three bound to a verified
  prior-attempt SHA-256.
- Criterion-specific evidence receipts bound to an exact handoff digest, source
  commit, artifact reference and digest, and verifier identity. The caller must
  supply independently controlled attestations for those complete tuples.
- A reviewer identity distinct from both handoff roles.
- Deterministic escalation after the third failed, lineage-verified attempt.

## Closed draft #116 defects addressed

The former draft advanced when it merely received enough strings, trusted a
directly constructed handoff without revalidation, accepted retry numbers without
durable lineage, and had no independent reviewer identity. This revision:

1. never accepts count-only evidence;
2. requires one exact receipt per criterion with no duplicates;
3. matches every receipt to a complete verifier attestation covering the handoff
   digest, criterion, expected source SHA, artifact ref/digest and verifier;
4. revalidates every handoff at review and digest time; and
5. reconstructs the complete ordered 1→2→3 chain, rehashes each immutable
   handoff, requires the same task and exact predecessor digest, and requires an
   independently reviewed `FAIL` for every predecessor before retry/escalation.

`ADVANCE` means eligible for another non-privileged review stage only. Attestation
inventories, failed-attempt records and reviewer identities must be supplied by
an authenticated, independently controlled caller; the library cannot establish
their truth or durability. The caller must resolve sender, receiver and QA to
case-sensitive canonical IDs in one authenticated identity namespace; aliases
must be collapsed before calling the library. The current verdict—including a
`FAIL` that permits retry or escalation—is authenticated QA input, not an agent
self-assertion. Agent
messages, role strings, evidence receipts and verdicts never authorize actions.

## Isolation and safety boundary

`nexus/agent_handoff.py` is an unused local library. It is not imported by the
Portal, Scout, Council, Operator, broker transport, emergency halt, credential,
funding, wallet, email, cloud or order paths. It performs no I/O; its explicit
action-authority function returns false for every valid action label and rejects
malformed input.

Do not connect it to a privileged path without a separate threat model, durable
journal design, authenticated verifier integration, prompt-injection review,
secret scan, exact-head regression and owner approval. Existing OFF-by-default
engagement, limits, account checks, reducing exits, independent emergency halt,
paper/live separation and all nine release stages remain authoritative.

This isolated adaptation does not change the roadmap percentage, accept a stage,
or establish broker-paper, genuine-market, native-Windows, cloud, live, funds or
release authority.
