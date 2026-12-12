"""Python-version-safe process-control exception classification."""
import builtins


BASE_EXCEPTION_GROUP = getattr(builtins, 'BaseExceptionGroup', None)
COMMIT_DURABILITY_UNCERTAIN = frozenset((
    'BROKER_JOURNAL_COMMIT_DURABILITY_UNCERTAIN',
    'PAPER_PROVIDER_POST_BUDGET_COMMIT_DURABILITY_UNCERTAIN',
    'PAPER_PROVIDER_READ_BUDGET_COMMIT_DURABILITY_UNCERTAIN',
    'PAPER_READ_PACING_COMMIT_DURABILITY_UNCERTAIN',
))


def contains_process_control(error: BaseException) -> bool:
    """Return whether *error* contains an operator interrupt or process exit.

    Native exception groups are walked iteratively so adversarial or accidental
    nesting cannot replace the original process-control object with a
    ``RecursionError``.  On Python 3.10 the group type is absent and only bare
    process-control exceptions can match.
    """
    pending = [error]
    while pending:
        current = pending.pop()
        if isinstance(current, (KeyboardInterrupt, SystemExit)):
            return True
        if (BASE_EXCEPTION_GROUP is not None and
                isinstance(current, BASE_EXCEPTION_GROUP)):
            pending.extend(current.exceptions)
    return False


def preserve_process_control_after_finalization_failure(active_error,
        finalization_error: BaseException) -> bool:
    """Prepare exact context-manager propagation after finalization failure.

    Cleanup and validation failures normally replace an active ordinary error.
    An operator interrupt or process exit is different: preserve the exact
    original object and traceback by letting the interpreter re-propagate it,
    while retaining the finalization failure as its explicit cause.
    """
    if (active_error is not None and
            contains_process_control(active_error)):
        active_error.__cause__ = finalization_error
        active_error.__suppress_context__ = True
        return True
    return False


def raise_if_nonrecoverable_acknowledgement(error: BaseException) -> None:
    """Re-raise failures that cold reads must not reinterpret as lost ACKs.

    A commit durability barrier failure is materially different from an opaque
    acknowledgement loss: immediately readable SQLite pages can still be lost
    after power failure.  Only exact built-in journal diagnostics are
    recognized.
    """
    if (contains_process_control(error) or
            (type(error) is ValueError and
             str(error) in COMMIT_DURABILITY_UNCERTAIN)):
        raise error
