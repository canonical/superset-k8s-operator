#!/usr/bin/env python3
# Copyright 2023 Canonical Ltd.
# See LICENSE file for licensing details.

"""Structured configuration for the Superset charm."""

import logging
from enum import Enum
from typing import Dict, Optional

from charms.data_platform_libs.v0.data_models import BaseConfigModel
from pydantic import validator

from utils import get_supported_feature_flags

logger = logging.getLogger(__name__)


class BaseEnumStr(str, Enum):
    """Base class for string enum."""

    def __str__(self) -> str:
        """Return the value as a string.

        Returns:
            string of config value
        """
        return str(self.value)


class FunctionType(str, Enum):
    """Enum for the `charm-function` field."""

    app_gunicorn = "app-gunicorn"
    worker = "worker"
    beat = "beat"
    mcp = "mcp"


class CharmConfig(BaseConfigModel):
    """Manager for the structured configuration."""

    allow_image_domains: Optional[str]
    environment_tag_color: Optional[str]
    environment_tag_text: Optional[str]
    signing_keys_secret_id: str
    charm_function: FunctionType
    cache_warmup: bool
    sqlalchemy_pool_size: int
    sqlalchemy_pool_timeout: int
    sqlalchemy_max_overflow: int
    self_registration_role: str
    oauth_admin_email: str
    http_proxy: Optional[str]
    https_proxy: Optional[str]
    no_proxy: Optional[str]
    load_examples: bool
    html_sanitization: bool
    html_sanitization_schema_extensions: Optional[str]
    global_async_queries_polling_delay: int
    sentry_dsn: Optional[str]
    sentry_release: Optional[str]
    sentry_environment: Optional[str]
    sentry_redact_params: bool
    sentry_sample_rate: Optional[str]
    server_alias: str
    webserver_timeout: int
    screenshot_timeout: int
    report_dry_run: bool
    server_worker_amount: int
    gunicorn_timeout: int
    celery_worker_concurrency: int
    feature_flags: Optional[str]
    redis_timeout: int
    log_retention_enabled: bool
    log_retention_days: int
    external_url: Optional[str]
    email_subject_prefix: str
    dashboard_size_limit: int
    max_content_length: Optional[int]
    max_form_memory_size: Optional[int]
    max_form_parts: Optional[int]
    data_access_request_url: Optional[str]
    enable_raise_for_access_patch: bool
    extra_categorical_color_schemes: str
    extra_sequential_color_schemes: str
    mcp_auth_client_registration: bool
    mcp_debug: bool
    mcp_disabled_tools: Optional[str]
    mcp_dev_username: Optional[str]
    mcp_restrict_chart_data_previews: bool

    @validator("*", pre=True)
    @classmethod
    def blank_string(cls, value, field):
        """Check for empty strings.

        Args:
            value: configuration value
            field: the pydantic field being validated

        Returns:
            None in place of empty string or value
        """
        if value == "" and field.allow_none:
            return None
        return value

    @validator("environment_tag_color")
    @classmethod
    def environment_tag_color_validator(
        cls, value: Optional[str]
    ) -> Optional[str]:
        """Check validity of `environment_tag_color` field.

        An unset (empty) color is allowed and falls back to the default in the
        Superset template.

        Args:
            value: environment-tag-color value

        Returns:
            the environment tag color if it is one of Ant Design's semantic
            colors, or None when unset.

        Raises:
            ValueError: in case the color is not supported.
        """
        if value is None:
            return value
        allowed = {"error", "warning", "success", "processing", "default"}
        if value not in allowed:
            raise ValueError(
                f"Color must be one of: {', '.join(sorted(allowed))}."
            )
        return value

    @validator("sqlalchemy_pool_size")
    @classmethod
    def sqlalchemy_pool_size_validator(cls, value: str) -> Optional[int]:
        """Check validity of `sqlalchemy_pool_size` field.

        Args:
            value: sqlalchemy-pool-size value

        Returns:
            int_value: integer for sqlalchemy-pool-size configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        int_value = int(value)
        if 0 <= int_value <= 300:
            return int_value
        raise ValueError("Value out of range.")

    @validator("sqlalchemy_pool_timeout")
    @classmethod
    def sqlalchemy_pool_timeout_validator(cls, value: str) -> Optional[int]:
        """Check validity of `sqlalchemy_pool_timeout` field.

        Args:
            value: sqlalchemy-pool-timeout value

        Returns:
            int_value: integer for sqlalchemy-pool-timeout configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        int_value = int(value)
        if 0 <= int_value <= 420:
            return int_value
        raise ValueError("Value out of range.")

    @validator("sqlalchemy_max_overflow")
    @classmethod
    def sqlalchemy_max_overflow_validator(cls, value: str) -> Optional[int]:
        """Check validity of `sqlalchemy_max_overflow` field.

        Args:
            value: sqlalchemy-max-overflow value

        Returns:
            int_value: integer for sqlalchemy-max-overflow configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        int_value = int(value)
        if 0 <= int_value <= 100:
            return int_value
        raise ValueError("Value out of range.")

    @validator("global_async_queries_polling_delay")
    @classmethod
    def global_async_queries_polling_delay_validator(
        cls, value: str
    ) -> Optional[int]:
        """Check validity of `global_async_query_polling_delay` field.

        Args:
            value: global-async-query-polling-delay value

        Returns:
            int_value: integer for global-async-query-polling-delay configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        int_value = int(value)
        if 500 <= int_value <= 5000:
            return int_value
        raise ValueError("Value out of range.")

    @validator("sentry_sample_rate")
    @classmethod
    def sentry_sample_rate_validator(cls, value: str) -> Optional[float]:
        """Check validity of `sentry_sample_rate` field.

        Args:
            value: sentry_sample_rate value

        Returns:
            float_value: float for sentry_sample_rate configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        float_value = float(value)
        if 0 <= float_value <= 1:
            return float_value
        raise ValueError("Value out of range.")

    @validator("webserver_timeout")
    @classmethod
    def webserver_timeout_validator(cls, value: str) -> Optional[float]:
        """Check validity of `webserver_timeout` field.

        Args:
            value: webserver_timeout value

        Returns:
            int: integer for webserver_timeout configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        int_value = int(value)
        if 60 <= int_value <= 300:
            return int_value
        raise ValueError("Value out of range.")

    @validator("screenshot_timeout")
    @classmethod
    def screenshot_timeout_validator(cls, value: str) -> int:
        """Check validity of `screenshot_timeout` field.

        Args:
            value: screenshot-timeout value

        Returns:
            Integer screenshot timeout in seconds

        Raises:
            ValueError: if the value is not positive
        """
        int_value = int(value)
        if int_value >= 1:
            return int_value
        raise ValueError("Value must be positive.")

    @validator("server_worker_amount")
    @classmethod
    def server_worker_amount_validator(cls, value: str) -> Optional[int]:
        """Check validity of `server_worker_amount` field.

        Args:
            value: server-worker-amount value

        Returns:
            int_value: integer for server-worker-amount configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        int_value = int(value)
        if 1 <= int_value <= 32:
            return int_value
        raise ValueError("Value out of range.")

    @validator("gunicorn_timeout")
    @classmethod
    def gunicorn_timeout_validator(cls, value: str) -> Optional[int]:
        """Check validity of `gunicorn_timeout` field.

        Args:
            value: gunicorn-timeout value

        Returns:
            int_value: integer for gunicorn-timeout configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        int_value = int(value)
        if 30 <= int_value <= 600:
            return int_value
        raise ValueError("Value out of range.")

    @validator("celery_worker_concurrency")
    @classmethod
    def celery_worker_concurrency_validator(cls, value: str) -> Optional[int]:
        """Check validity of `celery_worker_concurrency` field.

        Args:
            value: celery-worker-concurrency value

        Returns:
            int_value: integer for celery-worker-concurrency configuration

        Raises:
            ValueError: in the case when the value is out of range
        """
        int_value = int(value)
        if 0 <= int_value <= 128:
            return int_value
        raise ValueError("Value out of range.")

    @validator("feature_flags")
    @classmethod
    def feature_flags_validator(cls, value: str) -> Dict[str, bool]:
        """Check validity of `feature_flags` field.

        Args:
            value: feature flags value

        Returns:
            Dict[str, bool]: dictionary of enabled/disabled feature flags

        Raises:
            ValueError: in case the flag is not supported
        """
        ret = {}
        supported_flags = get_supported_feature_flags()
        unsupported_flags = []
        flags = value.split(",") if value else []
        for f in flags:
            name = f.strip(" !").upper()
            if name not in supported_flags:
                unsupported_flags.append(name)
            enabled = not f.strip().startswith("!")
            ret[name] = enabled

        if unsupported_flags:
            raise ValueError(f"{unsupported_flags} flags are not supported.")
        return ret

    @validator(
        "dashboard_size_limit",
        "max_content_length",
        "max_form_memory_size",
        "max_form_parts",
        "log_retention_days",
    )
    @classmethod
    def non_negative_number_validator(cls, value: str) -> Optional[int]:
        """Check validity of a passed number for non-negativity.

        Args:
            value: passed value

        Returns:
            Integer if value is non-negative
            None if value is None

        Raises:
            ValueError: in the case when the value is a negative number
        """
        if value is None:
            return None
        int_value = int(value)
        if int_value >= 0:
            return int_value
        raise ValueError("Value must be non-negative.")
