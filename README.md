# Checkpoint Tonight

A phone web app that finds your location, shows officially announced DUI checkpoints
in your area, and alerts you:

- **"DUI checkpoint in your area"** when one inside your radius is active, or starts within 12 hours
- **"Checkpoint ahead"** when you're within 1 mile of an active one

Each alert fires once per checkpoint. Alerts show inside the app, and also as system
notifications once you allow them.

## Run it

```bash
python3 -m http.server 8765 --directory checkpoint-alert
```

Open http://localhost:8765. To test without moving, add a location and the demo data to the URL:

```
http://localhost:8765/?lat=34.0522&lng=-118.2437&demo=1
```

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
- `"exact": false` (optional) marks announcements that only name the city ("undisclosed location").
  Put the pin at the city center. The app then says "exact spot not announced" and doesn't send
  "checkpoint ahead" alerts for that checkpoint.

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
