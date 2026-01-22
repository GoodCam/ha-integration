from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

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
    CONF_RTSP_URL,
)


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

        # Create stable unique_id from hostname (GCB84D4363D9B3.local -> GCB84D4363D9B3)
        if host:
            unique_id = host.removesuffix(".local")
        else:
            unique_id = ip or name

        await self.async_set_unique_id(str(unique_id))
        self._abort_if_unique_id_configured()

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

            ip = self._discovery_data[CONF_IP]
            port = self._discovery_data[CONF_PORT]
            root = self._discovery_data[CONF_ROOT]

            username = user_input[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]

            client = GoodcamApiClient(
                hass=self.hass,
                ip=ip,
                port=port,
                root=root,
                username=username,
                password=password,
            )

            try:
                rtsp_url = await client.get_rtsp_url()
            except GoodcamAuthError:
                errors["base"] = "invalid_auth"
            except GoodcamConnectionError as e:
                errors["base"] = f"cannot_connect ({e})"
            else:
                # Save credentials + fetched RTSP in the entry
                data = {
                    **self._discovery_data,
                    CONF_USERNAME: username,
                    CONF_PASSWORD: password,
                    CONF_RTSP_URL: rtsp_url,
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

