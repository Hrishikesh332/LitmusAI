(snippet) => {
  window.getSelection().removeAllRanges();
  if (!window.find(snippet, false, false, true, false, false, false)) return null;
  const selection = window.getSelection();
  if (!selection.rangeCount) return null;
  const range = selection.getRangeAt(0);
  const holder = range.startContainer.parentElement;
  if (holder) holder.scrollIntoView({ block: "center" });
  const rect = range.getBoundingClientRect();
  selection.removeAllRanges();
  if (rect.width < 2 || rect.height < 2) return null;
  const pad = 8;
  const mark = document.createElement("div");
  mark.style.cssText = `position:fixed;left:${rect.left - pad}px;top:${rect.top - pad}px;width:${rect.width + pad * 2}px;height:${rect.height + pad * 2}px;border:3px solid #C8372D;border-radius:6px;z-index:2147483647;pointer-events:none;`;
  document.body.appendChild(mark);
  return [rect.left, rect.top, rect.width, rect.height];
}
