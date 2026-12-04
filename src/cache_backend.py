#!/usr/bin/env python3
# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""The Redis-protocol server that holds Superset's caches and Celery broker."""

import dataclasses
import hashlib
from typing import Dict, Optional, Union

from literals import VALKEY_CA_PATH


@dataclasses.dataclass(frozen=True)
class CacheBackend:
    """Connection details for the cache and broker server.

    Attributes:
        host: the server host.
        port: the server port.
        username: the ACL user, or None for an unauthenticated server.
        password: the ACL user's password.
        tls: whether the server only accepts TLS connections.
        tls_ca: the PEM CA that signs the server certificate, or None to
            verify it against the system trust store.
        key_prefix: the prefix every key and channel must carry.
        pattern_subscriptions: whether the user may subscribe to channel
            patterns. kombu subscribes to Celery's fanout exchanges with
            `PSUBSCRIBE`, and Valkey matches a requested pattern against
            the user's channel rules literally, so a user limited to
            `superset:*` cannot run Celery remote control, gossip or an
            event consumer such as celery-exporter.
    """

    host: str
    port: Union[int, str]
    username: Optional[str] = None
    password: Optional[str] = None
    tls: bool = False
    tls_ca: Optional[str] = None
    key_prefix: str = ""
    pattern_subscriptions: bool = True

    def environment(self) -> Dict[str, Union[int, str]]:
        """Return the workload environment that describes this backend.

        An unauthenticated Redis adds nothing beyond its address, so the
        environment of a Redis deployment is the same as before Valkey
        was supported.

        Returns:
            The environment values read by templates/superset_config.py.
        """
        env = {"REDIS_HOST": self.host, "REDIS_PORT": self.port}
        if self.username:
            env["REDIS_USERNAME"] = self.username
            env["REDIS_PASSWORD"] = self.password or ""
        if self.key_prefix:
            env["REDIS_GLOBAL_KEY_PREFIX"] = self.key_prefix
        if self.tls:
            env["REDIS_TLS"] = "true"
        if self.tls and self.tls_ca:
            env["REDIS_TLS_CA_FILE"] = VALKEY_CA_PATH
            # The file is pushed outside the plan, so its digest is what
            # makes a new CA change the plan and restart the workload.
            env["REDIS_TLS_CA_SHA256"] = hashlib.sha256(
                self.tls_ca.encode()
            ).hexdigest()
        if not self.pattern_subscriptions:
            env["CELERY_REMOTE_CONTROL"] = "false"
            # Read by the Celery command line of a worker as
            # `--without-gossip`.
            env["CELERY_WORKER_WITHOUT_GOSSIP"] = "1"
        return env
