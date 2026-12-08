# Visible SportyBet market observation

Run \`python scripts/sportybet_market_observer.py\` to open SportyBet Nigeria in a normal, visible Chrome window. Browse the public fixtures and markets manually, then press ENTER in the terminal to save a timestamped capture.

The observer uses standard installed Chrome defaults. It does not use stealth/fingerprint-spoofing plugins, proxy rotation, CAPTCHA bypass, login automation, or wager submission. It does not click betting controls. If the site blocks or limits access, stop rather than attempting to evade that restriction.

The output records visible page text, visible leaf-element labels, and decimal-looking strings as **unverified price candidates**. Dynamic sportsbook pages do not expose a universal stable DOM schema. A number that looks like odds may be a statistic, time, or unrelated UI value. The collector therefore does not pretend to know which fixture/market each number belongs to.

## Safe next step

Human review maps each observed price to the exact fixture, market, selection, line, kickoff and capture timestamp. Only verified, fresh market rows may enter the model pipeline. For a supported market, provide independent model inputs; unsupported markets remain excluded. Do not infer corner/card/player probabilities from goal xG.

Run with:
\`\`\`bash
python scripts/sportybet_market_observer.py --output data/sportybet-market-observations.json
\`\`\`

For raw page inspection without the candidate-price extraction:
\`\`\`bash
python scripts/sportybet_readonly.py --output data/sportybet-page.json
\`\`\`
