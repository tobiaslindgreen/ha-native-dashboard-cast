# Native Dashboard Cast

Schedule your own websites on a Google Cast display. Home Assistant starts each registered Google Cast Web Receiver through its built-in Google Cast integration. The display opens the receiver URL itself. It does not open the Home Assistant frontend.

## Register the page with Google Cast

1. Serve the page from your Nginx server at an HTTPS address that the display can reach. The display needs to trust the certificate and resolve the hostname. Use the actual website URL served by Nginx and avoid a Supervisor ingress URL that requires a Home Assistant session.
2. Copy [cast-receiver.js](cast-receiver.js) onto the Nginx server. Then add these two lines to the HTML of the page you want to cast. Serve the rest of the website as before.

   ```html
   <script defer src="https://www.gstatic.com/cast/sdk/libs/caf_receiver/v3/cast_receiver_framework.js"></script>
   <script defer src="/cast-receiver.js"></script>
   ```

3. In the [Google Cast SDK Developer Console](https://cast.google.com/publish/), create a **Custom Receiver**. Enter the HTTPS URL of that webpage as the receiver URL. Copy the App ID shown in the console.
4. For a test with an unpublished app, [register the Cast device](https://developers.google.com/cast/docs/registration) in the same console. Google charges a one-time USD 5 developer account registration fee. See the [Developer Console documentation](https://developers.google.com/cast/docs/registration) for the latest process.
5. For a new URL, update the URL in the Google Cast console or register another receiver if both URLs should remain available. Change the corresponding URL and App ID in the Home Assistant entry. The App ID determines the URL the display opens. Home Assistant uses the URL field as a configuration label.

If your site calls the Home Assistant API, keep using its existing API authentication. The integration does not need your long-lived access token. Keep the token on the server if you control the site. JavaScript and HTML delivered to a browser or Cast device can be inspected, including any token embedded in them.

## Install

1. Install and configure [Google Cast](https://www.home-assistant.io/integrations/cast/) and verify that the display appears as a `media_player` entity.
2. In HACS, choose **Custom repositories** from the menu. Add `https://github.com/tobiaslindgreen/ha-native-dashboard-cast` as an **Integration**.
3. Download **Native Dashboard Cast** and restart Home Assistant. For manual installation, copy `custom_components/native_dashboard_cast` into your Home Assistant `custom_components` folder before restarting.
4. Go to **Settings → Devices & services → Add integration → Native Dashboard Cast → Add a display**. Select the player and enter the receiver HTTPS URL and App ID.
5. Turn off other automations that send dashboards to the same display. If a cast session is already running on the display, end it so the schedule can take over.

The minimum Home Assistant version is 2026.11.0.

### Upgrading from 0.1.0

Version 0.2.0 switches from Lovelace views to registered webpages. Existing displays and global settings are kept. Open **Configure** on each display, then add a page with the registered URL and App ID. Casting remains inactive until you add a page. For YAML users, update your YAML to the example below before restarting.

## Test a registered page

Run this action in **Developer tools → Actions** with your display entity and the App ID from Google:

```yaml
action: media_player.play_media
target:
  entity_id: media_player.kitchen_hub
data:
  media_content_type: cast
  media_content_id: '{"app_id":"1A2B3C4D"}'
```

This is the same action the scheduler uses. [Home Assistant's Google Cast media player](https://github.com/home-assistant/core/blob/2026.11.3/homeassistant/components/cast/media_player.py) passes the App ID to the Cast device over its existing Cast connection. The [Google Cast Web Receiver SDK](https://developers.google.com/cast/docs/web_receiver/basic) starts on the registered page. The receiver script asks Google's SDK to keep this non-media app open while idle. If the device closes it, the scheduler can start it again. The diagnostic sensor confirms the active Cast app ID. Rendering needs a visual check on the display.

If the Cast app does not open, check the Google Console registration, the Hub's development registration for unpublished apps, the HTTPS certificate and the hostname. If the app starts but the page is blank, check the Nginx access logs and the receiver page's JavaScript and asset URLs.

## Schedules and controls

Add one entry per display. Open **Configure** on a display to add, change, or remove pages. The first matching page wins when windows overlap. A window can cross midnight. Equal start and end times mean all day. Times use the Home Assistant time zone.

To change settings shared by all displays, add the integration again and choose **Set global defaults**. You can set a default time window, check interval, log level, control entity, and offline notifications. Each page can override its time window and set its own control entity, volume and speaker groups. A control entity allows casting when its state is `on`, `true`, `home`, or `open`, unless you enter a specific state. If you select speaker groups, the integration waits while any selected group reports playing, paused or buffering.

The scheduler checks the Cast entity before starting or stopping a page. If a display reports another receiver app or is playing media, the integration waits. Google Assistant and timers can only be detected when Google Cast reports relevant activity. The integration retries failed requests with a delay that grows to five minutes. It reports when a display has been offline for two minutes during an active window and clears the notice after recovery.

An active registered app that the scheduler did not start shows as `external_cast`, including a session that survived a Home Assistant restart.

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
      views:
        - page_url: https://display.example.net/
          app_id: 1A2B3C4D
          volume: 5
          speaker_groups:
            - media_player.whole_house_audio
```

## Verification

Run the tests with Python 3.14 and `uv`:

```sh
uv run --no-project --python 3.14 --with 'homeassistant==2026.11.3' \
  --with 'PyChromecast==14.1.1' --with pytest --with pytest-asyncio python -m pytest
```

The test suite uses real Home Assistant Core with a simulated Cast display. Use the test action above to verify Google registration, connectivity and rendering on your physical device.
