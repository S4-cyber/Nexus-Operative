"""Exact local ordering checks for retained broker evidence."""
from decimal import Decimal

from nexus.alpaca_paper_contract import timestamp_order_ns

NANOSECONDS_PER_SECOND = 1_000_000_000


def terminal_snapshot_precedes_submission(request):
    """Return true only for timed terminal evidence strictly before admission.

    A missing legacy admission marker remains readable but earns no timing
    claim. Timestamp spelling is retained elsewhere; this function only uses
    the contract's exact RFC3339 nanosecond order value.
    """
    marker = request.get('submission_admission')
    snapshot = request.get('snapshot')
    if (marker is None or type(snapshot) is not dict or
            snapshot.get('terminal') is not True):
        return False
    admitted = Decimal(str(marker['evaluated_at']))
    numerator, denominator = admitted.as_integer_ratio()
    return (timestamp_order_ns(snapshot['updated_at']) * denominator <
        numerator * NANOSECONDS_PER_SECOND)

