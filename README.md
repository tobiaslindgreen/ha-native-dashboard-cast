# Native Dashboard Cast

Keep a Home Assistant dashboard on one or more Google Cast displays, including Nest Hub. Set a schedule per display and let the view resume once the display becomes free.

The integration calls [`cast.show_lovelace_view`](https://www.home-assistant.io/actions/cast.show_lovelace_view/). Home Assistant's [Cast service](https://github.com/home-assistant/core/blob/2026.11.3/homeassistant/components/cast/services.py) sends the request to its [Cast media player](https://github.com/home-assistant/core/blob/2026.11.3/homeassistant/components/cast/media_player.py), which uses [HomeAssistantController](https://github.com/home-assistant-libs/pychromecast/blob/14.1.1/pychromecast/controllers/homeassistant.py). Home Assistant handles discovery, authentication, and the Cast connection.

## Install

1. Set up [Google Cast](https://www.home-assistant.io/integrations/cast/) and check that your display appears as a `media_player` entity. Home Assistant must have a valid HTTPS address that the display can reach.
2. In HACS, open **Custom repositories** from the menu. Add `https://github.com/tobiaslindgreen/ha-native-dashboard-cast` as an **Integration**.
3. Download **Native Dashboard Cast** and restart Home Assistant. For manual installation, copy `custom_components/native_dashboard_cast` into your Home Assistant `custom_components` folder before restarting.
4. Go to **Settings → Devices & services → Add integration → Native Dashboard Cast → Add a display**. Select the Google Cast media player and enter the Lovelace dashboard and view paths.
5. Turn off other automations that send dashboards to the same display. If a Home Assistant Cast session is already running on the display, end it once so the schedule can take over.

The minimum Home Assistant version is 2026.11.0.

## Show an Nginx page on a Nest Hub

1. Create a Lovelace view with a unique path such as `nginx`.
2. Add a [Webpage card](https://www.home-assistant.io/dashboards/iframe/) and enter the absolute HTTPS URL of the Nginx page. Use a URL and certificate the Hub can resolve and validate. Use an absolute URL even when the page is served by Home Assistant itself.
3. Try the action below in **Developer tools → Actions**. Replace the three values with your player and paths. Wait for the Nginx page to appear on the Hub. This is the same action the scheduler uses.
4. Stop the test Cast session and add that dashboard and view to Native Dashboard Cast.

```yaml
action: cast.show_lovelace_view
data:
  entity_id: media_player.kitchen_hub
  dashboard_path: lovelace
  view_path: nginx
```

Example Lovelace view in the dashboard's YAML editor:

```yaml
views:
  - title: Nginx
    path: nginx
    cards:
      - type: iframe
        url: https://display.example.net/
        aspect_ratio: "16:9"
        hide_background: true
```

If Lovelace loads but the page is blank, check that Nginx permits the Home Assistant Cast receiver origin in its framing policy. `X-Frame-Options: DENY` and `SAMEORIGIN` can block the card. If you use `Content-Security-Policy`, the `frame-ancestors` rule for the display page needs to allow `https://cast.home-assistant.io` and any other origin where you intend to embed it. Keep restrictions on other routes. The Hub must also be able to load any assets used by the page. A Supervisor ingress URL can depend on a browser login session, so use the HTTPS address of the display page itself.

## Schedules and controls

Add a separate entry for each screen. Open **Configure** on a screen to add, change, or remove views. The first matching view wins when windows overlap. A window can cross midnight. Equal start and end times mean all day. Times use the Home Assistant time zone.

To change settings shared by all displays, add the integration again and choose **Set global defaults**. You can set a default time window, check interval, log level, control entity, and offline notifications. Each view can override its time window and set its own control entity, volume and speaker groups. A control entity allows casting when its state is `on`, `true`, `home`, or `open`, unless you enter a specific state. If you select speaker groups, the integration waits while any selected group reports playing, paused or buffering.

The scheduler checks the Cast entity before starting or stopping a dashboard. If a display reports another receiver app or is playing media, the integration waits. Google Assistant and timers can only be detected when Google Cast reports relevant activity. The integration retries failed requests with a delay that grows to five minutes. It reports when a display has been offline for two minutes during an active window and clears the notice after recovery.

The diagnostic sensor shows the scheduler state, last Cast request and request count. `casting` means the official receiver is active after a Cast request. The Google Cast entity does not expose whether the individual web page rendered or a timer is running. An existing native Cast session that the integration did not start shows as `external_cast`, including a session that survived a Home Assistant restart.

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

### YAML and migration

The YAML below imports each display once. Use **Configure** in the UI for later view edits. Global settings remain editable in YAML or through a global settings entry. Move your old display names or IP addresses to the corresponding Google Cast entities. Map Lovelace URLs to their dashboard and view paths. For a standalone page, create a Lovelace view with a Webpage card before setting its paths.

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
        - dashboard_path: lovelace
          view_path: nginx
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

For a real display, verify the page with the native action first. Then start Spotify or YouTube, check that the display remains busy, and stop playback to check that the dashboard returns. The test suite uses real Home Assistant Core with a simulated Cast display. It cannot verify Nest Hub rendering, Nginx connectivity, or a particular router configuration.

[Continuously Casting Dashboards](https://github.com/b0mbays/continuously_casting_dashboards) is the feature reference for this project.
