import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { applyOrder } from "../hamzaban-roadmap-save.mjs";

const html = readFileSync(new URL("../data/Hamzaban_roadmap_v1.html", import.meta.url), "utf8");

function orderOf(source, board) {
  const start = source.indexOf(`data-board="${board}"`);
  const end = board === "client" ? source.indexOf('data-board="therapist"') : source.indexOf('<dialog class="detail"');
  const region = source.slice(start, end);
  const order = { now: [], next: [], later: [], closed: [] };
  const columns = /<div class="col (now|next|later|closed)">[\s\S]*?<div class="stack">([\s\S]*?)<\/div>/g;
  for (const match of region.matchAll(columns)) {
    order[match[1]] = [...match[2].matchAll(/data-card="([^"]+)"/g)].map((item) => item[1]);
  }
  return order;
}

test("moving a card into Closed is written back into the roadmap file", () => {
  const client = orderOf(html, "client");
  const therapist = orderOf(html, "therapist");
  assert.deepEqual(client.closed, []);
  assert.deepEqual(therapist.closed, []);
  client.closed = ["profile"];
  client.now = client.now.filter((id) => id !== "profile");

  const saved = applyOrder(html, { client, therapist });
  const moved = orderOf(saved, "client");

  assert.deepEqual(moved.closed, ["profile"]);
  assert.equal(moved.now.includes("profile"), false);
  assert.deepEqual(orderOf(saved, "therapist"), therapist);
  const article = saved.match(/<article id="profile"[\s\S]*?<\/article>/)[0];
  assert.match(article, /class="label closed"/);
  assert.match(article, /Closed/);
  assert.match(article, /بسته‌شده/);
});

test("a board without a Closed list is rejected", () => {
  const client = orderOf(html, "client");
  delete client.closed;
  assert.throws(() => applyOrder(html, { client, therapist: orderOf(html, "therapist") }), /Bad order/);
});
