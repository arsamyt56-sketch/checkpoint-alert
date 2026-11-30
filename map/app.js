'use strict';

/* ---------- Config ---------- */

const FEED_URL = '../checkpoints.json';   // swap for your backend URL later
const FEED_REFRESH_MS = 5 * 60 * 1000; // re-check the feed every 5 minutes
const CLOSE_MILES = 1;                 // "checkpoint ahead" alert distance
const SOON_HOURS = 12;                 // alert about checkpoints starting within this window
const SHOW_DAYS = 14;                  // list checkpoints starting within two weeks
const HOUR = 3600 * 1000;

/* ---------- State ---------- */

const $ = (sel) => document.querySelector(sel);
const params = new URLSearchParams(location.search);

const store = {
  get(key, fallback) {
    try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; }
    catch { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode */ }
  },
};

const state = {
  pos: null,            // { lat, lng }
  simulated: false,     // true when ?lat=&lng= is in the URL
  placeName: null,
  placeFor: null,
  feed: [],
  feedUpdated: null,
  feedError: false,
  demo: [],
  settings: { radius: 5, demo: false, wake: false, ...store.get('cp.settings', {}) },
  notified: store.get('cp.notified', {}), // { "<id>:area": timestamp, "<id>:close": timestamp }
  swReg: null,
  wakeLock: null,
};
if (params.has('demo')) state.settings.demo = params.get('demo') !== '0';

const saveSettings = () => store.set('cp.settings', state.settings);

/* ---------- Geo helpers ---------- */

const toRad = (d) => (d * Math.PI) / 180;
const toDeg = (r) => (r * 180) / Math.PI;
const EARTH_MILES = 3958.8;

function milesBetween(a, b) {
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * EARTH_MILES * Math.asin(Math.sqrt(h));
}

function offsetPoint({ lat, lng }, miles, bearingDeg) {
  const d = miles / EARTH_MILES;
  const b = toRad(bearingDeg);
  const p1 = toRad(lat);
  const l1 = toRad(lng);
  const p2 = Math.asin(Math.sin(p1) * Math.cos(d) + Math.cos(p1) * Math.sin(d) * Math.cos(b));
  const l2 = l1 + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(p1), Math.cos(d) - Math.sin(p1) * Math.sin(p2));
  return { lat: toDeg(p2), lng: toDeg(l2) };
}

/* ---------- Time helpers ---------- */

const timeFmt = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });
const dayFmt = new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric' });

function clock(iso) {
  return timeFmt.format(new Date(iso)).replace(/:00(?=\s?[AaPp])/, '');
}

function dayLabel(iso) {
  const d = new Date(iso);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const that = new Date(d); that.setHours(0, 0, 0, 0);
  const diff = Math.round((that - today) / (24 * HOUR));
  const evening = d.getHours() >= 17;
  if (diff === 0) return evening ? 'Tonight' : 'Today';
  if (diff === 1) return evening ? 'Tomorrow night' : 'Tomorrow';
  return dayFmt.format(d);
}

function statusOf(cp, now = Date.now()) {
  const start = Date.parse(cp.start);
  const end = Date.parse(cp.end);
  if (now >= end) return 'ended';
  if (now >= start) return 'active';
  if (start - now <= SOON_HOURS * HOUR) return 'soon';
  return 'later';
}

function chipText(cp) {
  if (cp.status === 'active') return 'Active now';
  if (cp.status === 'soon') {
    const mins = Math.max(1, Math.round((Date.parse(cp.start) - Date.now()) / 60000));
    return mins < 60 ? `In ${mins} min` : `In ${Math.round(mins / 60)} hr`;
  }
  return 'Upcoming';
}

function whenText(cp) {
  if (cp.status === 'active') return `Now until ${clock(cp.end)}`;
  return `${dayLabel(cp.start)}, ${clock(cp.start)} – ${clock(cp.end)}`;
}

