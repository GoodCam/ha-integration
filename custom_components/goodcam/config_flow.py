from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import FileSelector, FileSelectorConfig
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import (
    GoodcamApiClient,
    GoodcamAuthError,
    GoodcamConnectionError,
    GoodcamFirmwareRejectedError,
)
from .const import (
    DOMAIN,
    CONF_HOST,
    CONF_IP,
    CONF_PORT,
    CONF_ROOT,
    CONF_VERSION,
    CONF_USERNAME,
    CONF_PASSWORD,
    DEFAULT_PORT,
    DEFAULT_ROOT,
)
from .firmware import (
    FirmwareInfo,
    InvalidFirmwareError,
    is_compatible_update,
    read_firmware_info,
)


logger = logging.getLogger(__name__)

STEP_AUTH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

CONF_FIRMWARE = "firmware"

STEP_FIRMWARE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_FIRMWARE): FileSelector(FileSelectorConfig(accept="*/*")),
    }
)

# Seconds to wait for the camera to come back with the new firmware
FIRMWARE_RESTART_TIMEOUT = 300
FIRMWARE_POLL_INTERVAL = 5


class GoodcamConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._discovery_data: dict | None = None

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> GoodcamOptionsFlow:
        return GoodcamOptionsFlow()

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

    async def async_step_user(self, user_input=None) -> FlowResult:
        """Add a camera by its IP address or hostname."""
        errors = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            client = GoodcamApiClient(
                hass=self.hass,
                ip=host,
                port=port,
                root=DEFAULT_ROOT,
                username=user_input[CONF_USERNAME],
                password=user_input[CONF_PASSWORD],
            )

            try:
                await client.get_rtsp_url()
                info = await client.get_basic_info()
                network = await client.get_network_settings()
                interfaces = await client.get_network_interfaces()
            except GoodcamAuthError:
                errors["base"] = "invalid_auth"
            except GoodcamConnectionError as err:
                logger.debug("Cannot connect to %s:%s: %s", host, port, err)
                errors["base"] = "cannot_connect"
            else:
                mac = next(
                    (i["mac_address"] for i in interfaces or [] if i.get("mac_address")),
                    None,
                )
                if mac is None:
                    logger.debug("%s:%s reports no MAC address: %s", host, port, interfaces)
                    errors["base"] = "cannot_connect"
                else:
                    await self.async_set_unique_id(format_mac(mac))
                    self._abort_if_unique_id_configured(
                        updates={CONF_IP: host, CONF_PORT: port}
                    )

                    title = (network or {}).get("device_name") or "Goodcam Camera"
                    return self.async_create_entry(
                        title=title,
                        data={
                            "title": title,
                            CONF_HOST: host,
                            CONF_IP: host,
                            CONF_PORT: port,
                            CONF_ROOT: DEFAULT_ROOT,
                            CONF_VERSION: (info.get("firmware") or {}).get("version", "unknown"),
                            CONF_USERNAME: user_input[CONF_USERNAME],
                            CONF_PASSWORD: user_input[CONF_PASSWORD],
                        },
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(STEP_USER_SCHEMA, user_input or {}),
            errors=errors,
        )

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



def _read_uploaded_file(hass: HomeAssistant, file_id: str) -> bytes:
    with process_uploaded_file(hass, file_id) as path:
        return path.read_bytes()


