// Campus Hunt camera view. Shows the back camera full screen with the code floating in the world:
// each code sits at its own compass direction, so you turn around to find it (arrows point the way).
// Phones without a compass, and laptops, get the code drifting in the middle of the screen instead.
// Tapping the code calls onCatch(), which asks the server; the server does all the real checks.
(function () {
  "use strict";

  var FIELD_OF_VIEW = 60;   // degrees of the world visible across the screen
  var CODE_SIZE = 168;      // matches .floating-code in hunt.css

  var $ = function (id) { return document.getElementById(id); };
  var root, video, fallback, code, canvas, arrow, timerEl, hint, flash, toast;
  var state = null;         // the open session, or null when the camera is closed

  function els() {
    if (root) return;
    root = $("hunt-camera"); video = $("camera-video"); fallback = $("camera-fallback");
    code = $("floating-code"); canvas = $("floating-canvas"); arrow = $("camera-arrow");
    timerEl = $("camera-timer"); hint = $("camera-hint"); flash = $("camera-flash"); toast = $("camera-toast");
    code.addEventListener("click", tryCatch);
    document.addEventListener("keydown", function (e) { if (state && e.key === "Escape") close(); });
  }

  // Camera

  function startVideo() {
    var media = navigator.mediaDevices;
    if (!media || !media.getUserMedia || !window.isSecureContext) { showFallback(); return; }
    media.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false })
      .then(function (stream) {
        if (!state) { stopStream(stream); return; }   // closed while the permission prompt was up
        state.stream = stream;
        video.srcObject = stream;
        video.hidden = false;
        fallback.hidden = true;
        var played = video.play();
        if (played && played.catch) played.catch(function () {});
      })
      .catch(showFallback);
  }

  function showFallback() {
    if (!state) return;
    video.hidden = true;
    fallback.hidden = false;
  }

  function stopStream(stream) {
    if (stream) stream.getTracks().forEach(function (track) { track.stop(); });
  }

  // Compass

  // How far the screen is turned from upright (0, 90, 180 or 270), so a sideways phone still points right.
  function screenAngle() {
    if (screen.orientation && typeof screen.orientation.angle === "number") return screen.orientation.angle;
    return typeof window.orientation === "number" ? window.orientation : 0;     // older iPhones
  }

  function headingFrom(e) {
    var h = null;
    if (typeof e.webkitCompassHeading === "number") h = e.webkitCompassHeading;   // iPhone
    else if (e.absolute && typeof e.alpha === "number") h = 360 - e.alpha;        // Android
    return h === null ? null : (h + screenAngle() + 720) % 360;
  }

  function onOrientation(e) {
    if (!state) return;
    var h = headingFrom(e);
    if (h === null) return;
    // Smooth the reading so the code doesn't jitter.
    if (state.heading === null) state.heading = h;
    else state.heading = (state.heading + angleDiff(h, state.heading) * 0.25 + 360) % 360;
  }

  function startCompass() {
    var Orientation = window.DeviceOrientationEvent;
    if (!Orientation) return;
    function listen() {
      window.addEventListener("deviceorientationabsolute", onOrientation);
      window.addEventListener("deviceorientation", onOrientation);
    }
    // iPhones ask for permission, and only from a tap (open() runs from the button's click).
    if (typeof Orientation.requestPermission === "function") {
      Orientation.requestPermission().then(function (answer) { if (answer === "granted") listen(); }).catch(function () {});
    } else {
      listen();
    }
  }

  function stopCompass() {
    window.removeEventListener("deviceorientationabsolute", onOrientation);
    window.removeEventListener("deviceorientation", onOrientation);
  }

  // -180..180: how far `a` is clockwise from `b`.
  function angleDiff(a, b) { return ((a - b + 540) % 360) - 180; }

  // Where the code sits in the world: a direction that comes from its id, the same every time.
  function bearingFor(spawn) { return (Math.imul(spawn.id | 0, 2654435761) >>> 0) % 360; }

  // Drawing loop

  function frame(now) {
    if (!state) return;
    var w = root.clientWidth, h = root.clientHeight;
    var t = now / 1000;
    var bob = Math.sin(t * 1.6) * 12;
    var tilt = Math.sin(t * 0.9) * 6;
    var x, y = h * 0.42 - CODE_SIZE / 2 + bob, offscreen = 0;

    if (state.heading === null) {
      // No compass: drift around the middle of the screen.
      x = w / 2 - CODE_SIZE / 2 + Math.sin(t * 0.7) * Math.min(60, w * 0.12);
    } else {
      var off = angleDiff(state.bearing, state.heading);          // + means turn right
      x = w / 2 - CODE_SIZE / 2 + (off / (FIELD_OF_VIEW / 2)) * (w / 2);
      if (x < -CODE_SIZE) offscreen = -1;
      else if (x > w) offscreen = 1;
    }

    code.style.transform = "translate(" + x.toFixed(1) + "px," + y.toFixed(1) + "px) rotate(" + tilt.toFixed(2) + "deg)";
    code.style.visibility = offscreen ? "hidden" : "visible";
    arrow.hidden = !offscreen;
    arrow.className = "camera-arrow" + (offscreen < 0 ? " left" : offscreen > 0 ? " right" : "");
    if (!state.busy && !state.done) {
      hint.textContent = offscreen ? "Turn " + (offscreen < 0 ? "left" : "right") + " to find the code." : "Tap the code to catch it!";
    }
    state.raf = requestAnimationFrame(frame);
  }

  // Catching

  function showToast(message, good) {
    toast.textContent = message;
    toast.className = "camera-toast " + (good ? "good" : "bad");
    toast.hidden = false;
    clearTimeout(state && state.toastTimer);
    if (state) state.toastTimer = setTimeout(function () { toast.hidden = true; }, good ? 2200 : 2600);
  }

  function tryCatch() {
    if (!state || state.busy || state.done) return;
    state.busy = true;
    hint.textContent = "Catching…";
    flash.classList.remove("go");
    void flash.offsetWidth;            // restart the flash animation
    flash.classList.add("go");
    var session = state;
    Promise.resolve(session.onCatch())
      .then(function (result) {
        if (state !== session) return;
        session.busy = false;
        result = result || { ok: false, message: "Couldn't catch it. Try again." };
        showToast(result.message || (result.ok ? "Caught!" : "Couldn't catch it."), result.ok);
        if (result.ok) {
          session.done = true;
          code.classList.add("caught");
          hint.textContent = "Caught! Heading back to the map…";
          setTimeout(function () { if (state === session) close(); }, 1800);
        }
      });
  }

  // Public API used by hunt.js

  function open(options) {
    els();
    if (state) close();
    var spawn = options.spawn;
    state = {
      spawn: spawn, onCatch: options.onCatch, bearing: bearingFor(spawn), heading: null,
      stream: null, raf: 0, busy: false, done: false, toastTimer: 0,
    };

    window.QrPattern.draw(canvas, spawn.id);
    code.className = "floating-code rarity-" + spawn.rarity;
    code.setAttribute("aria-label", "Catch this " + spawn.rarity + " code, " + spawn.points + " points");
    toast.hidden = true;
    arrow.hidden = true;
    root.hidden = false;
    document.body.classList.add("hunt-camera-open");

    startCompass();
    startVideo();
    state.raf = requestAnimationFrame(frame);
    code.focus({ preventScroll: true });
  }

  function close() {
    if (!state) return;
    cancelAnimationFrame(state.raf);
    clearTimeout(state.toastTimer);
    stopStream(state.stream);
    stopCompass();
    state = null;
    video.srcObject = null;
    root.hidden = true;
    code.classList.remove("caught");
    document.body.classList.remove("hunt-camera-open");
  }

  function setTimer(text) {
    els();
    timerEl.textContent = "⏱ " + text;
  }

  function currentSpawnId() { return state ? state.spawn.id : null; }

  // The code ran out of time (or left the map) while the camera was open: fade it out and close.
  function vanish(message) {
    if (!state || state.done) return;
    var session = state;
    session.done = true;
    code.classList.add("caught");
    hint.textContent = "Back to the map…";
    showToast(message, false);
    setTimeout(function () { if (state === session) close(); }, 1600);
  }

  window.HuntCamera = { open: open, close: close, setTimer: setTimer, currentSpawnId: currentSpawnId, vanish: vanish };
})();
