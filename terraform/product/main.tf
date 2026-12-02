# Copyright 2025 Canonical Ltd.
# See LICENSE file for licensing details.

### SIGNING KEYS: one secret shared by the Superset applications

resource "random_password" "secret_key" {
  length  = 32
  special = false
}

resource "random_password" "async_queries_jwt" {
  length  = 64
  special = false
}

resource "juju_secret" "signing_keys" {
  model_uuid = var.model_uuid
  name       = "superset-signing-keys"
  info       = "Session and asynchronous query signing keys for Superset."
  value = {
    "secret-key"        = local.secret_key
    "async-queries-jwt" = local.async_queries_jwt
  }
}

resource "juju_access_secret" "signing_keys" {
  model_uuid   = var.model_uuid
  applications = local.superset_app_names
  secret_id    = juju_secret.signing_keys.secret_id
}

### SUPERSET: one charm, three applications, plus mcp when `superset_mcp` is set

module "superset_ui" {
  source = "../charm"

  app_name    = var.superset_ui.app_name
  model_uuid  = var.model_uuid
  channel     = var.superset.channel
  revision    = var.superset.revision
  base        = var.superset.base
  config      = local.ui_config
  constraints = var.superset.constraints
  resources   = var.superset.resources
  units       = var.superset_ui.units
}

module "superset_worker" {
  source = "../charm"

  app_name    = var.superset_worker.app_name
  model_uuid  = var.model_uuid
  channel     = var.superset.channel
  revision    = var.superset.revision
  base        = var.superset.base
  config      = local.worker_config
  constraints = var.superset.constraints
  resources   = var.superset.resources
  units       = var.superset_worker.units
}

module "superset_beat" {
  source = "../charm"

  app_name    = var.superset_beat.app_name
  model_uuid  = var.model_uuid
  channel     = var.superset.channel
  revision    = var.superset.revision
  base        = var.superset.base
  config      = local.beat_config
  constraints = var.superset.constraints
  resources   = var.superset.resources
  units       = 1
}

module "superset_mcp" {
  count  = local.enable_mcp ? 1 : 0
  source = "../charm"

  app_name    = var.superset_mcp.app_name
  model_uuid  = var.model_uuid
  channel     = var.superset.channel
  revision    = var.superset.revision
  base        = var.superset.base
  config      = local.mcp_config
  constraints = var.superset.constraints
  resources   = var.superset.resources
  units       = var.superset_mcp.units
}

### DEPENDENCIES: deployed in-module unless an external offer is supplied

module "postgresql" {
  count  = local.deploy_postgresql ? 1 : 0
  source = "git::https://github.com/canonical/postgresql-k8s-operator//terraform?ref=v16/1.194.0"

  juju_model         = var.model_uuid
  app_name           = var.postgresql.app_name
  channel            = var.postgresql.channel
  revision           = var.postgresql.revision
  base               = var.postgresql.base
  constraints        = var.postgresql.constraints
  config             = var.postgresql.config
  resources          = var.postgresql.resources
  storage_directives = var.postgresql.storage_directives
  units              = var.postgresql.units
}

module "valkey" {
  count  = local.deploy_valkey ? 1 : 0
  source = "git::https://github.com/canonical/valkey-operator//terraform/charm?ref=v9/1.41.0"

  model_uuid         = var.model_uuid
  app_name           = var.valkey.app_name
  channel            = var.valkey.channel
  revision           = var.valkey.revision
  base               = var.valkey.base
  constraints        = var.valkey.constraints
  config             = var.valkey.config
  resources          = var.valkey.resources
  storage_directives = var.valkey.storage_directives
  units              = var.valkey.units
  trust              = true
}

### INGRESS + TLS

module "traefik" {
  source = "git::https://github.com/canonical/traefik-k8s-operator//terraform?ref=traefik-k8s-rev452"

  model_uuid         = var.model_uuid
  app_name           = var.traefik.app_name
  channel            = var.traefik.channel
  revision           = var.traefik.revision
  base               = var.traefik.base
  constraints        = var.traefik.constraints
  config             = local.traefik_config
  resources          = var.traefik.resources
  storage_directives = var.traefik.storage_directives
  units              = var.traefik.units
}

module "self_signed_certificates" {
  source = "git::https://github.com/canonical/self-signed-certificates-operator//terraform?ref=e7527a7"

  model_uuid  = var.model_uuid
  app_name    = var.self_signed_certificates.app_name
  channel     = var.self_signed_certificates.channel
  revision    = var.self_signed_certificates.revision
  base        = var.self_signed_certificates.base
  constraints = var.self_signed_certificates.constraints
  config      = var.self_signed_certificates.config
  units       = var.self_signed_certificates.units
}