class GoodcamOptionsFlow(config_entries.OptionsFlow):
    """Install a firmware file on the camera."""

    def __init__(self) -> None:
        self._firmware: bytes | None = None
        self._new: FirmwareInfo | None = None
        self._placeholders: dict[str, str] = {}
        self._install_task: asyncio.Task[str] | None = None
        self._progress_task: asyncio.Task | None = None

    def _client(self) -> GoodcamApiClient:
        data = self.config_entry.data
        return GoodcamApiClient(
            hass=self.hass,
            ip=data[CONF_IP],
            port=data[CONF_PORT],
            root=data[CONF_ROOT],
            username=data[CONF_USERNAME],
            password=data[CONF_PASSWORD],
        )

    async def async_step_init(self, user_input=None) -> FlowResult:
        """Ask for a firmware file and check it against the camera."""
        errors = {}
        placeholders = {"name": self.config_entry.title}

        if user_input is not None:
            firmware = await self.hass.async_add_executor_job(
                _read_uploaded_file, self.hass, user_input[CONF_FIRMWARE]
            )
            try:
                new = read_firmware_info(firmware)
                current = await self._client().get_firmware_info()
            except InvalidFirmwareError:
                errors["base"] = "invalid_firmware"
            except GoodcamAuthError:
                errors["base"] = "invalid_auth"
            except GoodcamConnectionError as err:
                logger.debug("Cannot read firmware info of %s: %s", self.config_entry.title, err)
                errors["base"] = "cannot_connect"
            else:
                placeholders.update(
                    current_version=current.get("version", "?"),
                    current_build=current.get("build", "?"),
                    new_version=new.version,
                    new_build=new.build,
                )
                errors = self._check_update(current, new)
                if not errors:
                    self._firmware = firmware
                    self._new = new
                    self._placeholders = placeholders
                    return await self.async_step_confirm()

        return self.async_show_form(
            step_id="init",
            data_schema=STEP_FIRMWARE_SCHEMA,
            description_placeholders=placeholders,
            errors=errors,
        )

    @staticmethod
    def _check_update(current: dict, new: FirmwareInfo) -> dict[str, str]:
        if current.get("board") != new.board:
            return {"base": "wrong_board"}
        try:
            compatible = is_compatible_update(current.get("version", ""), new.version)
        except ValueError:
            compatible = False
        if not compatible:
            return {"base": "factory_reset"}
        return {}

    async def async_step_confirm(self, user_input=None) -> FlowResult:
        """Show the versions and ask before flashing."""
        if user_input is not None:
            return await self.async_step_install()

        return self.async_show_form(
            step_id="confirm",
            description_placeholders=self._placeholders,
        )

    async def async_step_install(self, user_input=None) -> FlowResult:
        """Upload the firmware and wait for the camera to restart with it."""
        if self._install_task is None:
            # Not tied to the flow, so closing the dialog doesn't cut off an
            # upload that the camera is already writing to flash.
            self._install_task = self.hass.async_create_background_task(
                self._async_install(), f"goodcam firmware update {self.config_entry.title}"
            )
            self._progress_task = self.hass.async_create_task(
                asyncio.wait({self._install_task})
            )

        if not self._install_task.done():
            return self.async_show_progress(
                step_id="install",
                progress_action="install",
                progress_task=self._progress_task,
                description_placeholders=self._placeholders,
            )

        return self.async_show_progress_done(next_step_id="finish")

    async def async_step_finish(self, user_input=None) -> FlowResult:
        return self.async_abort(
            reason=self._install_task.result(),
            description_placeholders=self._placeholders,
        )

    async def _async_install(self) -> str:
        client = self._client()
        new = self._new
        firmware, self._firmware = self._firmware, None

        try:
            await client.update_firmware(firmware)
        except GoodcamAuthError:
            return "invalid_auth"
        except GoodcamFirmwareRejectedError as err:
            logger.warning("%s rejected the firmware: %s", self.config_entry.title, err)
            return "firmware_rejected"
        except GoodcamConnectionError as err:
            # The camera may restart before its reply arrives, so check below
            # whether the new firmware is running.
            logger.debug("Firmware upload to %s ended with: %s", self.config_entry.title, err)

        deadline = time.monotonic() + FIRMWARE_RESTART_TIMEOUT
        while time.monotonic() < deadline:
            await asyncio.sleep(FIRMWARE_POLL_INTERVAL)
            try:
                info = await client.get_firmware_info()
            except (GoodcamAuthError, GoodcamConnectionError):
                continue
            if info.get("version") == new.version and info.get("build") == new.build:
                self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
                return "firmware_updated"

        return "firmware_not_running"
