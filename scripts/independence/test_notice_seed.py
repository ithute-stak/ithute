"""Run python -m scripts.independence.test_notice_seed with disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from secrets import token_hex
from threading import Barrier
import tomllib


def exercise(product, fresh, pg):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import select, text
    from sqlalchemy.exc import IntegrityError
    from ithute_shared.login import initialize, ProductLogin
    from ithute_shared.login.storage import accounts, deployment
    from ithute_shared.login.notices import ProductInbox, metadata, notices, preferences
    from .notice_seed import stage, review, reconcile
    from .test_customer_profile_seed import reject

    source, target, restored = [
        fresh(prefix + product) for prefix in ("source_", "target_", "restored_")
    ]
    east, west = token_hex(16), token_hex(16)
    keys = {"east": east, "west": west}
    base = f"/api/v1/{product}/tenants/east/inbox"

    def setup(engine):
        initialize(engine, product)
        login = ProductLogin(product, engine)
        app = FastAPI()
        login.install(app, product)
        inbox = ProductInbox(login)
        inbox.install(app)
        passwords = {}
        for tenant, key in keys.items():
            passwords[tenant] = token_hex(24)
            login.provision(tenant, "reader", "viewer", [], password=passwords[tenant])
            # Bind only synthetic owner IDs, separately from the inbox import.
            with engine.begin() as db:
                db.execute(
                    accounts.update().where(accounts.c.tenant == tenant).values(id=key)
                )

        def bearer(tenant):
            token = login.local(tenant, "viewer", passwords[tenant])["token"]
            return {"Authorization": "Bearer " + token}

        return app, inbox, bearer

    try:
        app, sender, bearer = setup(source)
        setup(target)
        replica, recovered, new_bearer = setup(restored)
        metadata.create_all(source)
        metadata.create_all(target)
        first = sender.post("east", "reader", "first", "Receipt", "Local only")
        other = sender.post("west", "reader", "first", "Receipt", "Other tenant")
        headers = bearer("east")
        with TestClient(app) as client:
            read = client.post(base + "/" + first + "/read", headers=headers).json()[
                "read_at"
            ]
            assert client.put(
                base + "/preferences?enabled=false", headers=headers
            ).json() == {"enabled": False}
        assert sender.post("east", "reader", "silent", "Muted", "Do not retain") is None
        approved = review(source, product)
        assert (
            approved.owners,
            approved.preferences,
            approved.events,
            approved.muted,
        ) == (2, 1, 3, 1)
        reject(lambda: reconcile(source, source, approved))
        reject(lambda: reconcile(source, target, approved))
        reject(
            lambda: review(
                source.execution_options(isolation_level="AUTOCOMMIT"), product
            )
        )
        with target.begin() as db:
            reject(lambda: stage(source, db, replace(approved, digest="0" * 64)))
            assert stage(source, db, approved) == 4
            db.rollback()

        with target.begin() as db:
            assert not db.execute(select(preferences)).first()
            assert not db.execute(select(notices)).first()
            db.execute(
                text(
                    "ALTER TABLE product_login.notices ADD CONSTRAINT refuse CHECK (visible)"
                )
            )
            try:
                stage(source, db, approved)
            except IntegrityError:
                pass
            else:
                raise AssertionError("Expected failure after staging preferences")
            assert not db.execute(select(preferences)).first()
            assert not db.execute(select(notices)).first()
            db.execute(text("ALTER TABLE product_login.notices DROP CONSTRAINT refuse"))

        gate = Barrier(2, timeout=20)

        def copy(_):
            with target.begin() as db:
                gate.wait()
                return stage(source, db, approved)

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(copy, range(2))) == [0, 4]
        assert reconcile(source, target, approved) == 3

        # Only the synthetic inbox tables. Account credentials never enter the archive.
        pg(
            "pg_dump",
            "-Fc",
            "-t",
            "product_login.notice_preferences",
            "-t",
            "product_login.notices",
            "-f",
            "notice.dump",
            "target_" + product,
        )
        pg(
            "pg_restore",
            "--exit-on-error",
            "--single-transaction",
            "-d",
            "restored_" + product,
            "notice.dump",
        )
        assert reconcile(source, restored, approved) == 3

        visible = notices.update().where(notices.c.id == first)
        owner = accounts.update().where(accounts.c.id == east)
        for change in (
            owner.values(tenant="foreign"),
            owner.values(subject="replacement"),
            owner.values(active=False),
            owner.values(username="changed"),
            owner.values(issuer="synthetic", external_id="another"),
            deployment.update().values(product="foreign"),
            preferences.delete(),
            preferences.update().values(enabled=True),
            preferences.update().values(account=west),
            visible.values(read_at=None),
            visible.values(body="Local onlx"),
            visible.values(id=other),
            visible.values(account=token_hex(16)),
            notices.update().where(notices.c.visible.is_(False)).values(body="Leaked"),
            notices.delete().where(notices.c.visible.is_(False)),
            text("ALTER TABLE product_login.notices ENABLE ROW LEVEL SECURITY"),
        ):
            with restored.begin() as db:
                db.execute(change)
                reject(lambda: stage(source, db, approved))
                db.rollback()
        assert reconcile(source, restored, approved) == 3
        # A lost opt-out silently defaults to enabled. The page and unread count
        # can still look right, so check offline before starting the test client.
        with target.begin() as db:
            db.execute(preferences.delete())
        reject(lambda: reconcile(source, target, approved))
        with target.begin() as db:
            db.execute(preferences.insert().values(account=east, enabled=False))
        assert reconcile(source, target, approved) == 3
        with TestClient(replica) as client:
            assert client.get(base, headers=headers).status_code == 401
            assert client.get(base, headers=new_bearer("west")).status_code == 403
            h = new_bearer("east")
            page = client.get(base, headers=h).json()
            assert page["enabled"] is False
            assert [(item["id"], item["read_at"]) for item in page["items"]] == [
                (first, read)
            ]
            assert (
                recovered.post("east", "reader", "after", "Muted", "Still muted")
                is None
            )
            assert client.put(base + "/preferences?enabled=true", headers=h).json() == {
                "enabled": True
            }
            assert (
                recovered.post("east", "reader", "silent", "Replay", "Never display")
                is None
            )
            assert recovered.post("east", "reader", "new", "Allowed", "New notice")
            assert len(client.get(base, headers=h).json()["items"]) == 2
        reject(lambda: reconcile(source, restored, approved))
        with source.begin() as db:
            db.execute(preferences.update().values(enabled=True))
        with target.begin() as db:
            reject(lambda: stage(source, db, approved))
        reject(lambda: reconcile(source, target, approved))
    finally:
        for engine in source, target, restored:
            engine.dispose()


def batches(product, fresh):
    """A rejected last batch must also roll back earlier pages and preferences."""
    from sqlalchemy import select, text
    from sqlalchemy.exc import IntegrityError
    from ithute_shared.login import initialize
    from ithute_shared.login.storage import accounts
    from ithute_shared.login.notices import metadata, notices, preferences
    from .notice_seed import stage, review, reconcile
    from .test_customer_profile_seed import reject

    source, target = fresh("bulk_source"), fresh("bulk_destination")
    owner = token_hex(16)
    try:
        for engine in (source, target):
            initialize(engine, product)
            metadata.create_all(engine)
            with engine.begin() as db:
                db.execute(
                    accounts.insert().values(
                        id=owner,
                        tenant="synthetic",
                        subject="reader",
                        active=False,
                        username="reader",
                        permissions=[],
                    )
                )
        with source.begin() as db:
            db.execute(preferences.insert().values(account=owner, enabled=False))
            db.execute(
                notices.insert(),
                [
                    dict(
                        id=f"{i:032x}",
                        account=owner,
                        event=str(i),
                        title="Sample",
                        body="Local only",
                        created=100,
                        visible=True,
                    )
                    for i in range(1, 502)
                ],
            )
        approved = review(source, product)
        with target.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE product_login.notices ADD CONSTRAINT refuse_last CHECK (event <> '501')"
                )
            )
            try:
                stage(source, db, approved)
            except IntegrityError as exc:
                assert exc.orig.diag.constraint_name == "refuse_last"
            else:
                raise AssertionError("Expected last-batch failure")
            assert not db.execute(select(preferences)).first()
            assert not db.execute(select(notices)).first()
            db.rollback()
        with target.begin() as db:
            assert stage(source, db, approved) == 502
            assert stage(source, db, approved) == 0
        assert reconcile(source, target, approved) == 501
        # The same divergence in both copies must not be accepted.
        for engine in (source, target):
            with engine.begin() as db:
                db.execute(
                    notices.update()
                    .where(notices.c.event == "501")
                    .values(body="Altered")
                )
        reject(lambda: reconcile(source, target, approved))
    finally:
        source.dispose()
        target.dispose()


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from .rehearse import disposable

    path = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    products = tomllib.loads(path.read_text())["products"]
    if len(products) != 14:
        raise ValueError("Expected complete catalog")
    with disposable() as (fresh, pg):
        batches(next(iter(products)), fresh)
        print("Last-batch rollback and matching corruption checks passed", flush=True)
        for product in products:
            exercise(product, fresh, pg)
            print(product, "inbox import, replay and restore passed", flush=True)


if __name__ == "__main__":
    run()
