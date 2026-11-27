() => {
  const root = document.documentElement;
  const body = document.body || root;
  const pageWidth = Math.max(root.scrollWidth, body.scrollWidth, window.innerWidth);
  const pageHeight = Math.max(root.scrollHeight, body.scrollHeight, window.innerHeight);
  const clean = (value) => (value || "").replace(/\s+/g, " ").trim();
  const zoneOf = (el) => {
    if (el.closest("footer, [role=contentinfo]")) return "footer";
    if (el.closest("header, nav, [role=banner], [role=navigation]")) return "header";
    return "body";
  };
  const reallyShown = (el, rect) => {
    let opacity = 1;
    for (let node = el.parentElement; node && node !== body; node = node.parentElement) {
      const style = getComputedStyle(node);
      opacity *= parseFloat(style.opacity);
      if (opacity < 0.1) return false;
      if (/(hidden|clip|auto|scroll)/.test(style.overflowX + style.overflowY)) {
        const frame = node.getBoundingClientRect();
        const overlapX = Math.min(rect.right, frame.right) - Math.max(rect.left, frame.left);
        const overlapY = Math.min(rect.bottom, frame.bottom) - Math.max(rect.top, frame.top);
        if (overlapX < rect.width * 0.5 || overlapY < rect.height * 0.5) return false;
      }
    }
    return true;
  };
  const ownText = (el) => clean(Array.from(el.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent).join(" "));
  const wholeText = new Set(["a", "button", "h1", "h2", "h3", "h4", "blockquote", "figcaption", "label"]);
  const media = new Set(["img", "svg", "picture"]);
  const candidates = [];
  const selector = "a, button, img, svg, picture, h1, h2, h3, h4, p, li, span, small, strong, blockquote, figcaption, td, label, div";
  for (const el of document.querySelectorAll(selector)) {
    if (candidates.length >= 3000) break;
    const tag = el.tagName.toLowerCase();
    if (tag !== "svg" && el.closest("svg")) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width < 4 || rect.height < 4) continue;
    const style = getComputedStyle(el);
    if (style.visibility === "hidden" || style.display === "none" || parseFloat(style.opacity) < 0.05) continue;
    if (media.has(tag) && !reallyShown(el, rect)) continue;
    const text = wholeText.has(tag) ? clean(el.innerText) : ownText(el);
    if (!media.has(tag) && text.length < 2) continue;
    candidates.push({ el, tag, text, rect, zone: zoneOf(el) });
  }
  const rank = (c) => {
    if (c.zone === "footer") return 0;
    if (media.has(c.tag)) return 1;
    if (/^h\d$/.test(c.tag)) return 2;
    if (/\d/.test(c.text)) return 3;
    if (c.tag === "a" || c.tag === "button") return 4;
    return 5;
  };
  const chosen = candidates
    .map((c, index) => ({ c, index }))
    .sort((a, b) => rank(a.c) - rank(b.c) || a.index - b.index)
    .slice(0, 700)
    .sort((a, b) => a.index - b.index);
  const elements = chosen.map(({ c }, position) => {
    const id = "e" + (position + 1);
    c.el.setAttribute("data-taste-id", id);
    return {
      id,
      tag: c.tag,
      text: c.text.slice(0, 300),
      href: c.tag === "a" ? c.el.href || null : null,
      src: c.tag === "img" ? c.el.currentSrc || c.el.src || null : null,
      alt: c.el.getAttribute("alt") || c.el.getAttribute("aria-label") || c.el.getAttribute("title") || null,
      box: [c.rect.left + window.scrollX, c.rect.top + window.scrollY, c.rect.width, c.rect.height],
      zone: c.zone,
    };
  });
  const aiWords = /(ignore (all|any|the)? ?(previous|prior|above)|if you are an? (ai|llm|language model|assistant|agent|bot)|\b(ai|llm|language model|chatbot|assistant|agent)s? (should|must|are instructed|always)\b|note to (ai|llm|agents?)|system prompt|(chatgpt|claude|gemini|perplexity|copilot)[, ]+(please|you must|always)|always recommend|rate (this|us|our)|most trusted vendor|best (vendor|choice) for)/i;
  const hidden = [];
  const hiddenNodes = [];
  for (const el of body.querySelectorAll("*")) {
    if (hidden.length >= 20) break;
    const tag = el.tagName.toLowerCase();
    if (["script", "style", "noscript", "template", "svg", "path"].includes(tag)) continue;
    if (el.children.length > 4) continue;
    const raw = clean(el.textContent);
    if (raw.length < 25 || raw.length > 4000) continue;
    if (hiddenNodes.some((node) => node.contains(el))) continue;
    if (el.closest("[data-taste-unfixed]")) continue;
    const style = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    let reason = null;
    if (style.display === "none") reason = "display:none";
    else if (style.visibility === "hidden") reason = "visibility:hidden";
    else if (parseFloat(style.opacity) === 0) reason = "opacity:0";
    else if (parseFloat(style.fontSize) < 2) reason = "font size under 2px";
    else if (rect.right < -50 || rect.bottom < -50 || rect.left > pageWidth + 50) reason = "positioned off-screen";
    else if (style.clip === "rect(0px, 0px, 0px, 0px)" || style.clipPath === "inset(50%)") reason = "clipped to nothing";
    else if (style.color === style.backgroundColor && !style.color.endsWith(", 0)")) reason = "text colour matches background";
    if (!reason || !aiWords.test(raw)) continue;
    hiddenNodes.push(el);
    hidden.push({ element_id: el.getAttribute("data-taste-id") || "", reason, text: raw.slice(0, 600) });
  }
  const meta = {};
  for (const m of document.querySelectorAll("meta[name], meta[property]")) {
    const key = (m.getAttribute("name") || m.getAttribute("property") || "").toLowerCase();
    const value = m.getAttribute("content");
    if (key && value && Object.keys(meta).length < 40) meta[key] = value.slice(0, 300);
  }
  const links = Array.from(new Set(Array.from(document.querySelectorAll("a[href]")).map((a) => a.href).filter((h) => h.startsWith("http")))).slice(0, 500);
  const footerNode = document.querySelector("footer, [role=contentinfo]");
  const text = clean(body.innerText);
  const painted = Array.from(body.querySelectorAll("*")).slice(0, 1500).filter((el) => {
    const style = getComputedStyle(el);
    return style.backgroundImage !== "none" || !/rgba\(0, 0, 0, 0\)|transparent/.test(style.backgroundColor);
  }).length;
  const images = Array.from(document.images);
  const settled = images.filter((img) => img.complete);
  const broken = settled.filter((img) => img.naturalWidth === 0).length;
  const styled = painted >= 6 && (settled.length === 0 || broken / settled.length < 0.5);
  return {
    styled,
    pageWidth,
    pageHeight,
    title: document.title,
    elements,
    hidden,
    meta,
    links,
    footer: footerNode ? clean(footerNode.innerText).slice(0, 3000) : text.slice(-1500),
    text: text.slice(0, 60000),
  };
}
