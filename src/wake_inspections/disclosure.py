"""Disclosure rules D1-D4 as pure functions (CONTRACTS section 13).

D1 floor: a cell is released only when at least ``floor`` distinct facilities contribute; none is
``no_records`` and 1 to floor-1 is ``suppressed``.
D2 complement: if exactly one child of a released total is suppressed, the smallest released sibling
is suppressed too; a total below the floor suppresses itself and every child.
D3 differencing (research cells only): a change from the latest published value that is attributable
to fewer than ``floor`` facilities holds the previous value and its vintage.
D4 consistency: a value suppressed in one view stays suppressed wherever the same cohort is shown.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

FLOOR = 10


def floor_status(distinct_facilities: int, floor: int = FLOOR) -> str:
    """D1 for one cell."""
    if distinct_facilities <= 0:
        return "no_records"
    return "suppressed" if distinct_facilities < floor else "released"


def complement(total_facilities: int, children: Mapping[str, int], floor: int = FLOOR) -> tuple[str, dict[str, str]]:
    """D2 for a total and its children, given each one's distinct-facility count.

    Returns the total's status and each child's status (``released``, ``suppressed`` or ``no_records``).
    """
    if total_facilities < floor:
        return "suppressed", {name: "suppressed" for name in children}
    statuses = {name: floor_status(count, floor) for name, count in children.items()}
    if sum(status == "suppressed" for status in statuses.values()) == 1:
        released = sorted((count, name) for name, count in children.items() if statuses[name] == "released")
        if released:
            statuses[released[0][1]] = "suppressed"
    return "released", statuses


def changed_contributors(before: Mapping[str, float], after: Mapping[str, float]) -> int:
    """Facilities whose contribution to a cell differs between two publications (added, removed or changed)."""
    return sum(1 for facility in set(before) | set(after) if before.get(facility) != after.get(facility))


def delta_allowed(cell_kind: str, changed: int, floor: int = FLOOR) -> bool:
    """D3: descriptive cells always move; a research cell moves only if no change or a change by >= floor facilities."""
    return cell_kind != "research" or changed == 0 or changed >= floor


def consistent(statuses: Iterable[tuple[str, str]]) -> dict[str, str]:
    """D4: given (cohort_key, status) pairs, a cohort suppressed anywhere is suppressed everywhere."""
    result: dict[str, str] = {}
    for cohort, status in statuses:
        if result.get(cohort) != "suppressed" and (status == "suppressed" or cohort not in result):
            result[cohort] = status
    return result
