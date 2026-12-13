"""Quality policy for stages using the zero-budget project."""
from production_budget import CREATIVE, STRUCTURED, STRUCTURED_TASKS, charge, zero_mode


def enabled():
    return zero_mode()


def routes(task, primary, backups):
    if not enabled():
        return [primary, *(backups or [])]
    # Unknown tasks are creative by default. No smaller model has earned creative parity.
    return [STRUCTURED if task in STRUCTURED_TASKS else CREATIVE]


def reserve(model, tokens=None):
    if enabled():
        charge(model, tokens)
