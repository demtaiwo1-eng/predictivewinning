#!/usr/bin/env node
/**
 * Independent JavaScript contract check for the Python market scanner output.
 * This is an audit only: it never selects, approves, or books a wager.
 */
import fs from "node:fs";

export function validateScan(scan) {
  const errors = [];
  const selections = Array.isArray(scan?.approved_selections) ? scan.approved_selections : [];
  const add = (condition, message) => { if (!condition) errors.push(message); };

  add(scan && typeof scan === "object", "scan must be a JSON object");
  add(scan?.selection_strategy === "Full fixture set; chronological UTC kickoff order",
      "selection strategy must declare full-fixture chronological UTC order");
  add(scan?.minimum_odds === 1.5 && scan?.maximum_odds === 6.0,
      "candidate discovery odds bounds must remain exactly 1.50–6.00");
  add(scan?.approval_minimum_odds === 2.8 && scan?.approval_maximum_odds === 3.6,
      "share-code approval odds bounds must remain exactly 2.80–3.60");
  add(scan?.selection_limit === 12, "selection limit must remain exactly 12");
  add(selections.length <= 12, "approved selection count exceeds 12");
  add(scan?.approved_selection_count === selections.length,
      "approved_selection_count does not match approved_selections length");

  let previous = null;
  for (const [index, row] of selections.entries()) {
    const label = `selection[${index}]`;
    const kickoffMs = Number(row?.kickoff_ms);
    const kickoffUtc = typeof row?.kickoff_utc === "string" ? Date.parse(row.kickoff_utc) : NaN;
    const odds = Number(row?.odds);
    const probability = Number(row?.model_probability);
    const expectedValue = Number(row?.expected_value);

    add(Number.isFinite(kickoffMs) && kickoffMs > 0, `${label}: invalid kickoff_ms`);
    add(Number.isFinite(kickoffUtc) && Math.abs(kickoffUtc - kickoffMs) < 1000,
        `${label}: kickoff_utc does not match kickoff_ms`);
    add(typeof row?.kickoff_utc === "string" && /(?:Z|[+-]\d{2}:?\d{2})$/i.test(row.kickoff_utc),
        `${label}: kickoff_utc must include an explicit timezone`);
    add(Number.isFinite(odds) && odds >= scan.approval_minimum_odds && odds <= scan.approval_maximum_odds,
        `${label}: odds outside unchanged inclusive 2.80–3.60 approval range`);
    add(Number.isFinite(probability) && probability > 0 && probability < 1,
        `${label}: model probability must be finite and inside (0, 1)`);
    add(Number.isFinite(expectedValue) && expectedValue > 0,
        `${label}: expected value must be positive`);
    add(row?.model_validation?.passed === true,
        `${label}: independent market validation gate has not passed`);
    for (const key of ["event_id", "market_id", "outcome_id"]) {
      add(row?.[key] !== undefined && row?.[key] !== null && String(row[key]).trim() !== "",
          `${label}: missing exact ${key}`);
    }

    if (previous) {
      const order = [
        Math.sign(kickoffMs - previous.kickoff_ms),
        String(row.event_id).localeCompare(String(previous.event_id)),
        String(row.market_id).localeCompare(String(previous.market_id)),
        String(row.outcome_id).localeCompare(String(previous.outcome_id)),
      ];
      const firstNonZero = order.find(value => value !== 0);
      add(firstNonZero === undefined || firstNonZero >= 0,
          `${label}: selections are not in deterministic chronological UTC order`);
    }
    previous = row;
  }
  return { ok: errors.length === 0, errors, approvedCount: selections.length };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const args = process.argv.slice(2);
  const scanPath = args[args.indexOf("--scan") + 1];
  if (!scanPath || scanPath === "--scan") {
    console.error("Usage: node scripts/verify_scanner_contract.mjs --scan <scan.json>");
    process.exit(2);
  }
  let scan;
  try { scan = JSON.parse(fs.readFileSync(scanPath, "utf8")); }
  catch (error) {
    console.error(JSON.stringify({ ok: false, errors: [`unable to read scan JSON: ${error.message}`] }));
    process.exit(2);
  }
  const report = validateScan(scan);
  console.log(JSON.stringify(report, null, 2));
  if (!report.ok) process.exit(1);
}
