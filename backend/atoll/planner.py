"""Works out what a changed decision affects, and the best order to fix it in. Plain code: no database and no model.

An edge (a, b, confirmed) says that a relies on b. docs/plans/step-3.md has the exact definitions.
"""

from collections import deque
from dataclasses import dataclass

EXACT = 12  # circles up to this size get the true best order. Larger ones get a good one, and say so


@dataclass(frozen=True)
class Item:
    id: str
    decision: bool = False
    same_subject: bool = False  # its subject matches the changed decision
    finished: bool = False  # a task that is done already
    age: int = 0  # when it began. Older ones come first when nothing else decides


@dataclass(frozen=True)
class Placed:
    id: str
    group: str  # must, check or none
    why: str  # direct, through, suggested, subject, unknown, finished or linked
    via: str | None = None  # the item or decision between this one and the change
    place: int = 0  # 1 is first. 0 outside the order
    after: tuple[str, ...] = ()  # the affected items that must be fixed before it
    circle: bool = False  # it is part of a circle, so some work may be done twice


@dataclass(frozen=True)
class Plan:
    items: dict[str, Placed]
    order: tuple[str, ...]  # the "must change" items, first to last
    cost: int  # links in the wrong direction. 0 without circles
    exact: bool  # False if a very large circle was ordered by a simple rule


def _reach(start: str, back: dict[str, list[str]]) -> dict[str, str]:
    """Everything that relies on start, nearest first, and the item each was reached through."""
    via, todo = {}, deque([start])
    while todo:
        here = todo.popleft()
        for item in back.get(here, ()):
            if item != start and item not in via:
                via[item] = here
                todo.append(item)
    return via


def plan(changed: str, items: list[Item], edges: list[tuple[str, str, bool]]) -> Plan:
    known = {i.id: i for i in items if i.id != changed}
    sure: dict[str, list[str]] = {}
    any_: dict[str, list[str]] = {}
    has_sure = set()
    for a, b, confirmed in sorted(set(edges)):
        if a == b or a not in known or b != changed and b not in known:
            continue
        any_.setdefault(b, []).append(a)
        if confirmed:
            sure.setdefault(b, []).append(a)
            has_sure.add(a)
    must, may = _reach(changed, sure), _reach(changed, any_)
    fix = [i for i in must if not known[i].finished]
    order, cost, exact, circles, after = _order(fix, known, edges)
    placed = {}
    for i, item in known.items():
        if i in must and not item.finished:
            placed[i] = Placed(i, "must", "direct" if must[i] == changed else "through", must[i], order.index(i) + 1, after[i], i in circles)
        elif i in must:
            placed[i] = Placed(i, "check", "finished", must[i])
        elif i in may:
            placed[i] = Placed(i, "check", "suggested", may[i])
        elif item.same_subject:
            placed[i] = Placed(i, "check", "subject")
        elif i not in has_sure:
            placed[i] = Placed(i, "check", "unknown")
        else:
            placed[i] = Placed(i, "none", "linked")
    return Plan(placed, tuple(order), cost, exact)


def _order(fix: list[str], known: dict[str, Item], edges):
    """The order with the fewest links in the wrong direction. Equal ones are settled by _rank."""
    inside = set(fix)
    needs: dict[str, set[str]] = {i: set() for i in fix}  # i relies on these
    wanted: dict[str, set[str]] = {i: set() for i in fix}  # these rely on i
    for a, b, confirmed in edges:
        if confirmed and a != b and a in inside and b in inside:
            needs[a].add(b)
            wanted[b].add(a)
    groups = _circles(fix, needs)
    group_of = {i: n for n, g in enumerate(groups) for i in g}
    waiting = {i: len(_reach(i, wanted)) for i in fix}

    def rank(i: str):
        """Decisions first, then what most others wait for, then the oldest."""
        return not known[i].decision, -waiting[i], known[i].age, i

    left = {n: {group_of[b] for i in g for b in needs[i]} - {n} for n, g in enumerate(groups)}
    order, cost, exact = [], 0, True
    ready = sorted((n for n in left if not left[n]), key=lambda n: min(map(rank, groups[n])))
    while ready:
        n = ready.pop(0)
        some, wrong, sure = _inside(groups[n], needs, rank)
        order += some
        cost, exact = cost + wrong, exact and sure
        del left[n]
        fresh = [m for m in left if n in left[m]]
        for m in fresh:
            left[m].discard(n)
        ready = sorted({*ready, *(m for m in fresh if not left[m])}, key=lambda m: min(map(rank, groups[m])))
    place = {i: n for n, i in enumerate(order)}
    circles = {i for g in groups if len(g) > 1 for i in g}
    after = {i: tuple(sorted((b for b in needs[i] if place[b] < place[i]), key=place.get)) for i in fix}
    return order, cost, exact, circles, after


def _circles(fix: list[str], needs: dict[str, set[str]]) -> list[list[str]]:
    """Items that rely on each other in a circle are one group. Everything else is a group of one. (Tarjan, without recursion)"""
    number, low, stack, on, groups = {}, {}, [], set(), []
    for root in sorted(fix):
        if root in number:
            continue
        work = [(root, iter(sorted(needs[root])))]
        number[root] = low[root] = len(number)
        stack.append(root)
        on.add(root)
        while work:
            here, rest = work[-1]
            for b in rest:
                if b not in number:
                    number[b] = low[b] = len(number)
                    stack.append(b)
                    on.add(b)
                    work.append((b, iter(sorted(needs[b]))))
                    break
                if b in on:
                    low[here] = min(low[here], number[b])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[here])
                if low[here] == number[here]:
                    group = []
                    while True:
                        item = stack.pop()
                        on.discard(item)
                        group.append(item)
                        if item == here:
                            break
                    groups.append(group)
    return groups


def _inside(group: list[str], needs, rank) -> tuple[list[str], int, bool]:
    """The best order inside one circle: every set of items is tried once, which is exact."""
    group = sorted(group, key=rank)
    if len(group) == 1:
        return group, 0, True
    bit = {i: 1 << n for n, i in enumerate(group)}
    need = [sum(bit[b] for b in needs[i] if b in bit) for i in group]
    if len(group) > EXACT:  # take the item with the fewest open needs each time
        order, done, cost = [], 0, 0
        while len(order) < len(group):
            n = min((n for n in range(len(group)) if not done >> n & 1), key=lambda n: ((need[n] & ~done).bit_count(), n))
            cost += (need[n] & ~done).bit_count()
            done |= 1 << n
            order.append(group[n])
        return order, cost, False
    full = (1 << len(group)) - 1
    best = [0] * (full + 1)  # best[s]: the lowest cost of placing everything that is not in s yet
    for s in range(full - 1, -1, -1):
        best[s] = min((need[n] & ~s).bit_count() + best[s | 1 << n] for n in range(len(group)) if not s >> n & 1)
    order, s = [], 0
    while s != full:
        n = next(n for n in range(len(group)) if not s >> n & 1 and (need[n] & ~s).bit_count() + best[s | 1 << n] == best[s])
        order.append(group[n])
        s |= 1 << n
    return order, best[0], True
