#!/usr/bin/env python3
# Copyright 2023 Canonical Ltd.
# See LICENSE file for licensing details.

"""Metrics wiring for each of the charm functions."""

import socket

from ops import Port

from literals import (
    CELERY_METRICS_PORT,
    METRICS_FUNCTIONS,
    PROMETHEUS_METRICS_PORT,
    STATSD_PORT,
    UI_FUNCTION,
    WORKER_FUNCTION,
)


def metrics_targets(function, celery_exporter=True):
    """Return the scrape targets a charm function exposes.

    Args:
        function: the `charm-function` value.
        celery_exporter: whether a worker runs celery-exporter.

    Returns:
        The targets to advertise, empty for a function that exports nothing.
    """
    if function not in METRICS_FUNCTIONS:
        return []

    fqdn = socket.getfqdn()
    targets = [f"{fqdn}:{PROMETHEUS_METRICS_PORT}"]
    if function == WORKER_FUNCTION and celery_exporter:
        targets.append(f"{fqdn}:{CELERY_METRICS_PORT}")
    return targets


def metrics_services(function, after, backend):
    """Return the exporter services a charm function runs.

    A worker carries a statsd_exporter like the UI does, because the report
    and prune task bodies it runs report through `STATS_LOGGER`, and running
    celery-exporter in its place leaves nothing listening on the statsd port
    and drops every one of those counters. It carries celery-exporter as well,
    on a port of its own, because task events are only visible on the broker.
    A backend that refuses channel pattern subscriptions gets no
    celery-exporter, because the exporter subscribes to the event stream
    with one and exits when it is refused. A beat scheduler reports nothing,
    so it is given no exporter rather than one that would only ever export
    the exporter's own runtime.

    Args:
        function: the `charm-function` value.
        after: the workload service the exporters start after.
        backend: the `CacheBackend` that holds the Celery broker.

    Returns:
        The exporter services, empty for a beat scheduler.
    """
    if function not in METRICS_FUNCTIONS:
        return {}

    services = {
        "metrics-exporter": {
            "override": "replace",
            "summary": "metrics exporter",
            "command": "/usr/bin/statsd_exporter",
            "startup": "enabled",
            "after": [after],
        }
    }

    if function != WORKER_FUNCTION:
        return services

    # A layer added with `combine` keeps services that a new version of it
    # leaves out, so the exporter of a worker that moved off Redis is
    # disabled rather than omitted, and the charm stops it after the replan.
    services["celery-exporter"] = {
        "override": "replace",
        "summary": "celery exporter",
        "command": (
            "/usr/bin/celery-exporter --broker-url "
            f"redis://{backend.host}:{backend.port}/4 "
            f"--port {CELERY_METRICS_PORT}"
        ),
        "startup": "enabled" if backend.pattern_subscriptions else "disabled",
        "after": [after],
    }

    return services


def metrics_ports(function, celery_exporter=True):
    """Return the ports a charm function exposes its metrics on.

    Args:
        function: the `charm-function` value.
        celery_exporter: whether a worker runs celery-exporter.

    Returns:
        The ports to open, empty for a function that exports nothing.
    """
    if function not in METRICS_FUNCTIONS:
        return []

    ports = [Port("tcp", PROMETHEUS_METRICS_PORT)]

    if function == WORKER_FUNCTION and celery_exporter:
        ports.append(Port("tcp", CELERY_METRICS_PORT))

    if function == UI_FUNCTION:
        # The port statsd_exporter accepts the workload's metrics on.
        ports.append(Port("udp", STATSD_PORT))

    return ports
