# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Unit tests for the Valkey relation."""

import dataclasses
import hashlib
from unittest import mock

import pytest
from ops import ActiveStatus, BlockedStatus, WaitingStatus
from ops.testing import Relation

from literals import VALKEY_CA_PATH
from tests.unit.helpers import (
    CA_PEM,
    VALKEY_HOST,
    VALKEY_PASSWORD,
    VALKEY_USERNAME,
    build_state,
    superset_environment,
    valkey_relation,
)

ROTATED_PASSWORD = "rotated-valkey-password"  # nosec B105
ROTATED_CA_PEM = CA_PEM.replace("MIIBexample", "MIIBrotated")
# The config each function needs to start; mcp needs an identity source.
CHARM_FUNCTIONS = {
    "app-gunicorn": {},
    "worker": {},
    "beat": {},
    "mcp": {"mcp-dev-username": "admin"},
}


@pytest.fixture
def without_redis(ctx):
    """Make the Redis relation read as absent, as it does when unrelated.

    It patches inside the `ctx` fixture, which reports Redis data always.

    Args:
        ctx: the Scenario context, whose own patch this one overrides.

    Yields:
        Nothing; the patch lasts for the test.
    """
    with mock.patch(
        "charm.Redis.get_redis_relation_data", return_value=(None, None)
    ):
        yield


def valkey_state(valkey, *, extra_relations=(), **kwargs):
    """Build a state related to Valkey and not to Redis.

    Args:
        valkey: the relation and secrets from `valkey_relation`.
        extra_relations: further relations to include.
        kwargs: passed on to `build_state`.

    Returns:
        A Scenario `State`.
    """
    relation, secrets = valkey
    return build_state(
        with_redis=False,
        extra_relations=(relation, *extra_relations),
        secrets=secrets,
        **kwargs,
    )


def rotate(state, secret, content):
    """Publish new content for one of Valkey's secrets.

    Args:
        state: the state that holds the secret.
        secret: the secret to rotate.
        content: its new content.

    Returns:
        The rotated secret and the state that holds it.
    """
    rotated = dataclasses.replace(
        secret, tracked_content=secret.tracked_content, latest_content=content
    )
    others = {s for s in state.secrets if s.id != secret.id}
    return rotated, dataclasses.replace(state, secrets={*others, rotated})


def test_the_relation_requests_the_superset_key_pattern(ctx):
    """Every application of a deployment asks for the same key pattern."""
    relation, _ = valkey_relation(ready=False)
    state_in = build_state(extra_relations=(relation,))

    state_out = ctx.run(ctx.on.relation_created(relation), state_in)

    assert (
        state_out.get_relation(relation.id).local_app_data["database"]
        == "superset:*"
    )


@pytest.mark.usefixtures("without_redis")
def test_valkey_alone_runs_the_workload(ctx):
    """Valkey without TLS satisfies the cache and broker requirement."""
    state_out = ctx.run(
        ctx.on.config_changed(), valkey_state(valkey_relation())
    )

    environment = superset_environment(state_out)
    assert environment["REDIS_HOST"] == VALKEY_HOST
    assert environment["REDIS_PORT"] == "6379"
    assert environment["REDIS_USERNAME"] == VALKEY_USERNAME
    assert environment["REDIS_PASSWORD"] == VALKEY_PASSWORD
    assert environment["REDIS_GLOBAL_KEY_PREFIX"] == "superset:"
    assert environment["CELERY_REMOTE_CONTROL"] == "false"
    assert environment["CELERY_WORKER_WITHOUT_GOSSIP"] == "1"
    assert "REDIS_TLS" not in environment
    assert state_out.unit_status == ActiveStatus("Status check: UP")


def test_redis_and_valkey_together_block(ctx):
    """Only one server may hold the caches and the broker.

    The workload is left as it was, so a deployment that had Redis keeps
    running on it until the operator removes one of the two.
    """
    on_redis = ctx.run(ctx.on.config_changed(), build_state())
    relation, secrets = valkey_relation()

    both = ctx.run(
        ctx.on.relation_changed(relation),
        dataclasses.replace(
            on_redis,
            relations={*on_redis.relations, relation},
            secrets={*on_redis.secrets, *secrets},
        ),
    )

    assert both.unit_status == BlockedStatus(
        "Relate either Redis or Valkey, not both"
    )
    assert superset_environment(both) == superset_environment(on_redis)