### SSO (optional): external IdP integrator related to the UI over the `oauth` interface

module "oauth_external_idp_integrator" {
  count  = local.enable_sso ? 1 : 0
  source = "./modules/oauth-external-idp-integrator"

  model_uuid  = var.model_uuid
  app_name    = var.oauth_external_idp_integrator_charm.app_name
  channel     = var.oauth_external_idp_integrator_charm.channel
  revision    = var.oauth_external_idp_integrator_charm.revision
  base        = var.oauth_external_idp_integrator_charm.base
  constraints = var.oauth_external_idp_integrator_charm.constraints
  units       = var.oauth_external_idp_integrator_charm.units
  config      = local.oauth_charm_config
}

### MCP SSO (optional): a second external IdP integrator related to mcp over the `oauth` interface
#
# A separate instance is needed because the integrator's `oauth` endpoint takes a single relation
# and the UI's instance already uses it.

module "mcp_oauth_external_idp_integrator" {
  count  = local.enable_mcp_sso ? 1 : 0
  source = "./modules/oauth-external-idp-integrator"

  model_uuid  = var.model_uuid
  app_name    = var.mcp_oauth_external_idp_integrator_charm.app_name
  channel     = var.mcp_oauth_external_idp_integrator_charm.channel
  revision    = var.mcp_oauth_external_idp_integrator_charm.revision
  base        = var.mcp_oauth_external_idp_integrator_charm.base
  constraints = var.mcp_oauth_external_idp_integrator_charm.constraints
  units       = var.mcp_oauth_external_idp_integrator_charm.units
  config      = local.mcp_oauth_charm_config
}

### ALERTS AND REPORTS (optional): SMTP relay related to every Superset application

module "smtp_integrator" {
  count  = local.enable_smtp ? 1 : 0
  source = "./modules/smtp-integrator"

  model_uuid  = var.model_uuid
  app_name    = var.smtp_integrator_charm.app_name
  channel     = var.smtp_integrator_charm.channel
  revision    = var.smtp_integrator_charm.revision
  base        = var.smtp_integrator_charm.base
  constraints = var.smtp_integrator_charm.constraints
  units       = var.smtp_integrator_charm.units
  config      = local.smtp_charm_config
}

resource "juju_secret" "smtp_password" {
  count      = local.enable_smtp ? 1 : 0
  model_uuid = var.model_uuid
  name       = "superset-smtp-password"
  info       = "SMTP AUTH password for the relay Superset sends alerts and reports through."
  value = {
    password = var.smtp_integrator_config.password
  }
}

# The relay publishes this secret's ID on the `smtp` relation but cannot grant a secret it does not
# own, so the Superset applications that read the password from it are granted it here too.
resource "juju_access_secret" "smtp_password" {
  count        = local.enable_smtp ? 1 : 0
  model_uuid   = var.model_uuid
  applications = concat([module.smtp_integrator[0].application.name], local.superset_app_names)
  secret_id    = juju_secret.smtp_password[0].secret_id
}

### INTEGRATIONS: every Superset application to PostgreSQL and to Valkey
#
# No ordering is imposed between the applications. Only the UI application migrates the metadata
# database; the worker, the beat scheduler and mcp report `waiting for the UI to initialise the
# database` and are released by the following update-status.

resource "juju_integration" "superset_postgresql" {
  for_each = local.superset_requires

  model_uuid = var.model_uuid

  application {
    name     = each.value.postgresql_db.name
    endpoint = each.value.postgresql_db.endpoint
  }

  application {
    name      = local.deploy_postgresql ? module.postgresql[0].application_name : null
    endpoint  = local.deploy_postgresql ? module.postgresql[0].provides.database : null
    offer_url = local.deploy_postgresql ? null : var.database_offer_url
  }
}

resource "juju_integration" "superset_valkey" {
  for_each = local.superset_requires

  model_uuid = var.model_uuid

  application {
    name     = each.value.valkey.name
    endpoint = each.value.valkey.endpoint
  }

  application {
    name      = local.deploy_valkey ? module.valkey[0].provides.valkey_client.name : null
    endpoint  = local.deploy_valkey ? module.valkey[0].provides.valkey_client.endpoint : null
    offer_url = local.deploy_valkey ? null : var.valkey_offer_url
  }
}

### INTEGRATIONS: the UI and mcp to ingress, and ingress to TLS
#
# Only the UI and mcp hold an ingress relation. The worker and the beat scheduler serve no HTTP.

