(function () {
    //Shared functions for Interest and Major chips
    function makeChip(value, inputName, chipClass, removeClass) {
        const chip = document.createElement("span");
        chip.className = chipClass;
        chip.textContent = value + " ";
        const hidden = document.createElement("input");
        hidden.type = "hidden";
        hidden.name = inputName;
        hidden.value = value;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = removeClass;
        remove.setAttribute("aria-label", "Remove " + value);
        remove.textContent = "×";
        chip.append(hidden, remove);
        return chip;
    }

    function alreadyAdded(container, inputName, value) {
        const inputs = container.querySelectorAll('input[name="' + inputName + '"]');
        for (const input of inputs) {
            if (input.value.toLowerCase() === value.toLowerCase()) return true;
        }
        return false;
    }
   
    document.addEventListener("click", function(e) {
        if (e.target.classList.contains("remove-major") || e.target.classList.contains("remove-interest")) {
            e.target.closest(".chip").remove()
        }
    });
// Major chips
    const majorSelect = document.getElementById("add-major");
    const majorContainer = document.getElementById("major-tags");

    majorSelect.addEventListener("change", function() {
        const value = majorSelect.value;
        majorSelect.value = "";
        if (!value || alreadyAdded(majorContainer, "majors", value)) return;
        const chip = makeChip(value, "majors", "chip chip-maroon", "remove-major");
        majorContainer.insertBefore(chip, majorSelect);
    });
// Minor chips (same list as majors)
    const minorSelect = document.getElementById("add-minor");
    const minorContainer = document.getElementById("minor-tags");

    minorSelect.addEventListener("change", function() {
        const value = minorSelect.value;
        minorSelect.value = "";
        if (!value || alreadyAdded(minorContainer, "minors", value)) return;
        const chip = makeChip(value, "minors", "chip chip-outline", "remove-major");
        minorContainer.insertBefore(chip, minorSelect);
    });
// Interest chips
    const MAX_TAGS = 10;
    const tagInput = document.getElementById("add-interest");
    const tagContainer = document.getElementById("interest-tags");
    const suggestions = Array.from(document.querySelectorAll("#interest-suggestions option")).map(function (option) { return option.value; });

    function addInterest(interest_tag) {
        const typed = interest_tag.trim().replace(/\s+/g, " ").slice(0,100);
        if (!typed) return;
        const match = suggestions.find(function (suggestion) {
            return suggestion.toLowerCase() === typed.toLowerCase();
        });
        const tag = match || typed;
        if (alreadyAdded(tagContainer, "interests", tag)) return;
        if (tagContainer.querySelectorAll('input[name="interests"]').length >= MAX_TAGS) return;
        const chip = makeChip(tag, "interests", "chip", "remove-interest");
        tagContainer.insertBefore(chip, tagInput);
    }
    tagInput.addEventListener("keydown", function(e) {
        if (e.key === "Enter") {
            e.preventDefault();
            addInterest(tagInput.value);
            tagInput.value = "";
        }
    });
    tagInput.addEventListener("input", function (e) {
        const pickedFromList = !e.inputType || e.inputType === "insertReplacementText";
        if (pickedFromList && suggestions.includes(tagInput.value)) {
            addInterest(tagInput.value);
            tagInput.value = "";
        }
    });
    document.getElementById("profile-form").addEventListener("submit", function () {
        if (tagInput.value.trim()) {
            addInterest(tagInput.value);
            tagInput.value = "";
        }
    });
//photo preview
    const photoInput = document.getElementById("id_photo");
    const photoPreview = document.getElementById("photo-preview");
    const photoBlank = document.getElementById("photo-blank");
    const removePhoto = document.getElementById("id_remove_photo");
    const savedPhoto = photoPreview.getAttribute("src");
    removePhoto?.addEventListener("change", function () {
        if (removePhoto.checked) { photoInput.value = ""; photoPreview.hidden = true; photoBlank.hidden = false; }
        else { photoPreview.src = savedPhoto; photoPreview.hidden = !savedPhoto; photoBlank.hidden = !!savedPhoto; }
    });
    photoInput.addEventListener("change", function() {
        const file = photoInput.files[0];
        if (!file) return;
        if (removePhoto) removePhoto.checked = false;
        photoPreview.src = URL.createObjectURL(file);
        photoPreview.hidden = false;
        photoBlank.hidden = true;
        // edits required here!!
    });
})();