(snippet) => {
  window.getSelection().removeAllRanges();
  if (!window.find(snippet, false, false, true, false, false, false)) return null;
  const selection = window.getSelection();
  if (!selection.rangeCount) return null;
  const range = selection.getRangeAt(0);
  const holder = range.startContainer.parentElement;
  if (holder) holder.scrollIntoView({ block: "center", behavior: "instant" });
  const rect = range.getBoundingClientRect();
  selection.removeAllRanges();
  if (rect.width < 2 || rect.height < 2) return null;
  if (rect.top < 0 || rect.bottom > window.innerHeight) return null;
  return [rect.left, rect.top, rect.width, rect.height];
}
