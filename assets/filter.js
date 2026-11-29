// Filters the build cards by pinned, live demo, stack and sector.
// Chips in the same row combine with OR; rows combine with AND.
(function () {
  const filters = document.querySelector(".filters");
  if (!filters) return;
  const cards = Array.from(document.querySelectorAll(".card[data-stack]"));
  const count = filters.querySelector(".count");
  const lanes = Array.from(document.querySelectorAll(".lane"));

  function active() {
    const chosen = {};
    filters.querySelectorAll('.chip[aria-pressed="true"]').forEach((chip) => {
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
    lanes.forEach((lane) => {
      const laneCards = lane.querySelectorAll(".card[data-stack]");
      const anyShown = Array.from(laneCards).some((card) => !card.hidden);
      lane.classList.toggle("empty", laneCards.length > 0 && !anyShown);
    });
    const filtering = Object.keys(chosen).length > 0;
    count.textContent = filtering ? `Showing ${shown} of ${cards.length} builds` : `${cards.length} builds`;
  }

  filters.addEventListener("click", (event) => {
    const chip = event.target.closest(".chip");
    if (!chip) return;
    chip.setAttribute("aria-pressed", chip.getAttribute("aria-pressed") === "true" ? "false" : "true");
    apply();
  });
  apply();
})();
