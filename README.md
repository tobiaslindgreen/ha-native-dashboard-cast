# Native Dashboard Cast

Keep a webpage on your Nest Hub or other Google Cast display. The integration uses [catt](https://github.com/skorokithakis/catt) to send your webpage URL to DashCast. Local HTTP URLs such as `http://192.168.86.99` and HTTPS URLs are accepted. Enter the webpage URL in Home Assistant. The integration does not need a developer account, a custom receiver, Lovelace, or a Home Assistant access token.

## Install

1. Set up [Google Cast](https://www.home-assistant.io/integrations/cast/) and verify that the display appears as a `media_player` entity.
2. In HACS, choose **Custom repositories** from the menu. Add `https://github.com/tobiaslindgreen/ha-native-dashboard-cast` as an **Integration**.
3. Download **Native Dashboard Cast** and restart Home Assistant. For manual installation, copy `custom_components/native_dashboard_cast` into your Home Assistant `custom_components` folder before restarting.
4. Go to **Settings → Devices & services → Add integration → Native Dashboard Cast → Add a display**. Select your player, then enter the webpage URL. The optional Cast device IP is the address of the Hub. Setting it lets catt contact the Hub without discovering it by name.
5. Turn off other automations that send dashboards to the same display. If a cast session is already running on the display, end it so the schedule can take over.

The minimum Home Assistant version is 2026.11.0. Home Assistant installs catt 0.13.3 as an integration dependency. The integration starts catt using the same Python executable that runs Home Assistant, so you do not need a `catt` command on the system path.

### Upgrading

For 0.2.0 entries, the integration keeps existing webpage URLs and schedules and removes the App ID field. For 0.1.0 entries, open **Configure** on each display and add a webpage URL. Existing display entries and global settings are kept. For YAML users, update your YAML to the example below before restarting.

## Check your Nest Hub

Make sure the Hub can reach the webpage address. The diagnostic sensor shows when a cast is starting, when the DashCast app is detected and when a retry is scheduled. A Cast app status does not confirm that the page loaded. Check the physical screen and the Nginx access log to confirm rendering.

If you see `retrying`, check the Home Assistant logs for the last line reported by catt. If catt cannot find your device by name, set the Hub's IP under **Configure → Change Cast device IP address**. The webpage and Hub may have different IP addresses. If your device or firmware no longer supports the DashCast app, this integration cannot restore that support.

If the webpage itself calls the Home Assistant API, keep the page's existing authentication. Do not put an access token in the URL or in frontend code served to the Hub. Keep it on your server.

## Schedules and controls

Add one entry per display. Open **Configure** on a display to add, change, or remove pages. The first matching page wins when windows overlap. A window can cross midnight. Equal start and end times mean all day. Times use the Home Assistant time zone.

To change settings shared by all displays, add the integration again and choose **Set global defaults**. You can set a default time window, check interval, log level, control entity, and offline notifications. Each page can override its time window and set its own control entity, volume and speaker groups. A control entity allows casting when its state is `on`, `true`, `home`, or `open`, unless you enter a specific state. If you select speaker groups, the integration waits while any selected group reports playing, paused or buffering.

The scheduler checks the Cast entity before starting or stopping a page. If a display reports another receiver app or is playing media, the integration waits. Google Assistant and timers can only be detected when Google Cast reports relevant activity. The integration retries failed requests with a delay that grows to five minutes. It reports when a display has been offline for two minutes during an active window and clears the notice after recovery.

During an active schedule, the integration can replace a DashCast session left over from an earlier run. It waits while another app or a selected speaker group is active. Each display has one cast attempt at a time. A hung catt process is killed after 45 seconds. This avoids stacking processes or sending repeated cast requests while a launch is pending.

### Actions

All actions require Home Assistant admin access. Pause and resume apply until Home Assistant restarts. Global action overrides apply until restart or until you save global settings in the UI.

| Action | Field |
| --- | --- |
| `native_dashboard_cast.stop_casting` | `entity_id`, optional. Applies to all displays when omitted. |
| `native_dashboard_cast.resume_casting` | `entity_id`, optional. Applies to all displays when omitted. |
| `native_dashboard_cast.set_cast_delay` | `delay`, 5 to 300 seconds. |
| `native_dashboard_cast.set_start_time` | `time`, local time. |
| `native_dashboard_cast.set_end_time` | `time`, local time. |
| `native_dashboard_cast.set_logging_level` | `level`, from debug through critical. |

### YAML

This YAML imports each display once. Use **Configure** in the UI for later edits. Global settings remain editable in YAML or through a global settings entry.

```yaml
native_dashboard_cast:
  interval: 45
  start: "07:00"
  end: "01:00"
  notifications: true
  displays:
    - entity_id: media_player.kitchen_hub
      name: Kitchen Hub
      device_ip: 192.168.86.50
      views:
        - page_url: http://192.168.86.99
          volume: 5
          speaker_groups:
            - media_player.whole_house_audio
```

## Verification

Run the tests with Python 3.14 and `uv`:

```sh
uv run --no-project --python 3.14 --with 'homeassistant==2026.11.3' \
  --with 'PyChromecast==14.1.1' --with 'catt==0.13.3' \
  --with pytest --with pytest-asyncio python -m pytest
```

The test suite uses real Home Assistant Core with a simulated Cast display. Verify connectivity and rendering on your physical device. To troubleshoot outside Home Assistant, run `catt --device HUB_IP cast_site http://192.168.86.99` with Catt 0.13.3 on a machine that can reach the Hub.
