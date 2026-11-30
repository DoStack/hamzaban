// Returns the caption blocks Meet currently shows as [{speaker, text}], or null
// when the captions area is not on screen. Meet's markup changes without
// notice, so this reads only roles, labels and visible text.
(() => {
  const region =
    document.querySelector('[role="region"][aria-label*="aption" i]') ||
    document.querySelector('[aria-label*="Captions" i][role="region"]');
  if (!region) return null;
  const blocks = [];
  const seen = new Set();
  for (const image of region.querySelectorAll("img")) {
    let block = image.parentElement;
    while (block && block.parentElement !== region && block.parentElement && !block.parentElement.contains(region)) {
      if ((block.innerText || "").split("\n").filter(Boolean).length >= 2) break;
      block = block.parentElement;
    }
    if (!block || seen.has(block)) continue;
    seen.add(block);
    const lines = (block.innerText || "").split("\n").map((line) => line.trim()).filter(Boolean);
    if (lines.length >= 2) blocks.push({ speaker: lines[0], text: lines.slice(1).join(" ") });
  }
  if (!blocks.length) {
    const text = (region.innerText || "").trim();
    if (text) blocks.push({ speaker: "", text: text.replace(/\s*\n\s*/g, " ") });
  }
  return blocks;
})()
