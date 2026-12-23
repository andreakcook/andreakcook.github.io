// Filters the builds by live demo, stack and sector.
// Chips in the same row combine with OR; rows combine with AND.
(function () {
  const filters = document.querySelector(".filters");
  if (!filters) return;
  const cards = Array.from(document.querySelectorAll(".card[data-stack]"));
  const chips = Array.from(filters.querySelectorAll(".chip"));
  const count = filters.querySelector(".count");
  const empty = filters.querySelector(".empty");
  const outcomes = Array.from(document.querySelectorAll(".outcome"));
  const grids = Array.from(document.querySelectorAll(".cards"));

  function active() {
    const chosen = {};
    chips.filter((chip) => chip.getAttribute("aria-pressed") === "true").forEach((chip) => {
      (chosen[chip.dataset.filter] ||= []).push(chip.dataset.value);
    });
    return chosen;
  }

  function matches(card, chosen) {
    return Object.entries(chosen).every(([key, values]) => {
      const have = (card.dataset[key] || "").split(" ");
      return values.some((value) => have.includes(value));
    });
  }

  function apply() {
    const chosen = active();
    let shown = 0;
    cards.forEach((card) => {
      const keep = matches(card, chosen);
      card.hidden = !keep;
      if (keep) shown += 1;
    });
    // An outcome with no visible build, feature or card, drops out with its heading.
    outcomes.forEach((outcome) => {
      outcome.hidden = !outcome.querySelector(".card[data-stack]:not([hidden])");
    });
    // A card list with no visible card takes no space.
    grids.forEach((grid) => {
      grid.hidden = !grid.querySelector(".card:not([hidden])");
    });
    const filtering = Object.keys(chosen).length > 0;
    count.textContent = filtering ? `Showing ${shown} of ${cards.length} solutions` : `${cards.length} solutions`;
    // With nothing left to show, say so and offer the way back.
    empty.hidden = shown > 0;
  }

  function clear() {
    chips.forEach((chip) => chip.setAttribute("aria-pressed", "false"));
    apply();
    // The button that was clicked is hidden again, so hand the keyboard back to the first chip.
    chips[0].focus();
  }

  filters.addEventListener("click", (event) => {
    if (event.target.closest(".clear")) {
      clear();
      return;
    }
    const chip = event.target.closest(".chip");
    if (!chip) return;
    chip.setAttribute("aria-pressed", chip.getAttribute("aria-pressed") === "true" ? "false" : "true");
    apply();
  });
  apply();
})();
