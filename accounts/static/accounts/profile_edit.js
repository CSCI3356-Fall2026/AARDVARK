(function () {
    document.addEventListener("click", function(e) {
        if (e.target.classList.contains("remove-major")) {
            e.target.closest(".chip").remove()
        }
    });

    const majorSelect = document.getElementById("add-major");
    const container = document.getElementById("major-tags");

    majorSelect.addEventListener("change", function() {
        const value = majorSelect.value;
        majorSelect.value = "";
        if (!value) return;
        const existing = container.querySelectorAll('input[name="majors"]');
        for (const input of existing) {
            if (input.value === value) return;
        }
        const chip = document.createElement("span");
        chip.className = "chip chip-maroon";
        chip.textContent = value + " ";
        const hidden = document.createElement("input");
        hidden.type = "hidden";
        hidden.name = "majors";
        hidden.value = value;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "remove-major";
        remove.setAttribute("aria-label", "Remove " + value);
        remove.textContent = "×";
        chip.append(hidden, remove);
        container.insertBefore(chip, majorSelect);
    });
})();