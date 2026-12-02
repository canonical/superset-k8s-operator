# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""Define the Superset Valkey relation."""

import logging
from typing import Optional

from charms.data_platform_libs.v0.data_interfaces import DatabaseRequires
from ops import ModelError, framework

from cache_backend import CacheBackend
from literals import (
    VALKEY_KEY_PATTERN,
    VALKEY_KEY_PREFIX,
    VALKEY_RELATION_NAME,
)

logger = logging.getLogger(__name__)


class Valkey(framework.Object):
    """Client for the superset:valkey relation.

    The `valkey_client` interface accepts the v0 data-interfaces contract,
    in which the requested resource travels in the `database` field, so
    the requirer is the vendored `DatabaseRequires`.

    Every client uses the primary in `endpoints`, whose address follows a
    failover. `read-only-endpoints` is unused because Superset reads its
    own writes, `sentinel-endpoints` because the primary address already
    follows the promoted replica, and `mode` and `version` because no
    client setting depends on them.
    """

    def __init__(self, charm):
        """Construct.

        Args:
            charm: The charm to attach the hooks to.
        """
        super().__init__(charm, VALKEY_RELATION_NAME)
        self.charm = charm
        self.requirer = DatabaseRequires(
            charm,
            relation_name=VALKEY_RELATION_NAME,
            database_name=VALKEY_KEY_PATTERN,
        )
        for event in (
            self.requirer.on.database_created,
            self.requirer.on.endpoints_changed,
            charm.on[VALKEY_RELATION_NAME].relation_changed,
            charm.on[VALKEY_RELATION_NAME].relation_broken,
        ):
            self.framework.observe(event, self._on_reconcile)

    def _on_reconcile(self, event):
        """Re-apply the desired state when the relation changes.

        Args:
            event: The event triggered when the relation changed.
        """
        self.charm.reconcile()

    def get_backend(self) -> Optional[CacheBackend]:
        """Return the connection the relation hands out.

        The credentials and the CA arrive in Juju secrets, and `secret-get`
        fails until Valkey has granted them to this relation, so a failed
        read is a wait like data that has not arrived.

        Returns:
            The backend, or None while the relation is absent, Valkey has
            not published the user, its password and an endpoint, or its
            secrets cannot be read.
        """
        relation = self.charm.model.get_relation(VALKEY_RELATION_NAME)
        if relation is None:
            return None
        try:
            if not self.requirer.is_resource_created():
                return None
            data = self.requirer.fetch_relation_data().get(relation.id, {})
        except ModelError as e:
            logger.warning("cannot read the valkey relation secrets: %s", e)
            return None

        endpoints = data.get("endpoints")
        username = data.get("username")
        password = data.get("password")
        if not (endpoints and username and password):
            logger.debug("valkey relation data is incomplete")
            return None

        host, port = endpoints.split(",")[0].rsplit(":", 1)
        tls = str(data.get("tls", "")).lower() == "true"
        return CacheBackend(
            host=host,
            port=port,
            username=username,
            password=password,
            tls=tls,
            tls_ca=data.get("tls-ca") if tls else None,
            key_prefix=VALKEY_KEY_PREFIX,
            pattern_subscriptions=False,
        )
