import test from "node:test";
import assert from "node:assert/strict";
import { validateScan } from "../../scripts/verify_scanner_contract.mjs";

const base = {
  selection_strategy: "Full fixture set; chronological UTC kickoff order",
  minimum_odds: 1.5,
  maximum_odds: 6.0,
  approval_minimum_odds: 2.8,
  approval_maximum_odds: 3.6,
  selection_limit: 12,
  approved_selection_count: 0,
  approved_selections: [],
};
const pick = (overrides = {}) => ({
  event_id: "event-1", market_id: "18", outcome_id: "12",
  kickoff_ms: 1797087600000,
  kickoff_utc: "2026-12-12T15:00:00.000Z",
  odds: 3.2, model_probability: 0.34, expected_value: 0.088,
  model_validation: { passed: true },
  ...overrides,
});
const withPicks = (...rows) => ({
  ...base, approved_selections: rows, approved_selection_count: rows.length,
});

test("accepts an empty fail-closed scan without inventing picks", () => {
  assert.equal(validateScan(base).ok, true);
});
test("accepts a correctly gated UTC-ordered selection", () => {
  assert.equal(validateScan(withPicks(pick())).ok, true);
});
test("rejects selections outside the unchanged inclusive approval odds range", () => {
  assert.equal(validateScan(withPicks(pick({ odds: 2.79 }))).ok, false);
  assert.equal(validateScan(withPicks(pick({ odds: 3.61 }))).ok, false);
});
test("accepts widened discovery metadata without lowering approval odds", () => {
  assert.equal(validateScan(base).ok, true);
  assert.equal(validateScan(withPicks(pick({ odds: 1.50 }))).ok, false);
});
test("rejects a selection without a passed independent market gate", () => {
  assert.equal(validateScan(withPicks(pick({ model_validation: { passed: false } }))).ok, false);
});
test("rejects missing exact SportyBet identifiers", () => {
  assert.equal(validateScan(withPicks(pick({ outcome_id: "" }))).ok, false);
});
test("accepts explicit UTC offsets as well as Z and rejects naive or mismatched timestamps", () => {
  assert.equal(validateScan(withPicks(pick({ kickoff_utc: "2026-12-12T15:00:00+00:00" }))).ok, true);
  assert.equal(validateScan(withPicks(pick({ kickoff_utc: "2026-12-12T15:00:00" }))).ok, false);
});
test("rejects non-chronological selections", () => {
  const later = pick({ event_id: "later", kickoff_ms: 1797091200000, kickoff_utc: "2026-12-12T16:00:00Z" });
  assert.equal(validateScan(withPicks(later, pick())).ok, false);
});
test("rejects more than twelve selections", () => {
  const rows = Array.from({ length: 13 }, (_, i) => pick({
    event_id: `event-${String(i).padStart(2, "0")}`,
    kickoff_ms: 1797087600000 + i * 1000,
    kickoff_utc: new Date(1797087600000 + i * 1000).toISOString(),
  }));
  assert.equal(validateScan(withPicks(...rows)).ok, false);
});

test("rejects altered approval odds metadata", () => {
  assert.equal(validateScan({ ...base, approval_minimum_odds: 1.5 }).ok, false);
});
