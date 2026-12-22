// Opens each exhibit picture in a full-size viewer instead of leaving the page for the bare image file.
// Without JavaScript the picture is still an ordinary link to the image.
(function () {
  if (typeof HTMLDialogElement !== "function") return;
  if (!document.querySelector(".card .shot")) return;
  document.documentElement.classList.add("has-viewer");

  const dialog = document.createElement("dialog");
  dialog.className = "viewer";
  dialog.setAttribute("aria-label", "Exhibit viewer");
  dialog.innerHTML =
    '<div class="bar">' +
    '<p class="cap"><strong></strong><span></span></p>' +
    '<button type="button" class="prev" aria-label="Previous exhibit">Previous</button>' +
    '<button type="button" class="next" aria-label="Next exhibit">Next</button>' +
    '<a class="open" target="_blank" rel="noopener">Open image in a new tab</a>' +
    '<button type="button" class="close">Close</button>' +
    '<p class="hint">Click the picture to switch between fit-to-screen and actual size. Arrow keys move between exhibits. Esc closes.</p>' +
    "</div>" +
    '<div class="stage"><img alt=""></div>';
  document.body.appendChild(dialog);

  const title = dialog.querySelector(".cap strong");
  const detail = dialog.querySelector(".cap span");
  const image = dialog.querySelector(".stage img");
  const stage = dialog.querySelector(".stage");
  const openLink = dialog.querySelector(".open");
  const previous = dialog.querySelector(".prev");
  const next = dialog.querySelector(".next");
  let group = [];
  let index = 0;
  let opener = null;

  function show(position) {
    index = position;
    const link = group[index];
    const thumb = link.querySelector("img");
    title.textContent = link.querySelector("strong").textContent;
    detail.textContent = link.querySelector(".label").textContent + " of " + group.length;
    image.src = link.href;
    image.alt = thumb ? thumb.alt : "";
    openLink.href = link.href;
    previous.disabled = index === 0;
    next.disabled = index === group.length - 1;
    dialog.classList.remove("full");
    stage.scrollTo(0, 0);
  }

  function open(link) {
    opener = link;
    group = Array.from(link.closest(".card").querySelectorAll(".shot"));
    show(group.indexOf(link));
    dialog.showModal();
    document.body.style.overflow = "hidden";
    dialog.querySelector(".close").focus();
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest(".card .shot");
    if (!link || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    open(link);
  });

  previous.addEventListener("click", () => show(index - 1));
  next.addEventListener("click", () => show(index + 1));
  dialog.querySelector(".close").addEventListener("click", () => dialog.close());
  image.addEventListener("click", (event) => {
    event.stopPropagation();
    dialog.classList.toggle("full");
  });
  stage.addEventListener("click", () => dialog.close());
  dialog.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft" && index > 0) show(index - 1);
    if (event.key === "ArrowRight" && index < group.length - 1) show(index + 1);
  });
  dialog.addEventListener("close", () => {
    document.body.style.overflow = "";
    if (opener) opener.focus();
  });
})();
