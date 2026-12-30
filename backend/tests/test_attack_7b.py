from test_attack_7 import *  # noqa
import test_attack_7 as T
for _n in [n for n in dir(T) if n.startswith("test_")]:
    globals().pop(_n, None)


def test_objection_settled_against_then_deleted(stage):
    """Agree Postgres, tell, object, go back to MongoDB, delete the Postgres card while the AIs undo their work."""
    asha = visitor(stage)
    team = asha.state()["team"]["id"]
    asha.agree(find(asha, "Postgres"))
    tell(asha)
    for _ in range(12):
        demo.tick(stage.store, team)
    asha.act("object", find(asha, "Postgres"), {"reason": "no"})
    asha.act("settle", find(asha, "Postgres"), {"keep": False})
    said = asha.act("delete", find(asha, "Postgres"))
    print("DELETE", said.status_code, said.text[:200])
    print("INTACT before", asha.get("/api/log/check").json())
    print("STEPS", play(stage, asha), asha.get("/api/ripples").json()["ripples"][0]["state"])
    print("INTACT after", asha.get("/api/log/check").json())
    assert asha.get("/api/log/check").json()["intact"]


def test_drop_postgres_tell_delete(stage):
    asha = visitor(stage)
    asha.agree(find(asha, "Postgres"))
    tell(asha); play(stage, asha)
    asha.act("drop", find(asha, "Postgres"))
    print("TELL", tell(asha).status_code)
    print("DELETE", asha.act("delete", find(asha, "Postgres")).status_code)
    play(stage, asha)
    assert asha.get("/api/log/check").json()["intact"]


def test_budget_rows(model):
    asha, went = visitor(model), []
    def say(words, shape):
        if not went:
            went.append(1); asha.ok("/api/signout")
        return {"answer": "fine"}
    pre = Pretend(say); model.use(pre)
    with model.engine.begin() as c:
        c.execute(db.team.update().values(helper_on=True))
    asha.get("/api/doubts"); model.store.helper.pool.submit(lambda: None).result()
    print("ROWS", use_rows(model), "SENT", len(pre.sent))
    assert not [r for r in use_rows(model) if r[1].startswith("all")]


def test_real_budget_after_real_or_demo_is_gone_import(model):
    asha, went = visitor(model), []
    def say(words, shape):
        if not went:
            went.append(1); asha.ok("/api/signout")
        return {"decisions": [], "items": [], "summary": "x"}
    pre = Pretend(say); model.use(pre)
    with model.engine.begin() as c:
        c.execute(db.team.update().values(helper_on=True))
    asha.ok("/api/imports/text", {"text": "Asha: we take the blue door.\nRavi: yes, agreed.\n" * 300, "name": "x"})
    model.store.reader.idle.wait(20); time.sleep(.3)
    print("ROWS", use_rows(model), "SENT", len(pre.sent), checkpoints(model))
    assert not [r for r in use_rows(model) if r[1].startswith("all")]


def test_import_race(stage):
    asha = visitor(stage)
    with serving(stage.app) as url, ThreadPoolExecutor(25) as pool:
        host = {"Origin": url, "Cookie": "atoll_session=" + asha.http.cookies["atoll_session"]}
        said = list(pool.map(lambda n: (lambda r: (r.status_code, r.json().get("code")))(httpx.post(url + "/api/imports/text", json={"text": f"we take door {n}", "name": "x", "again": True}, headers=host, timeout=60)), range(25)))
    print("SAID", said)
    assert sum(x[0] == 200 for x in said) <= 10


def test_a_failure_in_the_middle(world, monkeypatch):
    world.store.demo.pace = 0.01
    asha, real, n = visitor(world), demo.tick, []
    def tick(store, team):
        if asha.told:
            n.append(1)
            if len(n) == 5:
                raise RuntimeError("the database went away for a moment")
        return real(store, team)
    asha.told = False
    monkeypatch.setattr(demo, "tick", tick)
    asha.agree(find(asha, "Postgres")); time.sleep(.3)
    asha.told = True
    tell(asha); time.sleep(4)
    items = asha.get("/api/ripples").json()["ripples"][0]
    print("STATE", items["state"], len(n), [i["status"] for i in items["items"] if i["group"] == "must"])
    asha.state(); time.sleep(1)
    print("LATER", asha.get("/api/ripples").json()["ripples"][0]["state"])
    assert asha.get("/api/ripples").json()["ripples"][0]["state"] == "done"


def test_checkpoints_alone(stage):
    with stage.engine.begin() as c:
        for t in ("checkpoints", "writes", "checkpoint_blobs", "checkpoint_writes"):
            if inspect(c).has_table(t): c.execute(text(f"delete from {t}"))
    stage.store.demo.pace = 0.002
    for n in range(20):
        stage.clock.forward(minutes=10)
        asha = visitor(stage)
        asha.agree(find(asha, "Postgres")); tell(asha); time.sleep(0.015 * n); asha.ok("/api/signout")
    time.sleep(1)
    print("CHECK", checkpoints(stage))
    assert checkpoints(stage) == {}
