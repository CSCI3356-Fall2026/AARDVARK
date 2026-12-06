(() => {
  const input = document.getElementById('id_photo');
  const panel = document.getElementById('photo-cropper');
  if (!input || !panel) return;
  const source = document.getElementById('crop-source');
  const box = document.getElementById('crop-box');
  const preview = document.getElementById('crop-preview');
  const savedPreview = document.getElementById('saved-cover-preview');
  const error = document.getElementById('crop-error');
  const status = document.getElementById('crop-status');
  const clear = document.getElementById('photo-clear_id');
  const fields = ['x', 'y', 'width', 'height'].map(n => document.getElementById('id_crop_' + n));
  let rect = [0, 0, 100, 100], ready = false, objectURL = null, revision = 0;
  const clamp = (n, low, high) => Math.max(low, Math.min(high, Math.round(n)));
  function resetFields() { fields.forEach(f => { f.value = ''; }); }
  function draw(changed) {
    const [x, y, w, h] = rect;
    box.style.cssText = `left:${x}%;top:${y}%;width:${w}%;height:${h}%;`;
    if (changed) fields.forEach((f, i) => { f.value = rect[i]; });
    const sx = Math.floor(source.naturalWidth * x / 100), sy = Math.floor(source.naturalHeight * y / 100);
    const sw = Math.max(1, Math.floor(source.naturalWidth * (x + w) / 100) - sx);
    const sh = Math.max(1, Math.floor(source.naturalHeight * (y + h) / 100) - sy);
    // Match the detail banner's 3.5:1 frame and bottom-aligned object-fit: cover.
    let frameW = sw, frameH = sh;
    if (sw / sh > 3.5) frameW = sh * 3.5;
    else frameH = sw / 3.5;
    preview.width = 840; preview.height = 240;
    preview.getContext('2d').drawImage(source, sx + (sw-frameW)/2, sy + (sh-frameH),
      frameW, frameH, 0, 0, preview.width, preview.height);
    preview.hidden = false;
    if (savedPreview) savedPreview.hidden = true;
    status.textContent = `Preview updates as you crop. Save the event to apply your changes.`;
  }
  async function load(url) {
    const version = ++revision;
    ready = false; panel.hidden = true; preview.hidden = true; resetFields(); error.textContent = '';
    if (savedPreview) savedPreview.hidden = !url || Boolean(clear && clear.checked);
    if (!url) return;
    // Existing covers may come from signed object-storage URLs.
    source.crossOrigin = "anonymous";
    source.src = url;
    try {
      await source.decode();
      if (version !== revision) return;
      if (source.naturalWidth * source.naturalHeight > 20000000) throw new Error();
      source.parentElement.style.setProperty('--crop-width', `${320 * source.naturalWidth / source.naturalHeight}px`);
      rect = [0, 0, 100, 100]; ready = true; panel.hidden = false; draw(false);
      if (savedPreview && !objectURL) { preview.hidden = true; savedPreview.hidden = false; }
    } catch (_) { if (version === revision) error.textContent = 'Cannot preview this image. Choose a JPG, PNG, or WebP under 5 MB and 20 megapixels.'; }
  }
  input.addEventListener('change', () => {
    if (objectURL) URL.revokeObjectURL(objectURL);
    const file = input.files[0];
    if (clear && file) clear.checked = false;
    if (file && file.size > 5 * 1024 * 1024) {
      load(null); error.textContent = 'Please choose a photo under 5 MB.'; return;
    }
    objectURL = file ? URL.createObjectURL(file) : null;
    load(objectURL || panel.dataset.photo);
  });
  if (clear) clear.addEventListener('change', () => load(clear.checked ? null : (objectURL || panel.dataset.photo)));
  function adjust(mode, start, dx, dy) {
    rect = start.slice();
    if (mode === 'move') { rect[0] = clamp(start[0] + dx, 0, 100 - start[2]); rect[1] = clamp(start[1] + dy, 0, 100 - start[3]); }
    else {
      let left = start[0], top = start[1], right = left + start[2], bottom = top + start[3];
      if (mode.includes('w')) left = clamp(left + dx, 0, right - 1);
      if (mode.includes('e')) right = clamp(right + dx, left + 1, 100);
      if (mode.includes('n')) top = clamp(top + dy, 0, bottom - 1);
      if (mode.includes('s')) bottom = clamp(bottom + dy, top + 1, 100);
      rect = [left, top, right - left, bottom - top];
    }
    draw(true);
  }
  for (const mode of ['move', 'n', 'ne', 'e', 'se', 's', 'sw', 'w', 'nw']) {
    const control = document.getElementById('crop-' + mode); let drag = null;
    control.addEventListener('pointerdown', e => {
      if (!ready) return; e.preventDefault(); control.setPointerCapture(e.pointerId);
      drag = {x:e.clientX, y:e.clientY, rect:rect.slice(), bounds:source.getBoundingClientRect()};
    });
    control.addEventListener('pointermove', e => {
      if (!drag) return;
      adjust(mode, drag.rect, (e.clientX-drag.x)*100/drag.bounds.width, (e.clientY-drag.y)*100/drag.bounds.height);
    });
    control.addEventListener('lostpointercapture', () => { drag = null; });
    control.addEventListener('keydown', e => {
      const delta = {ArrowLeft:[-1,0], ArrowRight:[1,0], ArrowUp:[0,-1], ArrowDown:[0,1]}[e.key];
      if (!delta || !ready) return; e.preventDefault(); adjust(mode, rect, ...delta);
    });
  }
  document.getElementById('crop-reset').addEventListener('click', () => { rect=[0,0,100,100]; draw(true); });
  load(panel.dataset.photo);
})();
