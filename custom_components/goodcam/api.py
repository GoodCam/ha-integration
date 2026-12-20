from __future__ import annotations
import logging

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote, urlsplit, urlunsplit

from aiohttp import ClientError, WSMsgType, WSServerHandshakeError
from aiohttp import ClientSession, ClientTimeout, DigestAuthMiddleware

from homeassistant.core import HomeAssistant


logger = logging.getLogger(__name__)

TIMEOUT = ClientTimeout(total=10)

# Uploading and flashing firmware can take minutes
FIRMWARE_UPLOAD_TIMEOUT = ClientTimeout(total=600)

# The camera sends a motion detection update every 200 ms
MOTION_STREAM_TIMEOUT = 5

class GoodcamAuthError(Exception):
    pass


class GoodcamConnectionError(Exception):
    pass


class GoodcamFirmwareRejectedError(Exception):
    pass


class GoodcamNotSupportedError(GoodcamConnectionError):
    pass

def _inject_rtsp_credentials(rtsp_url: str, username: str, password: str) -> str:
    """
    Many RTSP clients (FFmpeg/HA stream) work best if credentials are in the URL.
    If the URL already contains userinfo, keep it unchanged.
    """
    parts = urlsplit(rtsp_url)

    # If creds already exist, don't touch it
    if parts.username or parts.password:
        return rtsp_url

    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port else ""
    netloc = f"{quote(username, safe='')}:{quote(password, safe='')}@{host}{port}"

    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))

