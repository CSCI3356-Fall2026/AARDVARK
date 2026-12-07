// Campus Hunt map: follows your GPS, shows live codes nearby with countdowns,
// and opens the camera view when you're close enough to catch one.
(function () {
  "use strict";

  var config = JSON.parse(document.getElementById("hunt-config").textContent);
  var csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;
  var REFRESH_MS = 15000;      // re-ask the server for spawns at least this often...
  var REFRESH_MOVE_M = 40;     // ...or sooner after walking this far

  var $ = function (id) { return document.getElementById(id); };
  var statusEl = $("hunt-status"), pointsEl = $("hunt-points");
  var sheet = {
    root: $("hunt-sheet"), rarity: $("sheet-rarity"), timer: $("sheet-timer"), points: $("sheet-points"),
    distance: $("sheet-distance"), hint: $("sheet-hint"), camera: $("sheet-camera"), close: $("sheet-close"),
  };

  var me = null;              // {lat, lng, accuracy}
  var lastFetch = { at: 0, lat: null, lng: null, inFlight: false };
  var clockOffset = 0;        // server time minus phone time, so countdowns match the server
  var spawns = {};            // id -> {data, marker}
  var selectedId = null;

  // Map

  var map = L.map("hunt-map", { zoomControl: false, attributionControl: true })
    .setView([config.center.lat, config.center.lng], 17);
  L.control.zoom({ position: "bottomright" }).addTo(map);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "&copy; OpenStreetMap contributors",
    // OpenStreetMap blocks map tiles that don't say which site they're for
    referrerPolicy: "strict-origin-when-cross-origin",
  }).addTo(map);

  config.areas.forEach(function (area) {
    L.circle([area.lat, area.lng], { radius: area.play_radius, className: "play-area", interactive: false }).addTo(map);
    L.circle([area.lat, area.lng], { radius: area.campus_radius, className: "campus-area", interactive: false }).addTo(map);
  });

  var meMarker = L.marker([0, 0], {
    icon: L.divIcon({ className: "me-pin", html: "<span></span>", iconSize: [22, 22] }), keyboard: false,
  });
  var meAccuracy = L.circle([0, 0], { radius: 1, className: "me-accuracy", interactive: false });
  var catchRing = L.circle([0, 0], { radius: config.catchRadius, className: "catch-ring", interactive: false });
  var followMe = true;
  map.on("dragstart", function () { followMe = false; });

  // Helpers

  function distance(a, b) {
    var R = 6371000, toRad = Math.PI / 180;
    var dp = (b.lat - a.lat) * toRad, dl = (b.lng - a.lng) * toRad;
    var h = Math.sin(dp / 2) * Math.sin(dp / 2) +
            Math.cos(a.lat * toRad) * Math.cos(b.lat * toRad) * Math.sin(dl / 2) * Math.sin(dl / 2);
    return 2 * R * Math.asin(Math.sqrt(h));
  }

  function secondsLeft(spawn) {
    return Math.max(0, Math.floor((Date.parse(spawn.expires_at) - (Date.now() + clockOffset)) / 1000));
  }

  function mmss(total) {
    var m = Math.floor(total / 60), s = total % 60;
    return m + ":" + (s < 10 ? "0" : "") + s;
  }

  function catchRange() {
    var slack = me ? Math.min(me.accuracy, config.accuracyAllowance) : 0;
    return config.catchRadius + slack;
  }

  function inRange(spawn) { return me && distance(me, spawn) <= catchRange(); }

  function setStatus(text) { statusEl.textContent = text; statusEl.hidden = !text; }

  // Spawns on the map

  function pinHtml(spawn) {
    return '<span class="spawn-pin-code"></span><span class="spawn-pin-timer">' + mmss(secondsLeft(spawn)) + "</span>";
  }

  function upsertSpawn(data) {
    var entry = spawns[data.id];
    var cls = "spawn-pin rarity-" + data.rarity + (data.caught ? " is-caught" : "");
    if (!entry) {
      var marker = L.marker([data.lat, data.lng], {
        icon: L.divIcon({ className: cls, html: pinHtml(data), iconSize: [44, 56], iconAnchor: [22, 50] }),
        title: data.rarity + " code, " + data.points + " points",
      }).addTo(map);
      marker.on("click", function () { select(data.id); });
      spawns[data.id] = { data: data, marker: marker };
    } else {
      entry.data = data;
      entry.marker.setIcon(L.divIcon({ className: cls, html: pinHtml(data), iconSize: [44, 56], iconAnchor: [22, 50] }));
      var el = entry.marker.getElement();
      if (el) el.classList.toggle("is-selected", selectedId === data.id);
    }
  }

  function removeSpawn(id) {
    if (!spawns[id]) return;
    map.removeLayer(spawns[id].marker);
    delete spawns[id];
    if (selectedId === id) select(null);
    // If the camera is open on this code, it vanishes there too instead of staying catchable.
    if (window.HuntCamera.currentSpawnId() === id) window.HuntCamera.vanish("This code vanished.");
  }

  function refresh(force) {
    if (!me || lastFetch.inFlight) return;
    var moved = lastFetch.lat === null ? Infinity : distance(me, { lat: lastFetch.lat, lng: lastFetch.lng });
    if (!force && Date.now() - lastFetch.at < REFRESH_MS && moved < REFRESH_MOVE_M) return;
    lastFetch = { at: Date.now(), lat: me.lat, lng: me.lng, inFlight: true };

    var url = config.nearbyUrl + "?lat=" + me.lat + "&lng=" + me.lng + "&accuracy=" + me.accuracy;
    fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (body) {
        if (!body.ok) { setStatus(body.message); return; }
        clockOffset = Date.parse(body.server_time) - Date.now();
        pointsEl.textContent = body.points;
        var seen = {};
        body.spawns.forEach(function (s) { seen[s.id] = true; upsertSpawn(s); });
        Object.keys(spawns).forEach(function (id) { if (!seen[id]) removeSpawn(+id); });
        if (!body.in_play_area) {
          setStatus("You're outside the hunt zone. Codes only appear on campus and within a mile of it.");
        } else if (!body.spawns.length) {
          setStatus("No codes nearby right now. New ones pop up every few minutes, so keep walking!");
        } else {
          var live = body.spawns.filter(function (s) { return !s.caught; }).length;
          setStatus(live ? live + " code" + (live === 1 ? "" : "s") + " nearby. Tap one on the map." : "You've caught everything nearby. Nice.");
        }
        if (selectedId) renderSheet();
      })
      .catch(function () { setStatus("Couldn't reach the server. Retrying…"); })
      .then(function () { lastFetch.inFlight = false; });
  }

  // The bottom sheet for the selected code

  function select(id) {
    selectedId = id;
    Object.keys(spawns).forEach(function (key) {
      var el = spawns[key].marker.getElement();
      if (el) el.classList.toggle("is-selected", +key === id);
    });
    sheet.root.hidden = !id;
    if (id) renderSheet();
  }

  function renderSheet() {
    var entry = spawns[selectedId];
    if (!entry) { select(null); return; }
    var s = entry.data;
    sheet.rarity.textContent = s.rarity;
    sheet.rarity.className = "rarity-chip rarity-" + s.rarity;
    sheet.points.textContent = s.points;
    sheet.timer.textContent = mmss(secondsLeft(s));
    var d = me ? Math.round(distance(me, s)) : null;
    sheet.distance.textContent = d === null ? "locating…" : d + " m away";
    if (s.caught) {
      sheet.hint.textContent = "Already caught.";
      sheet.camera.disabled = true;
    } else if (me && me.accuracy > config.maxAccuracy) {
      sheet.hint.textContent = "GPS signal is weak (±" + Math.round(me.accuracy) + " m). Step outside or wait a moment.";
      sheet.camera.disabled = true;
    } else if (inRange(s)) {
      sheet.hint.textContent = "You're close enough. Open the camera and catch it!";
      sheet.camera.disabled = false;
    } else {
      sheet.hint.textContent = "Walk within " + Math.round(catchRange()) + " m to catch it.";
      sheet.camera.disabled = true;
    }
  }

  sheet.close.addEventListener("click", function () { select(null); });

  sheet.camera.addEventListener("click", function () {
    var entry = spawns[selectedId];
    if (!entry) return;
    var spawn = entry.data;
    window.HuntCamera.open({
      spawn: spawn,
      getPosition: function () { return me; },
      distanceTo: function (pos) { return distance(pos, spawn); },
      onCatch: function () { return claim(spawn); },
    });
  });

  $("camera-close").addEventListener("click", function () { window.HuntCamera.close(); });

  function claim(spawn) {
    return fetch(config.claimUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf, Accept: "application/json" },
      body: JSON.stringify({ spawn_id: spawn.id, lat: me.lat, lng: me.lng, accuracy: me.accuracy }),
    })
      .then(function (r) { return r.json(); })
      .then(function (body) {
        if (body.ok) {
          pointsEl.textContent = body.points;
          spawn.caught = true;
          upsertSpawn(spawn);
          renderSheet();
          return { ok: true, message: "+" + body.awarded + " points!" };
        }
        if (body.error === "already_caught" || body.error === "expired") {
          if (body.error === "expired") removeSpawn(spawn.id);
          setTimeout(function () { window.HuntCamera.close(); }, 1600);
        }
        return { ok: false, message: body.message };
      })
      .catch(function () { return { ok: false, message: "Connection problem. Try again." }; });
  }

  // GPS

  function onPosition(pos) {
    me = { lat: pos.coords.latitude, lng: pos.coords.longitude, accuracy: pos.coords.accuracy };
    var ll = [me.lat, me.lng];
    if (!map.hasLayer(meMarker)) { meMarker.addTo(map); meAccuracy.addTo(map); catchRing.addTo(map); map.setView(ll, 18); }
    meMarker.setLatLng(ll);
    meAccuracy.setLatLng(ll).setRadius(me.accuracy);
    catchRing.setLatLng(ll).setRadius(catchRange());
    if (followMe) map.panTo(ll, { animate: true });
    refresh(false);
    if (selectedId) renderSheet();
  }

  function onPositionError(err) {
    var messages = {
      1: "Location is blocked. Allow location access for this site to play.",
      2: "Can't get a GPS fix right now. Try moving outdoors.",
      3: "Still looking for GPS…",
    };
    setStatus(messages[err.code] || "Location unavailable.");
  }

  if (!("geolocation" in navigator)) {
    setStatus("This browser can't share your location, so the hunt won't work here.");
  } else if (!window.isSecureContext) {
    setStatus("Location and camera need HTTPS. Open the site over https:// (or localhost) to play.");
  } else {
    navigator.geolocation.watchPosition(onPosition, onPositionError,
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 });
  }

  // Re-center button
  var recenter = L.control({ position: "bottomright" });
  recenter.onAdd = function () {
    var b = L.DomUtil.create("button", "hunt-recenter");
    b.type = "button"; b.title = "Center on me"; b.setAttribute("aria-label", "Center on me"); b.innerHTML = "◎";
    L.DomEvent.on(b, "click", function (e) { L.DomEvent.stop(e); followMe = true; if (me) map.setView([me.lat, me.lng], 18); });
    return b;
  };
  recenter.addTo(map);

  // Every second: tick countdowns, drop expired codes, maybe refresh.
  setInterval(function () {
    Object.keys(spawns).forEach(function (id) {
      var entry = spawns[id], left = secondsLeft(entry.data);
      if (left <= 0) { removeSpawn(+id); return; }
      var el = entry.marker.getElement();
      var t = el && el.querySelector(".spawn-pin-timer");
      if (t) t.textContent = mmss(left);
      if (el) el.classList.toggle("is-ending", left < 60);
    });
    if (selectedId && spawns[selectedId]) {
      var left = secondsLeft(spawns[selectedId].data);
      sheet.timer.textContent = mmss(left);
      window.HuntCamera.setTimer(mmss(left));
    }
    refresh(false);
  }, 1000);
})();
