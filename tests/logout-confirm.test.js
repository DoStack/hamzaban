import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const script = readFileSync(new URL("../static/js/logout-confirm.js", import.meta.url), "utf8");

function page() {
  const nodes = [];
  function make(tag) {
    const node = {
      tag,
      className: "",
      textContent: "",
      type: "",
      children: [],
      listeners: {},
      appendChild(child) { this.children.push(child); return child; },
      append(...children) { children.forEach((child) => this.appendChild(child)); },
      addEventListener(type, fn) { this.listeners[type] = fn; },
      querySelector() { return null; },
      showModal() { this.open = true; },
      close() { this.open = false; },
      remove() { this.removed = true; },
    };
    return node;
  }
  let submitHandler;
  const document = {
    body: make("body"),
    addEventListener(type, handler) { submitHandler = handler; },
    createElement: make,
    querySelector(selector) {
      if (selector !== ".confirm-dialog") return null;
      return document.body.children.find((node) => node.className === "confirm-dialog" && !node.removed) || null;
    },
  };
  const window = {
    confirm() { throw new Error("browser confirm"); },
  };
  vm.runInNewContext(script, { document, window });
  return { document, submitHandler, nodes };
}

function button(dialog, label) {
  const walk = (node) => {
    if (node.textContent === label) return node;
    return (node.children || []).map(walk).find(Boolean) || null;
  };
  return walk(dialog);
}

function logoutForm() {
  return {
    dataset: {},
    submitted: false,
    matches: (selector) => selector === "[data-logout]",
    requestSubmit() { this.submitted = true; },
  };
}

test("logout asks once in a modal and submits only after خروج", () => {
  const { document, submitHandler } = page();
  const form = logoutForm();
  const event = { target: form, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
  submitHandler(event);

  const dialog = document.querySelector(".confirm-dialog");
  assert.equal(event.defaultPrevented, true);
  assert.equal(dialog.open, true);
  assert.equal(button(dialog, "از حساب خود خارج می‌شوید؟").tag, "h2");
  assert.equal(form.submitted, false);
  button(dialog, "خروج").listeners.click();
  assert.equal(form.dataset.confirmed, "yes");
  assert.equal(form.submitted, true);
  assert.equal(dialog.removed, true);
});

test("انصراف closes the logout modal and does not submit", () => {
  const { document, submitHandler } = page();
  const form = logoutForm();
  submitHandler({ target: form, preventDefault() {} });
  const dialog = document.querySelector(".confirm-dialog");
  button(dialog, "انصراف").listeners.click();
  assert.equal(form.submitted, false);
  assert.equal(dialog.removed, true);
  assert.equal(document.querySelector(".confirm-dialog"), null);
});

test("forms without the logout marker are left alone", () => {
  const { document, submitHandler } = page();
  const event = {
    target: { matches: () => false, dataset: {} },
    defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true; },
  };
  submitHandler(event);
  assert.equal(event.defaultPrevented, false);
  assert.equal(document.querySelector(".confirm-dialog"), null);
});
