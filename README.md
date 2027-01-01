# Rhythm Pro BLE

Control supported Rhythm Pro Bluetooth LED strips from Home Assistant. The integration creates a light entity with power, static RGB color, and brightness controls. It uses Home Assistant Bluetooth and sends commands locally via BLE. The entity displays the last successfully sent settings. Changes made outside Home Assistant can leave the displayed state out of sync.

![Rhythm Pro BLE icon](custom_components/rhythm_pro_ble/brand/icon.png)

## Install

Requires Home Assistant **2026.12.3** or later and a connectable Bluetooth adapter or proxy in range of the strip. Tested with a Rhythm Pro controller advertised as **TAPE LIGHTS**.

1. In **Settings → Marketplace → Add from link**, enter `rezaadrianh/rhythm-pro-ble` and choose **Integration**. Sign in to GitHub within Home Assistant if prompted.
2. Open **Rhythm Pro BLE**, install it, then restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and select **Rhythm Pro BLE**.
4. Select **Scan for Rhythm Pro devices** and choose your strip from the list. Home Assistant shows available controllers seen by a connectable Bluetooth adapter or proxy. If your strip does not appear, check that it is powered and disconnect the phone app, then scan again. You can also select **Enter Bluetooth address** and enter an address like `AA:BB:CC:DD:EE:FF`.

In HACS, use **Custom repositories** to add the same repository as an **Integration**, then download and restart. For manual installation, copy the `custom_components/rhythm_pro_ble/` directory into `custom_components/` in your Home Assistant configuration and restart. If the integration was previously configured, keep the existing entry.

## Use in Home Assistant

Open the new **Rhythm Pro** light entity to turn it on or off, pick a static color, or change brightness. For automations and scripts, use the built-in `light.turn_on` and `light.turn_off` actions with your entity ID.

```yaml
action: light.turn_on
target:
  entity_id: light.rhythm_pro
data:
  rgb_color: [255, 165, 0]
  brightness_pct: 30
```

```yaml
action: light.turn_off
target:
  entity_id: light.rhythm_pro
```

Brightness scales the selected RGB values using the same curve as the controller's static color mode. A setting of zero turns the light off.

The first command after a pause may take a few seconds to connect. The integration reuses the BLE connection for 30 seconds after each command. While connecting, it combines slider changes into the latest requested color and brightness. If you want to switch to the phone app, stop sending commands from Home Assistant and wait 30 seconds.

## Troubleshooting

- Check that the strip is powered, the BLE address matches, and Home Assistant has a connectable Bluetooth adapter or proxy within range.
- If the connection fails while the phone app is connected, disconnect the phone app and retry from Home Assistant.
- For support, open an issue with the Home Assistant version, controller model, the action you tried, and relevant logs with private data removed.

[Panduan bahasa Indonesia](docs/panduan.md) · [MIT license](LICENSE)
