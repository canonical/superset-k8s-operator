#!/usr/bin/env python3
# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Feature: Superset on Valkey, its cache and broker.

A deployment uses either Valkey or Redis. One that runs on Redis moves by
removing Redis and relating Valkey, and the applications are down until
Valkey has answered. Credentials that Valkey changes later reach every
application by itself.
"""

import logging

import jubilant
import steps
from bdd import and_, given, then, when

logger = logging.getLogger(__name__)

QUERY = "SELECT 41 + 1 AS answer"
ANSWER = [{"answer": 42}]
VALKEY_PREFIX = "superset:"
ROTATED_CA_NAME = "superset-valkey-rotated"


def _async_database(juju: jubilant.Juju, name: str) -> int:
    """Register the metadata database for asynchronous SQL Lab queries.

    Args:
        juju: Jubilant object.
        name: The name to register it under, unique in the deployment.

    Returns:
        The database identifier.
    """
    session, url = steps.api_session(juju)
    environment = steps.workload_environment(juju, f"{steps.UI_NAME}/0")
    return steps.api_post(
        session,
        url,
        "/api/v1/database/",
        {
            "database_name": name,
            "sqlalchemy_uri": environment["SQL_ALCHEMY_URI"],
            "expose_in_sqllab": True,
            "allow_run_async": True,
        },
    )


def _assert_async_query_runs(juju: jubilant.Juju, database_id: int) -> None:
    """Assert that the worker runs a query the UI queued.

    Args:
        juju: Jubilant object.
        database_id: A database that allows asynchronous queries.
    """
    session, url = steps.api_session(juju)
    assert steps.run_async_query(session, url, database_id, QUERY) == ANSWER


def _on_redis(juju: jubilant.Juju) -> None:
    """Move every application that is on Valkey to Redis.

    Args:
        juju: Jubilant object.
    """
    if steps.REDIS_NAME not in juju.status().apps:
        steps.deploy_redis(juju)
    for app in steps.SUPERSET_APPS:
        relations = juju.status().apps[app].relations
        if "valkey" in relations:
            steps.remove_relation(
                juju, app, "valkey", steps.VALKEY_NAME, "valkey-client"
            )
        if "redis" not in relations:
            juju.integrate(f"{app}:redis", f"{steps.REDIS_NAME}:redis")
    steps.wait_for_active(
        juju, list(steps.SUPERSET_APPS), timeout=steps.SETTLE_TIMEOUT
    )


def _on_valkey(juju: jubilant.Juju) -> None:
    """Move every application that is on Redis to Valkey.

    Args:
        juju: Jubilant object.
    """
    for app in steps.SUPERSET_APPS:
        relations = juju.status().apps[app].relations
        if "redis" in relations:
            steps.remove_relation(
                juju, app, "redis", steps.REDIS_NAME, "redis"
            )
        if "valkey" not in relations:
            juju.integrate(
                f"{app}:valkey", f"{steps.VALKEY_NAME}:valkey-client"
            )
    steps.wait_for_active(
        juju, list(steps.SUPERSET_APPS), timeout=steps.SETTLE_TIMEOUT
    )


def _ca_digests(juju: jubilant.Juju) -> dict[str, str]:
    """Return the digest of the Valkey CA each application trusts.

    Args:
        juju: Jubilant object.

    Returns:
        The planned `REDIS_TLS_CA_SHA256` of each application.
    """
    return {
        app: steps.workload_environment(juju, f"{app}/0").get(
            "REDIS_TLS_CA_SHA256", ""
        )
        for app in steps.SUPERSET_APPS
    }


def test_a_redis_deployment_moves_to_valkey(
    superset_deployment: jubilant.Juju,
):
    """Scenario: Valkey replaces Redis under a running deployment.

    Given a Superset deployment on Redis that runs asynchronous queries
    When Valkey is related to the UI while Redis still is
    Then the UI blocks asking for one of the two
    When Redis is removed and Valkey is related to every application
    Then every application is active on Valkey
    And the worker runs the queries the UI queues
    And the worker runs no celery-exporter
    """
    juju = superset_deployment
    apps = list(steps.SUPERSET_APPS)

    with given("a Superset deployment on Redis that runs async queries"):
        _on_redis(juju)
        database_id = _async_database(juju, "superset-metadata-async")
        _assert_async_query_runs(juju, database_id)

    with when("Valkey is related to the UI while Redis still is"):
        juju.integrate(
            f"{steps.UI_NAME}:valkey", f"{steps.VALKEY_NAME}:valkey-client"
        )

    with then("the UI blocks asking for one of the two"):
        steps.assert_blocked_with(
            juju, [steps.UI_NAME], "Relate either Redis or Valkey, not both"
        )

    with when("Redis is removed and Valkey is related to every application"):
        for app in apps:
            steps.remove_relation(
                juju, app, "redis", steps.REDIS_NAME, "redis"
            )
        for app in (steps.BEAT_NAME, steps.WORKER_NAME):
            juju.integrate(
                f"{app}:valkey", f"{steps.VALKEY_NAME}:valkey-client"
            )

    with then("every application is active on Valkey"):
        steps.wait_for_active(juju, apps, timeout=steps.SETTLE_TIMEOUT)
        for app in apps:
            environment = steps.workload_environment(juju, f"{app}/0")
            assert environment["REDIS_HOST"].startswith(
                f"{steps.VALKEY_NAME}-primary."
            ), f"{app} still uses {environment['REDIS_HOST']}"
            assert environment["REDIS_GLOBAL_KEY_PREFIX"] == VALKEY_PREFIX

    with and_("the worker runs the queries the UI queues"):
        _assert_async_query_runs(juju, database_id)

    with and_("the worker runs no celery-exporter"):
        services = steps.workload_services(juju, f"{steps.WORKER_NAME}/0")
        assert services.get("celery-exporter") != "active", services


def test_a_ca_rotated_by_valkey_reaches_every_application(
    superset_deployment: jubilant.Juju,
):
    """Scenario: Valkey publishes a new CA in its relation secrets.

    Given a Superset deployment on Valkey over TLS
    When the CA that signs Valkey's certificate is replaced
    Then every application trusts the new CA without an operator step
    And the worker runs the queries the UI queues
    """
    juju = superset_deployment
    apps = list(steps.SUPERSET_APPS)

    with given("a Superset deployment on Valkey over TLS"):
        _on_valkey(juju)
        if steps.TLS_NAME not in juju.status().apps:
            steps.deploy_tls(juju)
        if "client-certificates" not in (
            juju.status().apps[steps.VALKEY_NAME].relations
        ):
            juju.integrate(
                f"{steps.VALKEY_NAME}:client-certificates",
                f"{steps.TLS_NAME}:certificates",
            )
        steps.poll_until(
            juju,
            lambda: all(_ca_digests(juju).values()),
            "not every application moved to TLS",
            timeout=steps.SETTLE_TIMEOUT,
        )
        steps.wait_for_active(juju, apps, timeout=steps.SETTLE_TIMEOUT)
        before = _ca_digests(juju)
        database_id = _async_database(juju, "superset-metadata-async-tls")
        _assert_async_query_runs(juju, database_id)

    with when("the CA that signs Valkey's certificate is replaced"):
        juju.config(steps.TLS_NAME, {"ca-common-name": ROTATED_CA_NAME})

    with then("every application trusts the new CA without an operator step"):
        steps.poll_until(
            juju,
            lambda: all(
                digest and digest != before[app]
                for app, digest in _ca_digests(juju).items()
            ),
            f"the applications still trust the old CA: {before}",
            timeout=steps.SETTLE_TIMEOUT,
        )
        steps.wait_for_active(juju, apps, timeout=steps.SETTLE_TIMEOUT)

    with and_("the worker runs the queries the UI queues"):
        _assert_async_query_runs(juju, database_id)
