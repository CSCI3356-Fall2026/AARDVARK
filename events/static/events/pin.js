// Map pin picker on the event form: tap or drag on the campus map; arrow keys nudge; values go to map_x / map_y.
document.querySelectorAll("[data-pin-picker]").forEach(function (box) {
  var form = box.closest("form"), pin = box.querySelector(".pin-handle"), clear = form.querySelector("[data-pin-clear]");
  var ix = form.querySelector("[name=map_x]"), iy = form.querySelector("[name=map_y]");
  function place(x, y) {
    x = Math.min(100, Math.max(0, x)); y = Math.min(100, Math.max(0, y));
    pin.style.setProperty("--x", x + "%"); pin.style.setProperty("--y", y + "%");
    ix.value = x.toFixed(2); iy.value = y.toFixed(2);
    pin.hidden = false; clear.hidden = false;
  }
  function fromEvent(e) {
    var r = box.getBoundingClientRect();
    place((e.clientX - r.left) / r.width * 100, (e.clientY - r.top) / r.height * 100);
  }
  box.addEventListener("pointerdown", function (e) { box.setPointerCapture(e.pointerId); fromEvent(e); e.preventDefault(); });
  box.addEventListener("pointermove", function (e) { if (box.hasPointerCapture(e.pointerId)) fromEvent(e); });
  pin.addEventListener("keydown", function (e) {
    var d = {ArrowLeft: [-0.5, 0], ArrowRight: [0.5, 0], ArrowUp: [0, -0.5], ArrowDown: [0, 0.5]}[e.key];
    if (d) { place(+ix.value + d[0], +iy.value + d[1]); e.preventDefault(); }
  });
  clear.addEventListener("click", function () { ix.value = ""; iy.value = ""; pin.hidden = true; clear.hidden = true; });
});