@dataclass
class GoodcamApiClient:
    hass: HomeAssistant
    ip: str
    port: int
    root: str
    username: str
    password: str

    @property
    def base_url(self) -> str:
        root = self.root
        if not root.startswith("/"):
            root = "/" + root
        if not root.endswith("/"):
            root = root + "/"
        return f"http://{self.ip}:{self.port}{root}"

    async def _get_json(self, path: str) -> dict:
        """GET + Digest auth + JSON response."""
        return await self._request_json("GET", path)

    async def _request_json(self, method: str, path: str, json: dict | None = None) -> dict:
        """Request + Digest auth + JSON response."""
        url = f"{self.base_url}{path.lstrip('/')}"
        digest_auth = DigestAuthMiddleware(self.username, self.password)

        try:
          async with ClientSession(middlewares=(digest_auth,), timeout=TIMEOUT) as session:
            async with session.request(method, url, json=json) as resp:
                # Auth failures
                if resp.status in (401, 403):
                    raise GoodcamAuthError()

                if resp.status == 501:
                    raise GoodcamNotSupportedError(f"HTTP 501 for {url}")

                if resp.status == 204:
                    return None

                if resp.status != 200:
                    raise GoodcamConnectionError(f"HTTP {resp.status} for {url}")

                return await resp.json()

        except (GoodcamAuthError, GoodcamNotSupportedError):
            raise
        except TimeoutError as e:
            raise GoodcamConnectionError(f"Timeout fetching {url}") from e
        except ClientError as e:
            raise GoodcamConnectionError(str(e)) from e
        except Exception as e:
            raise GoodcamConnectionError(str(e)) from e

    async def get_rtsp_url(self) -> str:
        """
        Fetch RTSP stream info using Goodcam API.
        """

        data = await self._get_json("/v1/streams/")
        logger.debug("Streams response: %s", data)

        if not isinstance(data, list) or not data:
            raise GoodcamConnectionError("Streams endpoint returned empty or invalid list")

        first_stream = data[0]
        urls = first_stream.get("urls", [])
        if not isinstance(urls, list) or not urls:
            raise GoodcamConnectionError("No urls[] found in first stream object")

        rtsp_url = None
        for item in urls:
            if item.get("format") == "rtsp" and item.get("url"):
                rtsp_url = item["url"]
                break

        if not rtsp_url:
            raise GoodcamConnectionError("No RTSP URL found in first stream urls[]")

        # Optional but recommended (helps HA/FFmpeg)
        rtsp_url = _inject_rtsp_credentials(rtsp_url, self.username, self.password)

        return rtsp_url

    async def get_basic_info(self) -> dict:
        """Fetch basic device info (firmware, features, ...)."""
        return await self._get_json("/v1/")

    async def get_network_settings(self) -> dict:
        """Fetch general network settings, e.g. the device name."""
        return await self._get_json("/v1/network/")

    async def get_network_interfaces(self) -> list[dict]:
        """List network interfaces with their MAC addresses."""
        return await self._get_json("/v1/network/interfaces/")

    async def get_sd_cards(self) -> list[dict]:
        """List inserted SD cards with their capacity and free space."""
        return await self._get_json("/v1/storage/sd-card/")

    async def get_recordings(self) -> list[dict]:
        """List recordings with their settings and status."""
        return await self._get_json("/v1/recordings/")

    async def set_recording_enabled(self, recording_id: str, enabled: bool) -> dict:
        """Enable or disable a recording and return its updated info."""
        return await self._request_json(
            "PUT", f"/v1/recordings/{recording_id}/", {"enabled": enabled}
        )

    async def get_exposure_info(self) -> dict:
        """Fetch the current exposure state, e.g. whether night mode is active."""
        return await self._get_json("/v1/exposure/")

    async def get_exposure_settings(self) -> dict:
        """Fetch the night mode and WDR settings."""
        return await self._get_json("/v1/exposure/settings/")

    async def update_exposure_settings(self, settings: dict) -> dict:
        """Change some exposure settings and return all of them."""
        return await self._request_json("PUT", "/v1/exposure/settings/", settings)

    async def reboot(self) -> None:
        """Restart the camera."""
        await self._request_json("POST", "/v1/reboot/")

    async def get_firmware_info(self) -> dict:
        """Fetch the board, version and build of the running firmware."""
        return await self._get_json("/v1/firmware/")

    async def update_firmware(self, firmware: bytes) -> None:
        """Upload a firmware image. The camera flashes it and restarts."""
        url = f"{self.base_url}v1/firmware/"
        digest_auth = DigestAuthMiddleware(self.username, self.password)

        try:
            async with ClientSession(
                middlewares=(digest_auth,), timeout=FIRMWARE_UPLOAD_TIMEOUT
            ) as session:
                # Authenticate with a small request first, so the image is
                # sent only once instead of again after the Digest challenge.
                async with session.get(url) as resp:
                    if resp.status in (401, 403):
                        raise GoodcamAuthError()

                async with session.post(
                    url,
                    data=firmware,
                    headers={"Content-Type": "application/octet-stream"},
                ) as resp:
                    if resp.status in (401, 403):
                        raise GoodcamAuthError()
                    if resp.status == 400:
                        raise GoodcamFirmwareRejectedError(await resp.text())
                    if resp.status != 204:
                        raise GoodcamConnectionError(f"HTTP {resp.status} for {url}")

        except TimeoutError as e:
            raise GoodcamConnectionError(f"Timeout uploading firmware to {url}") from e
        except ClientError as e:
            raise GoodcamConnectionError(str(e)) from e

    async def watch_motion(
        self,
        on_connected: Callable[[], None],
        on_motion: Callable[[bool], None],
    ) -> None:
        """Stream motion detection results until the connection fails."""
        url = f"{self.base_url}v1/motion-detection/stream/"
        digest_auth = DigestAuthMiddleware(self.username, self.password)

        try:
            async with ClientSession(middlewares=(digest_auth,), timeout=TIMEOUT) as session:
                async with session.ws_connect(url) as ws:
                    on_connected()
                    while True:
                        msg = await ws.receive(timeout=MOTION_STREAM_TIMEOUT)
                        if msg.type != WSMsgType.TEXT:
                            raise GoodcamConnectionError(
                                f"Motion stream closed ({msg.type.name})"
                            )
                        on_motion(bool(msg.json().get("regions")))

        except WSServerHandshakeError as e:
            if e.status in (401, 403):
                raise GoodcamAuthError() from e
            raise GoodcamConnectionError(f"HTTP {e.status} for {url}") from e
        except TimeoutError as e:
            raise GoodcamConnectionError(f"Timeout reading {url}") from e
        except (ClientError, ValueError) as e:
            raise GoodcamConnectionError(str(e)) from e
