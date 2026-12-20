from __future__ import annotations

import json
from dataclasses import dataclass


class InvalidFirmwareError(Exception):
    pass


@dataclass(frozen=True)
class FirmwareInfo:
    board: str
    version: str
    build: str


def parse_version(version: str) -> tuple[int, int, int]:
    parts = version.split(".")
    if len(parts) != 3:
        raise ValueError(f"Invalid version {version!r}")
    major, minor, patch = (int(part) for part in parts)
    return major, minor, patch


def read_firmware_info(firmware: bytes) -> FirmwareInfo:
    """Read the metadata header of a Goodcam firmware image.

    The image starts with a big-endian u32 length followed by a JSON object
    with the board, version and build of the firmware.
    """
    if len(firmware) < 4:
        raise InvalidFirmwareError
    size = int.from_bytes(firmware[:4], "big")
    if size > 0x10000 or len(firmware) < 4 + size:
        raise InvalidFirmwareError

    try:
        metadata = json.loads(firmware[4 : 4 + size])
        info = FirmwareInfo(
            board=metadata["board"],
            version=metadata["version"],
            build=metadata["build"],
        )
        parse_version(info.version)
    except (ValueError, TypeError, KeyError) as err:
        raise InvalidFirmwareError from err

    return info


def is_compatible_update(current: str, new: str) -> bool:
    """Return False if the camera would factory reset itself on this update.

    Mirrors Version::is_compatible_update in goodcam-server.
    """
    cur_major, cur_minor, cur_patch = parse_version(current)
    new_major, new_minor, new_patch = parse_version(new)

    if cur_major == 0:
        return new_major == 0 and cur_minor == new_minor and cur_patch <= new_patch
    return cur_major == new_major and cur_minor <= new_minor
