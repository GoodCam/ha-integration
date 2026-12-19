from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.device_registry import format_mac

from .api import GoodcamApiClient, GoodcamAuthError, GoodcamConnectionError
from .const import (
    DOMAIN,
    CONF_HOST,
    CONF_IP,
    CONF_PORT,
    CONF_ROOT,
    CONF_VERSION,
    CONF_USERNAME,
    CONF_PASSWORD,
)


logger = logging.getLogger(__name__)

STEP_AUTH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


class GoodcamConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._discovery_data: dict | None = None

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> FlowResult:
        """Triggered automatically by mDNS discovery."""
        name = (discovery_info.name or "Goodcam Camera").removesuffix("._goodcam._tcp.local.")
        host = discovery_info.host
        ip = str(discovery_info.ip_address) if discovery_info.ip_address else None
        port = discovery_info.port

        # properties is a dict[str, str] in most cases (decoded TXT)
        props = discovery_info.properties or {}

        root = props.get("root", "/api/")
        version = props.get("version", "unknown")

        # Hostname is "GC" + MAC address (GCB84D4363D9B3.local. -> b8:4d:43:63:d9:b3)
        mac = discovery_info.hostname.removesuffix(".local.").removeprefix("GC")

        await self.async_set_unique_id(format_mac(mac))
        self._abort_if_unique_id_configured(updates={CONF_IP: ip})

        self._discovery_data = {
            "title": name,
            CONF_HOST: host,
            CONF_IP: ip,
            CONF_PORT: port,
            CONF_ROOT: root,
            CONF_VERSION: version,
        }

        # This makes the integration show up nicely in the UI
        self.context["title_placeholders"] = {"name": name}

        # Go ask for username/password
        return await self.async_step_auth()

    async def async_step_auth(self, user_input=None) -> FlowResult:
        """Ask user for credentials and test them."""
        errors = {}

        if user_input is not None:
            assert self._discovery_data is not None

            username = user_input[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]

            errors = await self._async_validate_credentials(
                self._discovery_data, username, password
            )
            if not errors:
                # Save credentials in the entry
                data = {
                    **self._discovery_data,
                    CONF_USERNAME: username,
                    CONF_PASSWORD: password,
                }

                return self.async_create_entry(
                    title=self._discovery_data["title"],
                    data=data,
                )

        return self.async_show_form(
            step_id="auth",
            data_schema=STEP_AUTH_SCHEMA,
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> FlowResult:
        """Triggered when the camera rejects the stored credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None) -> FlowResult:
        """Ask user for new credentials and test them."""
        reauth_entry = self._get_reauth_entry()
        errors = {}

        if user_input is not None:
            errors = await self._async_validate_credentials(
                reauth_entry.data,
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    reauth_entry, data_updates=user_input
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                STEP_AUTH_SCHEMA, {CONF_USERNAME: reauth_entry.data[CONF_USERNAME]}
            ),
            description_placeholders={"name": reauth_entry.title},
            errors=errors,
        )

    async def _async_validate_credentials(
        self, data: Mapping[str, Any], username: str, password: str
    ) -> dict[str, str]:
        """Log in to the camera and return form errors, if any."""
        client = GoodcamApiClient(
            hass=self.hass,
            ip=data[CONF_IP],
            port=data[CONF_PORT],
            root=data[CONF_ROOT],
            username=username,
            password=password,
        )

        try:
            await client.get_rtsp_url()
        except GoodcamAuthError:
            return {"base": "invalid_auth"}
        except GoodcamConnectionError as err:
            logger.debug("Cannot connect to %s:%s: %s", data[CONF_IP], data[CONF_PORT], err)
            return {"base": "cannot_connect"}

        return {}

