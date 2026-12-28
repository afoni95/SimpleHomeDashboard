// node --experimental-default-type=module tests/display.mjs
import assert from "node:assert/strict";
import { brightness } from "../web/display.js";

const settings = {
  scheduled: true, start: "22:00", end: "06:00", brightness: 10,
  idle: true, minutes: 5, idle_brightness: 25,
};
const level = (hour, minute, seconds, changes = {}, interacted = true) =>
  brightness({ ...settings, ...changes }, new Date(2026, 0, 1, hour, minute), seconds * 1000, interacted);

assert.equal(level(21, 59, 299), 100);
assert.equal(level(22, 0, 0, {}, false), 10);
assert.equal(level(0, 0, 300), 10);
assert.equal(level(5, 59, 300, { idle_brightness: 5 }), 5);
assert.equal(level(6, 0, 300), 25);
assert.equal(level(23, 0, 59), 100);
assert.equal(level(23, 1, 60), 10);
assert.equal(level(1, 0, 300, { scheduled: false, idle: false }), 100);
assert.equal(level(12, 0, 60, { start: "11:30", end: "12:01" }), 10);
assert.equal(level(12, 0, 60, { start: "06:00" }), 10);
