// Draws a QR-style pattern for a Campus Hunt code: three finder squares plus random-looking
// modules that come from the code's id, so the same code always looks the same.
(function () {
  "use strict";

  var SIZE = 21; // modules per side, like a version-1 QR code

  // Small seeded random number generator (mulberry32).
  function rng(seed) {
    var t = seed >>> 0;
    return function () {
      t = (t + 0x6d2b79f5) >>> 0;
      var r = Math.imul(t ^ (t >>> 15), 1 | t);
      r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r;
      return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
    };
  }

  function inFinder(x, y) {
    var corners = [[0, 0], [SIZE - 7, 0], [0, SIZE - 7]];
    for (var i = 0; i < corners.length; i++) {
      var cx = corners[i][0], cy = corners[i][1];
      if (x >= cx - 1 && x <= cx + 7 && y >= cy - 1 && y <= cy + 7) return true;
    }
    return false;
  }

  function drawFinder(ctx, x, y, cell, ink) {
    ctx.fillStyle = ink; ctx.fillRect(x * cell, y * cell, 7 * cell, 7 * cell);
    ctx.fillStyle = "#fff"; ctx.fillRect((x + 1) * cell, (y + 1) * cell, 5 * cell, 5 * cell);
    ctx.fillStyle = ink; ctx.fillRect((x + 2) * cell, (y + 2) * cell, 3 * cell, 3 * cell);
  }

  function draw(canvas, seed, options) {
    options = options || {};
    var ink = options.ink || "#141414";
    var ctx = canvas.getContext("2d");
    var cell = Math.floor(canvas.width / SIZE);
    var offset = Math.floor((canvas.width - cell * SIZE) / 2);
    var random = rng(Math.imul(seed | 0, 2654435761));

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.translate(offset, offset);

    ctx.fillStyle = ink;
    for (var y = 0; y < SIZE; y++) {
      for (var x = 0; x < SIZE; x++) {
        if (inFinder(x, y)) continue;
        if (random() < 0.5) ctx.fillRect(x * cell, y * cell, cell, cell);
      }
    }
    drawFinder(ctx, 0, 0, cell, ink);
    drawFinder(ctx, SIZE - 7, 0, cell, ink);
    drawFinder(ctx, 0, SIZE - 7, cell, ink);
  }

  window.QrPattern = { draw: draw };
})();
