# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Unit tests for the Redis relation, the alternative to Valkey."""

from ops import ActiveStatus, BlockedStatus, WaitingStatus

from tests.unit.helpers import (
    REDIS_HOST,
    build_state,
    redis_relation,
    superset_environment,
)


def test_redis_alone_runs_the_workload(ctx):
    """Redis satisfies the cache and broker requirement on its own.

    It has no credentials, no key prefix and no TLS, and the worker keeps
    Celery remote control and gossip.
    """
    state_out = ctx.run(ctx.on.config_changed(), build_state(cache="redis"))

    environment = superset_environment(state_out)
    assert environment["REDIS_HOST"] == REDIS_HOST
    assert environment["REDIS_PORT"] == "6379"
    for absent in (
        "REDIS_USERNAME",
        "REDIS_PASSWORD",
        "REDIS_GLOBAL_KEY_PREFIX",
        "REDIS_TLS",
        "CELERY_REMOTE_CONTROL",
        "CELERY_WORKER_WITHOUT_GOSSIP",
    ):
        assert absent not in environment
    assert state_out.unit_status == ActiveStatus("Status check: UP")


def test_an_unready_redis_waits(ctx):
    """A related Redis that has not published its address is a wait."""
    state_in = build_state(
        cache=None, extra_relations=(redis_relation(ready=False),)
    )

    state_out = ctx.run(ctx.on.config_changed(), state_in)

    assert state_out.unit_status == WaitingStatus(
        "Waiting for relation data: Redis"
    )


def test_losing_redis_blocks_without_deferring(ctx):
    """Losing Redis blocks immediately and defers nothing."""
    state_mid = ctx.run(ctx.on.config_changed(), build_state(cache="redis"))
    redis = state_mid.get_relations("redis")[0]

    state_out = ctx.run(ctx.on.relation_broken(redis), state_mid)

    assert state_out.unit_status == BlockedStatus(
        "Required relations missing: Redis or Valkey"
    )
    assert state_out.deferred == []