@pytest.mark.usefixtures("without_redis")
def test_an_unready_valkey_alone_waits(ctx):
    """A Valkey that has not answered yet is a wait, not a block."""
    state_in = valkey_state(valkey_relation(ready=False))

    state_out = ctx.run(ctx.on.config_changed(), state_in)

    assert state_out.unit_status == WaitingStatus(
        "Waiting for relation data: Valkey"
    )


@pytest.mark.usefixtures("without_redis")
def test_valkey_secrets_that_cannot_be_read_yet_wait(ctx):
    """A secret that Valkey has not granted yet is a wait, not an error."""
    relation, _ = valkey_relation()
    state_in = build_state(with_redis=False, extra_relations=(relation,))

    state_out = ctx.run(ctx.on.config_changed(), state_in)

    assert state_out.unit_status == WaitingStatus(
        "Waiting for relation data: Valkey"
    )
    container = state_out.get_container("superset")
    assert "superset" not in container.plan.to_dict().get("services", {})


@pytest.mark.usefixtures("without_redis")
def test_a_failed_secret_read_leaves_the_workload_running(ctx):
    """A running workload keeps its plan while the secrets cannot be read."""
    valkey = valkey_relation()
    running = ctx.run(ctx.on.config_changed(), valkey_state(valkey))
    valkey_secret_ids = {secret.id for secret in valkey[1]}
    without_secrets = {
        s for s in running.secrets if s.id not in valkey_secret_ids
    }

    state_out = ctx.run(
        ctx.on.update_status(),
        dataclasses.replace(running, secrets=without_secrets),
    )

    assert state_out.unit_status == WaitingStatus(
        "Waiting for relation data: Valkey"
    )
    assert superset_environment(state_out) == superset_environment(running)
    container = state_out.get_container("superset")
    assert container.services["superset"].is_running()


@pytest.mark.usefixtures("without_redis")
def test_a_tls_valkey_gets_its_ca_from_a_file(ctx):
    """The published CA is written where the clients read it from.

    Its digest is in the environment, so a new CA changes the plan and
    restarts the workload onto it.
    """
    state_in = valkey_state(valkey_relation(tls=True))

    state_out = ctx.run(ctx.on.config_changed(), state_in)

    environment = superset_environment(state_out)
    assert environment["REDIS_PORT"] == "6380"
    assert environment["REDIS_TLS"] == "true"
    assert environment["REDIS_TLS_CA_FILE"] == VALKEY_CA_PATH
    assert (
        environment["REDIS_TLS_CA_SHA256"]
        == hashlib.sha256(CA_PEM.encode()).hexdigest()
    )
    container = state_out.get_container("superset")
    pushed = container.get_filesystem(ctx) / VALKEY_CA_PATH.lstrip("/")
    assert pushed.read_text() == CA_PEM


@pytest.mark.usefixtures("without_redis")
def test_a_tls_valkey_without_a_ca_uses_the_system_trust_store(ctx):
    """TLS without a published CA verifies against the trust store."""
    state_in = valkey_state(valkey_relation(tls=True, tls_ca=None))

    state_out = ctx.run(ctx.on.config_changed(), state_in)

    environment = superset_environment(state_out)
    assert environment["REDIS_TLS"] == "true"
    assert "REDIS_TLS_CA_FILE" not in environment