function fmtMiles(mi) {
  if (mi < 0.1) return '< 0.1 mi';
  if (mi < 10) return `${mi.toFixed(1)} mi`;
  return `${Math.round(mi)} mi`;
}

/* ---------- Checkpoint data ---------- */

function normalize(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const lat = Number(raw.lat);
  const lng = Number(raw.lng);
  if (!raw.id || !Number.isFinite(lat) || !Number.isFinite(lng)) return null;
  if (Number.isNaN(Date.parse(raw.start)) || Number.isNaN(Date.parse(raw.end))) return null;
  return {
    id: String(raw.id),
    location: String(raw.location || 'DUI checkpoint'),
    city: raw.city ? String(raw.city) : '',
    agency: raw.agency ? String(raw.agency) : '',
    source: safeUrl(raw.source),
    note: raw.note ? String(raw.note) : '',
    exact: raw.exact !== false, // false = police only named the city
    lat, lng,
    start: raw.start,
    end: raw.end,
  };
}

function safeUrl(url) {
  try {
    const u = new URL(url);
    return u.protocol === 'https:' || u.protocol === 'http:' ? u.href : '';
  } catch { return ''; }
}

async function loadFeed() {
  try {
    const res = await fetch(FEED_URL, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const list = Array.isArray(data) ? data : data.checkpoints;
    state.feed = (Array.isArray(list) ? list : []).map(normalize).filter(Boolean);
    state.feedUpdated = (!Array.isArray(data) && data.updated) || new Date().toISOString();
    state.feedError = false;
  } catch (err) {
    console.warn('Could not load checkpoint feed:', err);
    state.feedError = true;
  }
  refresh();
}

function makeDemo(center) {
  const now = Date.now();
  const stamp = now.toString(36);
  const spec = [
    { miles: 0.7, bearing: 35, start: -1, end: 4 },
    { miles: 2.6, bearing: 150, start: -0.5, end: 5 },
    { miles: 4.2, bearing: 255, start: 3, end: 8 },
    { miles: 8.5, bearing: 320, start: 26, end: 32 },
  ];
  return spec.map((s, i) => ({
    id: `demo-${stamp}-${i}`,
    location: `Demo checkpoint ${'ABCD'[i]}`,
    city: 'Not a real checkpoint',
    agency: '',
    source: '',
    ...offsetPoint(center, s.miles, s.bearing),
    start: new Date(now + s.start * HOUR).toISOString(),
    end: new Date(now + s.end * HOUR).toISOString(),
    demo: true,
  }));
}

const RANK = { active: 0, soon: 1, later: 2 };

function nearby() {
  if (!state.pos) return [];
  const now = Date.now();
  const all = state.settings.demo ? [...state.feed, ...state.demo] : state.feed;
  return all
    .map((c) => ({ ...c, miles: milesBetween(state.pos, c), status: statusOf(c, now) }))
    .filter((c) =>
      c.status !== 'ended' &&
      c.miles <= state.settings.radius &&
      Date.parse(c.start) - now <= SHOW_DAYS * 24 * HOUR)
    .sort((a, b) => RANK[a.status] - RANK[b.status] || a.miles - b.miles);
}

/* ---------- Alerts ---------- */

const seen = (c, kind) => Boolean(state.notified[`${c.id}:${kind}`]);
const mark = (c, kind) => { state.notified[`${c.id}:${kind}`] = Date.now(); };

function saveNotified() {
  const cutoff = Date.now() - 3 * 24 * HOUR;
  for (const [k, t] of Object.entries(state.notified)) if (t < cutoff) delete state.notified[k];
  store.set('cp.notified', state.notified);
}

function checkAlerts(items) {
  const close = [];
  const area = [];
  for (const c of items) {
    if (c.exact && c.status === 'active' && c.miles <= CLOSE_MILES) {
      if (!seen(c, 'close')) close.push(c);
    } else if ((c.status === 'active' || c.status === 'soon') && !seen(c, 'area')) {
      area.push(c);
    }
  }
  if (!close.length && !area.length) return;

  for (const c of close) {
    mark(c, 'close');
    mark(c, 'area');
    alertUser(
      `Checkpoint ahead · ${fmtMiles(c.miles)}`,
      `${placeLine(c)} — active now until ${clock(c.end)}.`,
      c.id,
      true,
    );
  }

  area.sort((a, b) => a.miles - b.miles);
  if (area.length === 1) {
    const c = area[0];
    alertUser(
      'DUI checkpoint in your area',
      `${placeLine(c)} · ${fmtMiles(c.miles)} away · ${whenText(c)}`,
      c.id,
    );
  } else if (area.length > 1) {
    const c = area[0];
    alertUser(
      `${area.length} DUI checkpoints in your area`,
      `Closest: ${c.location} · ${fmtMiles(c.miles)} · ${whenText(c)}`,
      'area-summary',
    );
  }
  area.forEach((c) => mark(c, 'area'));
  saveNotified();
}

const placeLine = (c) => (c.city && !c.demo ? `${c.location}, ${c.city}` : c.location);

function alertUser(title, body, tag, urgent = false) {
  showToast(title, body, urgent);
  if ('Notification' in window && Notification.permission === 'granted') {
    const opts = { body, tag, icon: '../icons/icon-192.png', badge: '../icons/icon-192.png' };
    if (state.swReg) {
      state.swReg.showNotification(title, opts).catch(() => {});
    } else {
      try { new Notification(title, opts); } catch { /* some mobile browsers require a service worker */ }
    }
  }
  // Browsers only allow vibration after the person has tapped the page once.
  if (navigator.vibrate && navigator.userActivation?.hasBeenActive) {
    navigator.vibrate(urgent ? [250, 120, 250] : 180);
  }
}

function showToast(title, body, urgent) {
  const wrap = $('#toasts');
  const el = document.createElement('div');
  el.className = `toast${urgent ? ' urgent' : ''}`;
  el.setAttribute('role', 'alert');
  el.innerHTML = '<div class="toast-icon">!</div><div class="toast-body"><strong></strong><span></span></div><button class="toast-close" aria-label="Dismiss">×</button>';
  el.querySelector('strong').textContent = title;
  el.querySelector('span').textContent = body;
  const dismiss = () => { el.classList.add('leaving'); setTimeout(() => el.remove(), 250); };
  el.querySelector('.toast-close').addEventListener('click', dismiss);
  wrap.prepend(el);
  while (wrap.children.length > 3) wrap.lastChild.remove();
  setTimeout(dismiss, urgent ? 15000 : 10000);
}

/* ---------- Map ---------- */

const map = window.L ? L.map('map', { zoomControl: false, attributionControl: true }) : null;
const layers = {};
if (map) {
  map.setView([39.5, -98.35], 4); // continental US until we know where you are
  // Free OpenStreetMap tiles, darkened with CSS (see .leaflet-tile-pane in styles.css).
  // Before launching publicly, switch to a tile provider with an API key (MapTiler, Stadia, Mapbox…).
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  L.control.zoom({ position: 'topright' }).addTo(map);
  layers.pins = L.layerGroup().addTo(map);
  layers.markers = new Map();
} else {
  $('#map').innerHTML = '<p class="muted" style="padding:16px;margin:0">Map unavailable offline.</p>';
}

function updateUserOnMap(fit) {
  if (!map || !state.pos) return;
  const ll = [state.pos.lat, state.pos.lng];
  const meters = state.settings.radius * 1609.34;
  if (!layers.area) {
    layers.area = L.circle(ll, { radius: meters, color: '#4c9dff', weight: 1, opacity: 0.6, fillOpacity: 0.06, dashArray: '4 6', interactive: false }).addTo(map);
    layers.me = L.circleMarker(ll, { radius: 8, color: '#fff', weight: 3, fillColor: '#4c9dff', fillOpacity: 1 }).addTo(map).bindTooltip('You');
  } else {
    layers.area.setLatLng(ll).setRadius(meters);
    layers.me.setLatLng(ll);
  }
  if (fit) map.fitBounds(layers.area.getBounds(), { padding: [12, 12] });
}

function renderPins(items) {
  if (!map) return;
  // Skip redraws while driving unless the set of pins actually changed (keeps open popups open).
  const signature = items.map((c) => `${c.id}:${c.status}`).join('|');
  if (signature === layers.signature) return;
  layers.signature = signature;
  layers.pins.clearLayers();
  layers.markers.clear();
  for (const c of items) {
    const icon = L.divIcon({ className: `pin pin-${c.status}`, iconSize: [18, 18] });
    const popup = document.createElement('div');
    popup.innerHTML = '<strong></strong><div class="muted"></div><div></div>';
    popup.children[0].textContent = c.location;
    popup.children[1].textContent = c.demo ? 'Demo — not real' : (c.city || c.agency);
    popup.children[2].textContent = `${whenText(c)} · ${fmtMiles(c.miles)}`;
    const m = L.marker([c.lat, c.lng], { icon, title: c.location }).bindPopup(popup);
    m.addTo(layers.pins);
    layers.markers.set(c.id, m);
  }
}

function focusCheckpoint(c) {
  if (!map) return;
  window.scrollTo({ top: 0, behavior: 'smooth' });
  map.flyTo([c.lat, c.lng], 15, { duration: 0.8 });
  const m = layers.markers.get(c.id);
  if (m) setTimeout(() => m.openPopup(), 850);
}

/* ---------- Rendering ---------- */

function refresh() {
  const items = nearby();
  renderList(items);
  renderPins(items);
  renderMeta();
  checkAlerts(items);
}

function renderList(items) {
  const list = $('#list');
  list.replaceChildren(...items.map(renderCard));

  const empty = $('#empty');
  empty.hidden = items.length > 0;
  if (!items.length) {
    const demoBtn = $('#emptyDemo');
    if (!state.pos) {
      $('#emptyTitle').textContent = 'Waiting for your location';
      $('#emptyBody').textContent = 'Allow location access so we can look for checkpoints around you.';
      demoBtn.hidden = true;
    } else {
      $('#emptyTitle').textContent = `No announced checkpoints within ${state.settings.radius} mi`;
      $('#emptyBody').textContent = state.feedError
        ? 'Couldn’t reach the checkpoint feed. We’ll keep trying.'
        : 'Keep the app open and we’ll alert you if one is posted near you.';
      demoBtn.hidden = state.settings.demo;
    }
  }
}

function renderCard(c) {
  const li = document.createElement('li');
  li.className = `card ${c.status}`;
  li.tabIndex = 0;
  li.innerHTML = `
    <div class="card-top"><span class="chip ${c.status}"></span><span class="dist"></span></div>
    <h3></h3>
    <p class="meta"></p>
    <p class="when"></p>
    <div class="card-foot"></div>`;
  li.querySelector('.chip').textContent = chipText(c);
  li.querySelector('.dist').textContent = (c.exact ? '' : '~') + fmtMiles(c.miles);
  li.querySelector('h3').textContent = c.location;
  li.querySelector('.meta').textContent = [c.city, c.agency].filter(Boolean).join(' · ');
  li.querySelector('.when').textContent = whenText(c)
    + (c.exact ? '' : ' · exact spot not announced');
  if (c.note) {
    const note = document.createElement('p');
    note.className = 'meta';
    note.textContent = c.note;
    li.querySelector('.when').after(note);
  }

  const foot = li.querySelector('.card-foot');
  if (c.demo) {
    const tag = document.createElement('span');
    tag.className = 'demo-tag';
    tag.textContent = 'DEMO';
    foot.append(tag);
  }
  if (c.source) {
    const a = document.createElement('a');
    a.href = c.source;
    a.target = '_blank';
    a.rel = 'noopener';
    a.textContent = 'Source ↗';
    a.addEventListener('click', (e) => e.stopPropagation());
    foot.append(a);
  }
  if (!foot.children.length) foot.remove();

  li.addEventListener('click', () => focusCheckpoint(c));
  li.addEventListener('keydown', (e) => { if (e.key === 'Enter') focusCheckpoint(c); });
  return li;
}

function renderMeta() {
  $('#radiusLabel').textContent = `within ${state.settings.radius} mi`;
  const place = $('#place');
  place.replaceChildren();
  if (state.simulated) {
    const sim = document.createElement('span');
    sim.className = 'sim';
    sim.textContent = 'Simulated · ';
    place.append(sim);
  }
  place.append(state.pos
    ? (state.placeName ? `Near ${state.placeName}` : 'Near you')
    : 'Finding your location…');

  if (state.feedUpdated) {
    const t = new Date(state.feedUpdated);
    $('#updated').textContent = Number.isNaN(+t) ? '' : `Feed updated ${dayFmt.format(t)}, ${clock(t.toISOString())}.`;
  }
}

/* ---------- Location ---------- */

function startLocation() {
  const lat = parseFloat(params.get('lat'));
  const lng = parseFloat(params.get('lng'));
  if (Number.isFinite(lat) && Number.isFinite(lng)) {
    state.simulated = true;
    onPosition({ lat, lng });
    return;
  }
  if (!('geolocation' in navigator)) {
    showBanner('This device can’t share its location, so we can’t find checkpoints near you.');
    return;
  }
  navigator.geolocation.watchPosition(
    (p) => onPosition({ lat: p.coords.latitude, lng: p.coords.longitude }),
    (err) => {
      if (err.code === err.PERMISSION_DENIED) {
        showBanner('Location is off. Allow location for this site in your browser settings to see checkpoints near you.');
      }
    },
    { enableHighAccuracy: true, maximumAge: 15000, timeout: 30000 },
  );
}

function onPosition(pos) {
  const first = !state.pos;
  state.pos = pos;
  if (state.settings.demo && !state.demo.length) state.demo = makeDemo(pos);
  updateUserOnMap(first);
  refresh();
  updatePlaceName();
  if (first) updateNotifUI();
}

async function updatePlaceName() {
  const p = state.pos;
  if (state.placeFor && milesBetween(state.placeFor, p) < 2) return;
  state.placeFor = { ...p };
  try {
    const url = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=10&accept-language=en`
      + `&lat=${p.lat.toFixed(3)}&lon=${p.lng.toFixed(3)}`;
    const res = await fetch(url);
    const a = (await res.json()).address || {};
    const city = a.city || a.town || a.village || a.municipality || a.county;
    const iso = a['ISO3166-2-lvl4'];
    const region = iso && iso.startsWith('US-') ? iso.slice(3) : a.state;
    state.placeName = [city, region].filter(Boolean).join(', ') || null;
  } catch {
    state.placeName = null;
  }
  renderMeta();
}

/* ---------- Notifications permission ---------- */

const isIOS = /iP(hone|ad|od)/.test(navigator.userAgent);
const isStandalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;

function updateNotifUI() {
  const btn = $('#notifBtn');
  const hint = $('#notifHint');
  btn.classList.remove('on');
  btn.disabled = false;
  hint.textContent = '';

  if (!('Notification' in window)) {
    btn.textContent = 'Unavailable';
    btn.disabled = true;
    hint.textContent = isIOS && !isStandalone
      ? 'On iPhone: Share → Add to Home Screen, then open it from there'
      : 'This browser doesn’t support notifications';
    if (isIOS && !isStandalone) {
      showBanner('To get alerts on iPhone, tap Share → “Add to Home Screen”, then open the app from your Home Screen.');
    }
    return;
  }
  const perm = Notification.permission;
  if (perm === 'granted') {
    btn.textContent = 'On';
    btn.classList.add('on');
    btn.disabled = true;
    hideBanner();
  } else if (perm === 'denied') {
    btn.textContent = 'Blocked';
    btn.disabled = true;
    hint.textContent = 'Allow notifications for this site in your browser settings';
  } else {
    btn.textContent = 'Turn on';
    showBanner('Get a notification when a checkpoint is announced near you.', 'Turn on alerts', requestNotifications);
  }
}

async function requestNotifications() {
  if (!('Notification' in window)) return;
  try { await Notification.requestPermission(); } catch { /* ignored */ }
  updateNotifUI();
  if (Notification.permission === 'granted') {
    alertUser('Alerts are on', `We’ll let you know about checkpoints within ${state.settings.radius} mi of you.`, 'welcome');
  }
}

/* ---------- Banner ---------- */

function showBanner(text, buttonLabel, onClick) {
  $('#banner').hidden = false;
  $('#bannerText').textContent = text;
  const btn = $('#bannerBtn');
  btn.hidden = !buttonLabel;
  btn.textContent = buttonLabel || '';
  btn.onclick = onClick || null;
}
const hideBanner = () => { $('#banner').hidden = true; };

/* ---------- Screen wake lock ---------- */

async function applyWakeLock() {
  if (!('wakeLock' in navigator)) return;
  if (state.settings.wake && document.visibilityState === 'visible') {
    if (!state.wakeLock) {
      try {
        state.wakeLock = await navigator.wakeLock.request('screen');
        state.wakeLock.addEventListener('release', () => { state.wakeLock = null; });
      } catch { /* battery saver, etc. */ }
    }
  } else if (state.wakeLock) {
    state.wakeLock.release();
    state.wakeLock = null;
  }
}

/* ---------- Settings sheet ---------- */

function setupSettings() {
  const dialog = $('#settings');
  const radius = $('#radius');
  const demo = $('#demo');
  const wake = $('#wake');

  const open = () => {
    radius.value = String(state.settings.radius);
    demo.checked = state.settings.demo;
    wake.checked = state.settings.wake;
    updateNotifUI();
    dialog.showModal();
  };
  $('#settingsBtn').addEventListener('click', open);
  $('#radiusLabel').addEventListener('click', open);
  dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });

  radius.addEventListener('change', () => {
    state.settings.radius = Number(radius.value);
    saveSettings();
    updateUserOnMap(true);
    refresh();
  });
  demo.addEventListener('change', () => setDemo(demo.checked));
  wake.addEventListener('change', () => {
    state.settings.wake = wake.checked;
    saveSettings();
    applyWakeLock();
  });
  $('#notifBtn').addEventListener('click', requestNotifications);
  if (!('wakeLock' in navigator)) $('#wakeRow').hidden = true;

  $('#emptyDemo').addEventListener('click', () => setDemo(true));
  $('#recenter').addEventListener('click', () => {
    if (layers.area) map.flyToBounds(layers.area.getBounds(), { padding: [12, 12], duration: 0.6 });
  });
}

function setDemo(on) {
  state.settings.demo = on;
  saveSettings();
  state.demo = on && state.pos ? makeDemo(state.pos) : [];
  refresh();
}

/* ---------- Boot ---------- */

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('sw.js').catch(() => {});
  navigator.serviceWorker.ready.then((reg) => { state.swReg = reg; });
}

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') {
    loadFeed();
    applyWakeLock();
  }
});

setupSettings();
updateNotifUI();
startLocation();
loadFeed();
applyWakeLock();
setInterval(loadFeed, FEED_REFRESH_MS);
setInterval(refresh, 60 * 1000); // statuses change over time ("in 2 hr" → "active now")
