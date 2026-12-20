# Goodcam for Home Assistant

A Home Assistant integration for Goodcam IP cameras. It discovers cameras on
your local network and talks to them directly through the camera's REST API.
No cloud account is needed.

## Features

Every camera gets:

- **Camera**: live view through the camera's RTSP stream, plus snapshots
- **Night mode**: select between auto, on and off
- **Night mode active**: whether the camera is in night mode right now
- **WDR**: turn wide dynamic range on or off
- **Restart**: restart the camera
- **Firmware update from a file**: see [Updating the firmware](#updating-the-firmware)

Depending on what the camera supports:

- **Motion**: turns on as soon as the camera detects motion (cameras with motion
  detection)
- **SD card free space** and **SD card size** (cameras with storage)
- **Recording** switch and **Recording status** for each recording set up on the
  camera (cameras with recording)

The integration is translated into English and Czech.

## Requirements

- Home Assistant 2026.12 or newer
- A Goodcam camera that Home Assistant can reach over the network
- The camera's username and password

## Installation

### Marketplace

1. Go to **Settings → Marketplace** and select **Add from link** in the top
   right corner.
2. Enter `https://github.com/GoodCam/ha-integration` and select **Add**.
3. Install **Goodcam** and restart Home Assistant.

### Manual

Copy the `custom_components/goodcam` folder into the `custom_components` folder
of your Home Assistant configuration, then restart Home Assistant.

## Setup

After the restart, Home Assistant discovers Goodcam cameras on your network and
shows them under **Settings → Devices & services → Discovered**. Click
**Add**, then enter the camera's username and password.

To add a camera that isn't discovered, for example one on a different subnet,
go to **Settings → Devices & services**, click **Add integration** and choose
**Goodcam**. Enter the camera's IP address or hostname, port (80 unless you
changed it), username and password.

When the camera's IP address changes, Home Assistant picks up the new address
automatically. If the password changes, Home Assistant asks you to log in to
the camera again.

## Updating the firmware

Open **Settings → Devices & services → Goodcam**, find the camera and click
**Configure**. Choose the firmware file. Home Assistant checks the file before
uploading it and shows the current and new version for you to confirm.

For safety, Home Assistant refuses:

- files that aren't Goodcam firmware
- firmware for a different camera model
- updates that would reset the camera to factory defaults: a major version
  change (for example 1.x to 2.x) or a downgrade to a lower minor version (for
  example 1.20 to 1.19). On 0.x firmware, only patch upgrades within the same
  minor version are allowed (for example 0.5.1 to 0.5.2, but not 0.5.2 to
  0.6.0)

The camera restarts after the update. Don't unplug the camera or restart Home
Assistant until the update finishes; an interrupted update can permanently
damage the camera.

## Tips

- **Upside-down image**: open the camera entity's settings and set **Camera
  stream orientation** to rotate the image. The camera itself can't flip the
  image.
- **Recording**: the switch turns an existing recording on or off. Set up
  recordings in the Goodcam app first; the switch appears within a minute.

## Troubleshooting

To see what the integration is doing, enable debug logging in
`configuration.yaml` and restart Home Assistant:

```yaml
logger:
  logs:
    custom_components.goodcam: debug
```

Report problems at https://github.com/GoodCam/ha-integration/issues.

## License

[MIT](LICENSE)
