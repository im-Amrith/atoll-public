"""The planner alone. The tester writes a separate solver to compare it with."""

import time

from atoll.planner import Item, plan


def groups(p):
    return {i: (x.group, x.why) for i, x in p.items.items()}


def items(*names, **more):
    return [Item(n, decision=n[0] == "d", age=k, **more) for k, n in enumerate(names)]


def test_each_part_of_not_affected_alone_is_not_enough():
    things = [Item("linked"), Item("bare"), Item("maybe"), Item("named", same_subject=True), Item("direct"), Item("far"), Item("other"), Item("done", finished=True)]
    edges = [("linked", "other", True), ("maybe", "other", True), ("maybe", "X", False), ("named", "other", True), ("direct", "X", True),
             ("far", "direct", True), ("other", "linked", True), ("done", "X", True)]
    assert groups(plan("X", things, edges)) == {
        "linked": ("none", "linked"), "other": ("none", "linked"), "bare": ("check", "unknown"), "maybe": ("check", "suggested"),
        "named": ("check", "subject"), "direct": ("must", "direct"), "far": ("must", "through"), "done": ("check", "finished")}


def test_a_suggested_link_anywhere_on_the_path_means_check():
    p = plan("X", items("a", "b", "c"), [("a", "X", False), ("b", "a", True), ("c", "b", True)])
    assert {x.group for x in p.items.values()} == {"check"} and p.order == ()


def test_what_others_rely_on_comes_first():
    p = plan("X", items("t1", "t2", "d1", "d2"), [("t1", "d1", True), ("t2", "t1", True), ("d1", "X", True), ("d2", "X", True), ("t1", "X", True)])
    assert p.order == ("d1", "d2", "t1", "t2") and p.cost == 0
    assert p.items["t1"].after == ("d1",) and p.items["t2"].after == ("t1",) and p.items["d1"].after == ()


def test_circles_are_ordered_with_the_least_double_work():
    ring = plan("X", items("a", "b", "c"), [("a", "b", True), ("b", "c", True), ("c", "a", True), ("a", "X", True)])
    assert ring.cost == 1 and ring.exact and all(x.circle for x in ring.items.values()) and len(ring.order) == 3
    both = plan("X", items("a", "b"), [("a", "b", True), ("b", "a", True), ("a", "X", True), ("X", "a", True), ("a", "a", True)])
    assert both.cost == 1


def test_the_same_input_in_another_order_gives_the_same_plan():
    things, edges = items("a", "b", "c", "d"), [("a", "X", True), ("b", "a", True), ("c", "a", True), ("d", "c", False)]
    assert plan("X", things, edges) == plan("X", things[::-1], edges[::-1] + edges)


def test_large_teams_and_large_circles_stay_quick():
    names = [f"i{n}" for n in range(3000)]
    chain = [(a, b, True) for a, b in zip(names[1:], names)] + [("i0", "X", True)]
    start = time.perf_counter()
    assert plan("X", items(*names), chain).order == tuple(names)
    ring = plan("X", items(*names[:200]), chain[:199] + [("i0", "i199", True), ("i0", "X", True)])
    assert ring.cost == 1 and not ring.exact
    twelve = names[:12]
    p = plan("X", items(*twelve), [(a, b, True) for a in twelve for b in twelve if a != b] + [("i0", "X", True)])
    assert p.exact and p.cost == 66
    assert time.perf_counter() - start < 5
