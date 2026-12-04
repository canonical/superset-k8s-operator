# Copyright 2023 Canonical Ltd.
# See LICENSE file for licensing details.

"""Shared fixtures for the Scenario-based unit tests."""

import pathlib
from unittest import mock

import pytest
from ops.testing import Context

from charm import SupersetK8SCharm

_CHARM_ROOT = pathlib.Path(__file__).parents[2]


@pytest.fixture
def ctx():
    """Return a Scenario `Context` for the Superset charm.

    The metadata database query and the workload health probe are patched
    for the duration of the test: both reach outside the charm, to a live
    PostgreSQL connection and to the workload's HTTP endpoint respectively.
    """
    with mock.patch(
        "charm.query_metadata_database",
        return_value=["Public", "Gamma", "Alpha", "Admin"],
    ), mock.patch(
        "charm.requests.get", return_value=mock.Mock(status_code=200)
    ):
        yield Context(SupersetK8SCharm, charm_root=_CHARM_ROOT)
