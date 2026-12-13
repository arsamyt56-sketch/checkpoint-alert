# Checkpoint Tonight website

This repository is the public website at https://checkpointtonight.com (served by GitHub Pages)
and the live checkpoint list the iPhone app downloads.

| Path | What it is |
| --- | --- |
| `index.html`, `site.css` | Homepage: what the app does, the announced-checkpoint list, how it works, FAQ |
| `checkpoints.json` | The live list. The iPhone app and the map read it. |
| `tools/build_site.py` | Writes the checkpoint list into `index.html` and refreshes `sitemap.xml`. Run it after every change to `checkpoints.json`. |
| `map/` | The live map in the browser |
| `privacy.html`, `support.html` | Required by the App Store |
| `robots.txt`, `sitemap.xml`, `llms.txt` | For search engines and AI assistants |
| `UPDATE_LOG.md` | What the twice-daily update agent changed |

After editing `checkpoints.json` by hand:

```bash
python3 tools/build_site.py
```

---

## Adding checkpoints

The app reads `checkpoints.json`. Add one entry for each announced checkpoint:

```json
{
  "updated": "2026-12-05T18:00:00-08:00",
  "checkpoints": [
    {
      "id": "example-pd-2026-12-05",
      "location": "Example Ave & 1st St",
      "city": "Exampleville, CA",
      "agency": "Example Police Department",
      "lat": 34.0000,
      "lng": -118.0000,
      "start": "2026-12-05T20:00:00-08:00",
      "end": "2026-12-06T02:00:00-08:00",
      "source": "https://example.com/announcement"
    }
  ]
}
```

- `id` must be unique and stable. The app uses it to avoid alerting twice.
- `start` and `end` are ISO times with a time-zone offset.
- `source` should link to the announcement: the police post, or a news story that reports it.
- `note` (optional) is shown on the card. Use it for things like backup locations.
- `"exact": false` (optional) marks a pin that isn't on the real spot, and stops "checkpoint ahead"
  alerts for it. Two cases:
  - Police kept the spot secret ("undisclosed location"): pin at the city center and set `location` to
    "Somewhere in <City>". The app says "Exact spot not announced".
  - Police named the spot but it couldn't be mapped (mile markers, landmarks): pin at the city or county
    center, keep the announced spot in `location`/`note`. The app says "Map pin is approximate".
- `"time": false` (optional) marks announcements that give the date and place but no hours (for example
  the Tennessee Highway Patrol's monthly list). Set `start` to midnight and `end` to 6 AM the next
  morning, local time, and say so in `note`. The app shows "time not announced" and never shows it
  as "active now". Use this only when the date and place come from the agency; never guess hours.

Only list checkpoints that law enforcement has published. Police usually announce them ahead of
time, from a few days before up to the day of, so the app can show upcoming and active ones. If
you ever put this in Apple's App Store, Apple rejects apps that show checkpoints from any other
source, such as sightings reported by users.

To use a server instead of the file, change `FEED_URL` at the top of `app.js`. The server needs to
return the same JSON.

## Put it on your phone

1. Host the folder on any static host with HTTPS, such as Netlify, Vercel, Cloudflare Pages or GitHub Pages.
   Location and notifications only work over HTTPS (or on localhost).
2. **iPhone:** open the site in Safari, tap Share → Add to Home Screen, open it from the Home Screen,
   then turn on alerts. Safari only allows notifications for apps added to the Home Screen.
3. **Android:** open it in Chrome and tap Install.

## Limits of this version

- **The app has to be open.** A web app can't follow your location in the background, so alerts only
  come while the app is open. Turn on "Keep screen on" and keep the phone in a dash mount.
  Alerts with the app closed need a native app (iOS geofencing), or a server that sends web push.
- **Map tiles** come from the free OpenStreetMap servers, which are only for light use. Switch to a
  provider with an API key (MapTiler, Stadia, Mapbox) before you launch.
- **City name** comes from OpenStreetMap's Nominatim service, which allows about 1 request a second.
  That's fine for testing. With a lot of users, use a paid geocoder.

## Files

| File | What it does |
| --- | --- |
| `index.html` | Page layout |
| `styles.css` | Night-mode styling |
| `app.js` | Location, distance math, feed loading, alerts, map, settings |
| `sw.js` | Service worker: offline support and system notifications |
| `checkpoints.json` | The checkpoint feed |
| `manifest.webmanifest`, `icons/` | Lets you install it on a home screen |
