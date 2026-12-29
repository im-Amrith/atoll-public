from sqlalchemy import text


def test_postgres_is_our_own_private_server(postgres):
    with postgres.connect() as db:
        assert db.scalar(text("select current_database()")) == "atoll_test"
        assert db.scalar(text("show listen_addresses")) == "127.0.0.1"
        assert db.scalar(text("show port")) != "5432"
        assert ".pgtest" in db.scalar(text("show data_directory"))
