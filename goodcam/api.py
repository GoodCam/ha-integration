from __future__ import annotations
import logging

from dataclasses import dataclass
from urllib.parse import quote, urlsplit, urlunsplit

from aiohttp import ClientError
from aiohttp import ClientSession, ClientTimeout, DigestAuthMiddleware

from homeassistant.core import HomeAssistant


logger = logging.getLogger(__name__)

TIMEOUT = ClientTimeout(total=10)

class GoodcamAuthError(Exception):
    pass


class GoodcamConnectionError(Exception):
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
        url = f"{self.base_url}{path.lstrip('/')}"
        digest_auth = DigestAuthMiddleware(self.username, self.password)

        try:
          async with ClientSession(middlewares=(digest_auth,), timeout=TIMEOUT) as session:
            async with session.get(url) as resp:
                # Auth failures
                if resp.status in (401, 403):
                    raise GoodcamAuthError()

                if resp.status != 200:
                    raise GoodcamConnectionError(f"HTTP {resp.status} for {url}")

                return await resp.json()

        except GoodcamAuthError:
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
        logger.info("Streams response: %s", data)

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

    async def get_firmware_info(self) -> dict:
        """Fetch firmware information (board, version, build)."""
        data = await self._get_json("/v1/")
        return data.get("firmware") or {}