resource "juju_integration" "superset_ingress" {
  model_uuid = var.model_uuid

  application {
    name     = module.superset_ui.requires.ingress.name
    endpoint = module.superset_ui.requires.ingress.endpoint
  }

  application {
    name     = module.traefik.application.name
    endpoint = module.traefik.provides.ingress
  }
}

resource "juju_integration" "mcp_ingress" {
  count = local.enable_mcp ? 1 : 0

  model_uuid = var.model_uuid

  application {
    name     = module.superset_mcp[0].requires.ingress.name
    endpoint = module.superset_mcp[0].requires.ingress.endpoint
  }

  application {
    name     = module.traefik.application.name
    endpoint = module.traefik.provides.ingress
  }
}

resource "juju_integration" "traefik_certificates" {
  model_uuid = var.model_uuid

  application {
    name     = module.traefik.application.name
    endpoint = module.traefik.requires.certificates
  }

  application {
    name     = module.self_signed_certificates.app_name
    endpoint = module.self_signed_certificates.provides.certificates
  }
}

# The Superset applications reach Valkey with a password, so an in-module Valkey serves them over TLS
# with a certificate from the same self-signed CA. The charm reads the CA from the relation.
resource "juju_integration" "valkey_certificates" {
  count = local.deploy_valkey ? 1 : 0

  model_uuid = var.model_uuid

  application {
    name     = module.valkey[0].requires.client_certificates.name
    endpoint = module.valkey[0].requires.client_certificates.endpoint
  }

  application {
    name     = module.self_signed_certificates.app_name
    endpoint = module.self_signed_certificates.provides.certificates
  }
}

### INTEGRATIONS: optional relations

resource "juju_integration" "superset_oauth" {
  count = local.enable_sso ? 1 : 0

  model_uuid = var.model_uuid

  application {
    name     = module.superset_ui.requires.oauth.name
    endpoint = module.superset_ui.requires.oauth.endpoint
  }

  application {
    name     = module.oauth_external_idp_integrator[0].provides.oauth.name
    endpoint = module.oauth_external_idp_integrator[0].provides.oauth.endpoint
  }
}

resource "juju_integration" "mcp_oauth" {
  count = local.enable_mcp_sso ? 1 : 0

  model_uuid = var.model_uuid

  application {
    name     = module.superset_mcp[0].requires.oauth.name
    endpoint = module.superset_mcp[0].requires.oauth.endpoint
  }

  application {
    name     = module.mcp_oauth_external_idp_integrator[0].provides.oauth.name
    endpoint = module.mcp_oauth_external_idp_integrator[0].provides.oauth.endpoint
  }
}

# The `smtp` endpoint is declared on the charm as a whole and `ALERT_REPORTS` is checked per
# application, so every application is related: the UI offers alerts and reports, the worker
# delivers them, the beat scheduler dispatches them, and mcp is related because the charm blocks it
# on the flag too. The relay reads its password secret only on
# config-changed and on relation-created, so relating after the grant is what lets it recover when
# its first config-changed ran before the grant existed.
resource "juju_integration" "superset_smtp" {
  for_each = local.enable_smtp ? local.superset_requires : {}

  model_uuid = var.model_uuid

  application {
    name     = each.value.smtp.name
    endpoint = each.value.smtp.endpoint
  }

  application {
    name     = module.smtp_integrator[0].provides.smtp.name
    endpoint = module.smtp_integrator[0].provides.smtp.endpoint
  }

  depends_on = [juju_access_secret.smtp_password]
}

resource "juju_integration" "superset_trino_catalog" {
  count = local.enable_trino ? 1 : 0

  model_uuid = var.model_uuid

  application {
    name     = module.superset_ui.requires.trino_catalog.name
    endpoint = module.superset_ui.requires.trino_catalog.endpoint
  }

  application {
    offer_url = var.trino_catalog_offer_url
  }
}

### METADATA

resource "time_static" "deployed_at" {}

resource "time_static" "updated_at" {
  triggers = {
    superset_channel  = var.superset.channel
    superset_revision = tostring(coalesce(var.superset.revision, 0))
    superset_config   = jsonencode(var.superset.config)
    ui_config         = jsonencode(var.superset_ui)
    worker_config     = jsonencode(var.superset_worker)
    beat_config       = jsonencode(var.superset_beat)
    mcp_config        = jsonencode(var.superset_mcp)
    external_hostname = var.external_hostname
    enable_sso        = tostring(local.enable_sso)
    enable_mcp_sso    = tostring(local.enable_mcp_sso)
    enable_smtp       = tostring(local.enable_smtp)
  }
}
