"use strict";
const q = document.querySelector("#query");
if (q) {
  const cards = [...document.querySelectorAll("[data-search]")];
  const filter = () => {
    const terms = q.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    let count = 0;
    for (const card of cards) {
      card.hidden = !terms.every(term => card.dataset.search.toLowerCase().includes(term));
      if (!card.hidden) count++;
    }
    for (const section of document.querySelectorAll("main section")) {
      section.hidden = !section.querySelector("[data-search]:not([hidden])");
    }
    document.querySelector("#search-count").textContent = count + " matching entries";
  };
  q.addEventListener("input", filter);
  filter();
}
const since = document.querySelector("#since");
if (since) {
  const cards = [...document.querySelectorAll("#changes article")];
  const filter = () => cards.forEach((card, i) => {card.hidden = cards.length - i <= Number(since.value);});
  since.addEventListener("input", filter);
  filter();
}
if (location.hash.startsWith("#revision-")) {
  const target = document.getElementById(location.hash.slice(1));
  if (target && target.tagName === "DETAILS") target.open = true;
}
