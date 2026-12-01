// Injected into the Meet page (init script). Helpers the worker calls to read
// the chat panel, the participant count and the call's own text. Meet's markup
// changes without notice, so this reads only roles, aria labels and visible
// text, never generated class names. It changes nothing on the page.
(() => {
  if (window.__hzChat) return;

  const visible = (el) => !!el && (el.offsetParent !== null || el.getClientRects().length > 0);

  function input() {
    return [...document.querySelectorAll('textarea[aria-label*="Send a message" i]')].find(visible) || null;
  }

  // The chat side panel: the largest ancestor of the message box that does not
  // also hold the call controls (Leave call) or the captions region.
  function panel() {
    const box = input();
    if (!box) return null;
    const leave = document.querySelector('button[aria-label*="Leave call" i]');
    const captions = document.querySelector('[role="region"][aria-label*="aption" i]');
    let node = box;
    let best = null;
    while (node.parentElement && node.parentElement !== document.body) {
      const up = node.parentElement;
      if ((leave && up.contains(leave)) || (captions && up.contains(captions))) break;
      best = up;
      node = up;
    }
    return best;
  }

  // Visible lines of the chat panel, without button labels and icon ligatures.
  function lines() {
    const root = panel();
    if (!root) return null;
    const drop = new Set();
    for (const el of root.querySelectorAll('button, [role="button"], [aria-hidden="true"]')) {
      for (const line of (el.innerText || "").split("\n")) {
        if (line.trim()) drop.add(line.trim());
      }
    }
    return (root.innerText || "")
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line && !drop.has(line))
      .slice(-400);
  }

  // Labels of the People button (aria-label plus its badge text), e.g. "People 2".
  function people() {
    const out = [];
    for (const el of document.querySelectorAll('button, [role="button"]')) {
      const label = el.getAttribute("aria-label") || "";
      const text = (el.innerText || "").trim();
      const both = (label + " " + text).replace(/\s+/g, " ").trim();
      if (/people|participant|show everyone/i.test(both) && !/chat with/i.test(both)) out.push(both);
    }
    // 2026 layout: the participant chip in the top bar is a bare number inside the
    // "Call feature notifications and actions" region (seen live on 2026-11-29).
    const bar = document.querySelector('[role="region"][aria-label*="Call feature notifications" i]');
    if (bar) {
      for (const el of bar.querySelectorAll('button, [role="button"]')) {
        const text = (el.innerText || "").trim();
        if (/^\d{1,3}$/.test(text)) out.push(`people ${text}`);
      }
    }
    return out;
  }

  // Page text without the chat panel and the captions, so that words typed in
  // chat or spoken aloud (e.g. "please wait") are not mistaken for Meet's own screens.
  function callText() {
    let text = document.body ? document.body.innerText || "" : "";
    const parts = [panel(), document.querySelector('[role="region"][aria-label*="aption" i]')];
    for (const part of parts) {
      const inner = part && (part.innerText || "");
      if (inner) text = text.split(inner).join("\n");
    }
    return text;
  }

  window.__hzChat = { input: () => !!input(), panel: () => !!panel(), lines, people, callText };
})();
