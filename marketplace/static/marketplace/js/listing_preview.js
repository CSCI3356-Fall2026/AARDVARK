// Presentation only. Django validates and persists the listing on submission.
(() => {
  const form = document.getElementById("listing-form");
  if (!form) return;
  const title = document.getElementById("listing-preview-title");
  const price = document.getElementById("listing-preview-price");
  const description = document.getElementById("listing-preview-description");
  const image = document.getElementById("listing-preview-image");
  const placeholder = document.getElementById("listing-preview-placeholder");
  const originalPhoto = image.getAttribute("src") || "";
  let photoURL = "";
  function previewText() {
    title.textContent = form.elements.title.value.trim() || "Listing title";
    const value = form.elements.price.value;
    price.textContent = value !== "" && Number.isFinite(Number(value)) ? `$${Number(value).toFixed(2)}` : "Price";
    description.textContent = form.elements.description.value.trim() || "Description";
  }
  function previewPhoto() {
    if (photoURL) URL.revokeObjectURL(photoURL);
    photoURL = "";
    const file = form.elements.photo.files[0];
    const clear = form.elements["photo-clear"]?.checked;
    if (file && ["image/jpeg", "image/png", "image/webp"].includes(file.type) && file.size <= 5 * 1024 * 1024) {
      photoURL = URL.createObjectURL(file);
    }
    const source = photoURL || (clear ? "" : originalPhoto);
    image.hidden = !source;
    placeholder.hidden = !!source;
    if (source) image.src = source;
    else image.removeAttribute("src");
  }
  for (const name of ["title", "price", "description"]) form.elements[name].addEventListener("input", previewText);
  form.elements.photo.addEventListener("change", previewPhoto);
  form.elements["photo-clear"]?.addEventListener("change", previewPhoto);
  image.addEventListener("error", () => { image.hidden = true; placeholder.hidden = false; });
  window.addEventListener("pagehide", () => { if (photoURL) URL.revokeObjectURL(photoURL); });
  previewText();
})();
