# Local browser preview

From the repository root, run these commands with the normal approved
Washington development cache. Use a separate terminal for the last command.

```sh
node engine/js/build.mjs
node engine/browser/stage.mjs
python3 scripts/wa_site_r2.py serve --port 8123
node engine/browser/server.mjs --wasm
```

Open [King County](http://127.0.0.1:8124/wa/king/) or
[Benton County](http://127.0.0.1:8124/us/#AR/05007), expand **Experimental
Rust plan comparison**, and press **Compare in WebAssembly**. The local
homepage includes a developer preview. Omit `--wasm` to see the original site.
The switch only affects the local overlay. No production assets change.
The loopback server serves static files from an allowlist and delegates
ordinary requests to port 8123. No comparisons run on the server. The
overlay under build/engine-browser can also be layered over a local copy
of the site root. Re-stage after source or WASM changes.

A separate panel uses the current marketplace ages, county, year, and
rating ZIP if needed. It ranks gross premiums and compares them to the
reference JavaScript prices for the same returned IDs. It shows up to five
plans. WA allows a six-visit example for the first member, with published
network service amounts where available. National markets use the loaded
catalog. NY and VT use the selected household tier directly in the Rust premium and annual total
calculations. The preview omits saved care, plan filters, off-exchange plans,
assistance, user-entered premium overrides, and special coverage workflows.
Original JavaScript results remain visible. Failure, timeout or missing WASM
produces an explicit unavailable message, never a substituted Rust result.

A dedicated worker loads local modules and WASM only after the button press.
No new market or household requests, persistent storage, analytics or URL
parameters. The worker can repeat the calculation with the network blocked
after the first success. The existing WA offline transition still switches
to care-only mode. No change to downloaded offline apps or service workers.

With port 8123 running and Playwright Chromium and axe-core installed, run
`node engine/browser/test.mjs`. Tests start their own loopback overlays.
They cover legacy and preview views, gross premiums, a visit scenario,
network blocking, the WA offline transition, failed WASM, responsive layout
and scoped automated accessibility checks. This is a candidate comparison
panel, not a replacement for the full site ranking workflow.
