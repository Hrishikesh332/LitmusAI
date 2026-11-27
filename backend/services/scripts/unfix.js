() => {
  for (const el of document.querySelectorAll("body *")) {
    const position = getComputedStyle(el).position;
    if (position === "sticky") el.style.setProperty("position", "relative", "important");
    if (position !== "fixed") continue;
    if (el.getBoundingClientRect().top <= 4) {
      el.style.setProperty("position", "absolute", "important");
    } else {
      el.setAttribute("data-taste-unfixed", "overlay");
      el.style.setProperty("display", "none", "important");
    }
  }
  window.scrollTo(0, 0);
}