@pytest.mark.usefixtures("without_redis")
@pytest.mark.parametrize("function", CHARM_FUNCTIONS)
def test_a_rotated_password_reaches_every_function(ctx, function):
    """A new password in Valkey's user secret replans the workload onto it.

    Every application has its own relation and its own user secret, and
    each one reacts to `secret-changed` on it with no operator step.
    """
    valkey = valkey_relation(tls=True)
    running = ctx.run(
        ctx.on.config_changed(),
        valkey_state(
            valkey,
            config={"charm-function": function, **CHARM_FUNCTIONS[function]},
        ),
    )
    user_secret = valkey[1][0]
    rotated, state_in = rotate(
        running,
        user_secret,
        {"username": VALKEY_USERNAME, "password": ROTATED_PASSWORD},
    )

    state_out = ctx.run(ctx.on.secret_changed(rotated), state_in)

    assert superset_environment(running)["REDIS_PASSWORD"] == VALKEY_PASSWORD
    assert (
        superset_environment(state_out)["REDIS_PASSWORD"] == ROTATED_PASSWORD
    )
    container = state_out.get_container("superset")
    assert container.services["superset"].is_running()


@pytest.mark.usefixtures("without_redis")
def test_a_rotated_ca_reaches_the_workload(ctx):
    """A new CA in Valkey's TLS secret is written and restarts the workload."""
    valkey = valkey_relation(tls=True)
    running = ctx.run(ctx.on.config_changed(), valkey_state(valkey))
    tls_secret = valkey[1][1]
    rotated, state_in = rotate(
        running, tls_secret, {"tls": "True", "tls-ca": ROTATED_CA_PEM}
    )

    state_out = ctx.run(ctx.on.secret_changed(rotated), state_in)

    assert (
        superset_environment(state_out)["REDIS_TLS_CA_SHA256"]
        == hashlib.sha256(ROTATED_CA_PEM.encode()).hexdigest()
    )
    container = state_out.get_container("superset")
    pushed = container.get_filesystem(ctx) / VALKEY_CA_PATH.lstrip("/")
    assert pushed.read_text() == ROTATED_CA_PEM


@pytest.mark.usefixtures("without_redis")
def test_a_valkey_worker_runs_no_celery_exporter(ctx):
    """celery-exporter cannot subscribe to the events on Valkey.

    The service is disabled rather than left out, because a layer added
    with `combine` keeps a service that a new version of it omits.
    """
    metrics = Relation("metrics-endpoint")
    state_in = valkey_state(
        valkey_relation(),
        extra_relations=(metrics,),
        config={"charm-function": "worker"},
    )

    state_out = ctx.run(ctx.on.config_changed(), state_in)

    container = state_out.get_container("superset")
    services = container.plan.to_dict()["services"]
    assert services["celery-exporter"]["startup"] == "disabled"
    assert services["metrics-exporter"]["startup"] == "enabled"
    assert not container.services["celery-exporter"].is_running()
    ports = {port.port for port in state_out.opened_ports}
    assert ports == {9102}
    scrape_jobs = state_out.get_relation(metrics.id).local_app_data[
        "scrape_jobs"
    ]
    assert ":9102" in scrape_jobs
    assert ":9103" not in scrape_jobs


def test_a_worker_that_moves_to_valkey_stops_its_celery_exporter(ctx):
    """A worker that ran celery-exporter on Redis stops it on Valkey.

    Pebble's replan restarts a service whose definition changed even when
    it is disabled, so the charm stops the exporter itself.
    """
    on_redis = ctx.run(
        ctx.on.config_changed(),
        build_state(config={"charm-function": "worker"}),
    )
    container = on_redis.get_container("superset")
    assert container.services["celery-exporter"].is_running()

    relation, secrets = valkey_relation()
    without_redis = {r for r in on_redis.relations if r.endpoint != "redis"}
    with mock.patch(
        "charm.Redis.get_redis_relation_data", return_value=(None, None)
    ):
        on_valkey = ctx.run(
            ctx.on.relation_changed(relation),
            dataclasses.replace(
                on_redis,
                relations={*without_redis, relation},
                secrets={*on_redis.secrets, *secrets},
            ),
        )

    container = on_valkey.get_container("superset")
    services = container.plan.to_dict()["services"]
    assert services["celery-exporter"]["startup"] == "disabled"
    assert not container.services["celery-exporter"].is_running()
    assert container.services["superset"].is_running()
    environment = superset_environment(on_valkey)
    assert environment["REDIS_HOST"] == VALKEY_HOST
