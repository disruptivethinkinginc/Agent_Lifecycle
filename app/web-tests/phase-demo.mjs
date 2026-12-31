// Browser phases of package "demo" of the next build, at 1100 by 700. Run as "demo:<phase>" by browser-check.mjs.
//
//   walk   someone who has never seen the product starts on the sample's workbench, finds the practice copy and does
//          W6, W3 and W1 in it, one role after another, each one press away; then they start again
//   shut   every role of the sample, on every page its links reach: each shut control is pressed and each live one too,
//          and nothing is ever sent
//   own    a workspace of a person's own has neither the bar nor the roles
const LOW = { affects_people: "no", data_class: "public", autonomy: "suggests", sends_outside: "no", undo: "yes" };

export function phases(t) {
  const q = JSON.stringify;
  const has = (selector) => t.js(`Boolean(document.querySelector(${q(selector)}))`);
  const count = (selector) => t.js(`document.querySelectorAll(${q(selector)}).length`);
  const one = (selector) => t.js(t.textOf(selector));
  const change = (id, value) => t.js(`(() => { const e = document.getElementById(${q(id)}); e.value = ${q(value)}; e.dispatchEvent(new Event("change")); return true; })()`);
  const person = (id, name) => t.js(`(() => { const e = document.getElementById(${q(id)}); e.value = Array.from(e.options).find((o) => o.textContent.startsWith(${q(name)})).value; e.dispatchEvent(new Event("change")); return true; })()`);
  const tick = (keys) => t.js(`(() => { const want = ${q(keys)}; let n = 0;
    for (const b of document.querySelectorAll("[data-pick]")) if (!b.disabled && (!want || want.includes(b.dataset.pick))) { b.checked = true; n += 1; } return n; })()`);
  const inView = (selector) => t.js(`(() => { const e = document.querySelector(${q(selector)}); if (!e) return false; const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()`);
  // A page that never answers is named, and does not hold the walk for ever.
  const inTime = (where, answer) => Promise.race([answer, t.sleep(60000).then(() => { throw new Error(`no answer from ${where}`); })]);
  const small = () => t.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  const posts = () => t.requests.filter((r) => r.method === "POST").length;
  const CARD = 'document.querySelector("#queue > li.q-card, #queue")';
  const settled = 'document.getElementById("demo-roles")';

  const begin = async (hash, ready, what) => {
    const out = { dead_controls: [], sideways: [], steps: 0 };
    const d = t.driver(out);
    await small();
    await t.send("Page.navigate", { url: `${t.base}/${hash}` });
    await t.until(ready, what);
    // A press on something the reader can see, then the page it leads to.
    const go = async (expression, ready_, what_) => {
      await t.js(`(window.__before = document.querySelector("#main > *"), (${expression}).click(), true)`);
      await t.until(`document.querySelector("#main > *") !== window.__before && (${ready_}) && ${settled}`, what_);
      out.steps += 1;
      if (await t.js("document.documentElement.scrollWidth > innerWidth + 1")) out.sideways.push(what_);
      await d.scan();
    };
    const play = async (role) => (await t.js(`(() => { const a = document.querySelector('#demo-roles a[data-role="${role}"]'); return a.getAttribute("href") === location.hash; })()`) ? null : go(`document.querySelector('#demo-roles a[data-role="${role}"]')`, `document.querySelector('#demo-roles a[data-role="${role}"][aria-current="true"]') && ${CARD}`, `the workbench as ${role}`));
    const follow = async (role, words, ready_) => {
      await play(role);
      const row = `Array.from(document.querySelectorAll('#queue > li.q-card[data-tab="needs"]')).find((e) => e.textContent.includes(${q(words)}))`;
      if (!await t.js(`Boolean(${row})`)) throw new Error(`no row with "${words}" as ${role}: ${await one("#queue")}`);
      const href = await t.js(`${row}.querySelector("a.q-next").getAttribute("href")`);
      const at = new URLSearchParams(href.split("?")[1] || "").get("at");
      await go(`${row}.querySelector("a.q-next")`, ready_ || (at ? `document.getElementById(${q(at)})` : "true"), `what "${words}" opens as ${role}`);
      return at;
    };
    return { out, d, go, play, follow };
  };
  const make = async (d) => {
    await t.js('(window.__before = document.querySelector("#main > *"), document.getElementById("demo-try").click(), true)');
    await t.until(`document.querySelector("#main > *") !== window.__before && document.body.classList.contains("in-practice") && ${settled}`, "the practice copy");
    await d.scan();
  };

  return {
    walk: async () => {
      const { out, d, go, play, follow } = await begin("#/workbench?as=ins-cco", `document.querySelector("#queue > li.q-card") && ${settled}`, "the sample's workbench");
      const { record } = d;
      const act = async (id) => { await t.js('(() => { const e = document.getElementById("lc-done"); if (e) e.remove(); return true; })()'); await d.press(id); await t.until('document.getElementById("lc-done")', id); await d.scan(); };
      out.sample = { workspace: await one("#workspace-name"), reason: await one("#demo-reason"), reasons: await count("#demo-reason"), way: await one("#demo-try"), way_in_view: await inView("#demo-try"),
        roles: await d.texts("#demo-roles a"), first_row_in_view: await inView("#queue > li.q-card"), rows: await d.texts('#queue > li.q-card[data-tab="needs"] .q-title'), plan: await one("#workspace-plan") };

      // The role's own first press leads to a form that is there and shut. The way forward opens the same page.
      await follow("compliance", "Assign 9 evidence requests");
      out.shut = { save: await t.js('(() => { const b = document.getElementById("owe-save"); return { off: b.getAttribute("aria-disabled"), why: document.getElementById(b.getAttribute("aria-describedby")).textContent, tab: b.tabIndex, native: b.disabled }; })()') };
      await d.press("owe-save");
      await t.sleep(300);
      out.shut.sent = posts();
      out.before = { path: await t.js('location.hash.split("?")[0]'), role: await one("#who-role") };
      await make(d);
      out.copy = { path: await t.js('location.hash.split("?")[0]'), role: await one("#who-role"), name: await one("#workspace-name"), says: await one("#demo-reason"), shut: await count("#main [aria-disabled]"),
        tag: await one("#notice-tag"), form: await has("#owe-save") };

      // W6: assign, answer, an exception case, the risk owner refuses and then accepts, and the auditor's retest.
      await person("owe-all-who", "Imani Castellanos");
      await change("owe-all-due", "2027-01-15");
      await record("owe-save", 'document.getElementById("asked-for")', "who owes each piece of evidence");
      out.w6 = { said: await one(".cw-said") };
      await follow("owner", "Payroll Class Rater");
      const cards = await t.js('Array.from(document.querySelectorAll("#asked-by-name [data-asked]")).filter((e) => e.textContent.includes("Payroll Class Rater")).map((e) => ({ id: e.id, form: e.querySelector(".cw-form").id }))');
      await d.set(`${cards[0].form}-note`, "Model file MF-07, section 3");
      await d.set(`${cards[0].form}-dated`, "2026-11-30");
      await record(`${cards[0].form}-save`, `!document.getElementById(${q(cards[0].id)})`, "a reference attached");
      await change(`${cards[1].form}-response`, "cannot_supply");
      await d.set(`${cards[1].form}-note`, "The vendor ran no such test");
      await record(`${cards[1].form}-save`, `document.getElementById(${q(cards[1].id)}).textContent.includes("The vendor ran no such test")`, "that it cannot be supplied");
      const chase = await follow("compliance", "cannot be supplied");
      const n = await t.js(`Number(document.getElementById(${q(chase)}).querySelector('[id^="gap-owner-"]').id.split("-").pop())`);
      await person(`gap-owner-${n}`, "Dana Okafor");
      await d.set(`gap-due-${n}`, "2027-02-12");
      await d.set(`gap-meanwhile-${n}`, "A second underwriter reads every declined quote");
      await record(`gap-save-${n}`, 'location.hash.includes("/exception/exc_") && document.querySelector("#next-step h2")', "the exception case");
      const number = (await one("#main")).match(/EXC-\d{4}/)[0];
      out.w6.case = number;
      await follow("risk", number);
      await d.set("refuse-note", "Not without a test");
      await record("exception-refuse", 'document.getElementById("case-refused")', "the refusal");
      await d.set("accept-until", "2027-03-31");
      await d.set("accept-note", "The vendor has committed to a test by March");
      await d.set("accept-retest", "2027-03-01");
      await record("exception-accept", '(document.getElementById("exception-state") || {}).textContent.startsWith("Risk accepted")', "the accepted risk");
      out.w6.state = await one("#exception-state");
      await follow("auditor", number);
      await d.set("retest-note", "Read ten declined quotes: a second reader signed each");
      await record("retest-record", 'document.querySelector("ul#retests")', "the retest");
      out.w6.retest = await one("#retests");

      // W3: every system is decided, a question goes to counsel, and nobody checks their own decision.
      await play("compliance");
      await go(`document.querySelector('#module-assessment a[href*="show=not_assessed"]')`, 'document.getElementById("assess-form")', "the systems not assessed yet");
      out.w3 = { waiting: await count("[data-pick]") };
      await tick(["UW-04"]);
      await change("assess-decision", "applies");
      await d.pick("assess-activity", "Underwriting");
      await d.set("assess-basis", "It rates by territory");
      await d.set("assess-due", "2027-01-29");
      await record("assess-save", 'document.querySelector(".cw-said")', "a decision that it applies");
      await tick(["UW-13"]);
      await change("assess-decision", "unknown");
      await d.set("assess-basis", "Is routing a referral underwriting? Counsel to say");
      await record("assess-save", 'document.querySelector(".cw-said")', "a question for counsel");
      await d.press("assess-all");
      await change("assess-decision", "does_not_apply");
      await d.set("assess-basis", "Not used in underwriting or pricing");
      await record("assess-save", 'document.querySelector(".cw-said")', "the rest");
      out.w3.left = (await d.texts("#main .segs [data-view]"))[0];
      await play("legal");
      await follow("legal", "Answer whether a rule set");
      await tick(null);
      await change("assess-decision", "does_not_apply");
      await d.set("assess-basis", "Neither prices nor declines anything");
      await record("assess-save", 'document.querySelector(".cw-said")', "counsel's answers");
      await follow("legal", "Second-check");
      await tick(null);
      await record("check-save", 'document.querySelector(".cw-said")', "counsel's second check");
      await follow("compliance", "Second-check");
      out.w3.checked = await tick(null);
      await record("check-save", 'document.querySelector(".cw-said")', "the check of counsel's own answers");
      out.w3.end = await d.texts("#main .segs [data-view]");

      // W1: IT proposes, the owner accepts and attaches the evidence, a rule set is decided, the approver approves and IT
      // records the go-live.
      await play("technician");
      await go(`document.querySelector('#main a[href^="#/propose"]')`, 'document.getElementById("lp-go") && document.querySelector("#lp-t-says .lc-tier-why")', "the intake");
      for (const [key, value] of Object.entries({ ...LOW, affects_people: "informs" })) await change(`lp-t-${key}`, value);
      for (const [id, value] of [["lp-name", "Refund helper"], ["lp-purpose", "Drafts a refund decision for a claims handler"], ["lp-unit", "Claims"], ["lp-vendor", "Harbor Labs"], ["lp-model", "Harbor small 2"],
        ["lp-version", "1.0"], ["lp-data", "Claim files"], ["lp-decisions", "Informs whether a refund is paid"], ["lp-golive", "2027-01-15"]]) await d.set(id, value);
      await d.pick("lp-owner", "Imani Castellanos");
      await d.press("lp-go");
      await t.until('location.hash.includes("/asset/agt_") && document.getElementById("lifecycle")', "the new record");
      out.w1 = { proposer_may_approve: await has("#lc-approve-go") };
      await follow("owner", "Will you be accountable for Refund helper?", 'document.getElementById("lc-accept-yes")');
      await record("lc-accept-yes", '!document.getElementById("lc-accept")', "the acceptance");
      for (const item of ["validation", "monitoring", "exit_plan"]) { await d.set(`lc-ev-${item}`, `Shared drive, ${item}`); await act(`lc-ev-${item}-go`); }
      await d.pick("lc-deputy-who", "Tomas Lindqvist");
      await act("lc-deputy-go");
      await follow("compliance", "Decide which rule sets reach Refund helper", 'document.getElementById("assess-save")');
      await t.js(`(Array.from(document.querySelectorAll("#assess-form [data-pick]")).find((b) => b.getAttribute("aria-label") === "Tick Refund helper").checked = true)`);
      await change("assess-decision", "does_not_apply");
      await d.set("assess-basis", "A claims system");
      await record("assess-save", 'document.querySelector(".cw-said")', "the rule-set decision");
      await follow("reviewer", "Approve or refuse Refund helper", 'document.getElementById("lc-approve-go")');
      await d.set("lc-a-kept", "Board minutes, 28 December");
      await act("lc-approve-go");
      await follow("technician", "Record the go-live of Refund helper", 'document.getElementById("lc-golive-go")');
      await d.set("lc-golive-on", "2026-12-28");
      await act("lc-golive-go");
      out.w1.stage = await one("#lifecycle-now .lc-label");
      out.w1.approved_by = (await one("#lifecycle-facts")).includes("Hana Whitlock");

      // Start again: it asks first and says what goes. The first answer keeps everything.
      const writes = posts();
      await d.press("demo-again");
      await t.until('/\\d+ entries/.test(document.getElementById("demo-again-says").textContent)', "what would go");
      out.again = { says: await one("#demo-again-says") };
      await d.press("demo-keep");
      out.again.kept = posts() === writes && await t.js('document.getElementById("demo-ask").hidden');
      await d.press("demo-again");
      await t.until('document.getElementById("demo-again-yes").dataset.entries', "what would go, again");
      const old = await t.js('new URLSearchParams(location.hash.split("?")[1]).get("ws")');
      await t.js('(window.__before = document.querySelector("#main > *"), document.getElementById("demo-again-yes").click(), true)');
      await t.until(`document.querySelector("#main > *") !== window.__before && !location.hash.includes(${q(old)}) && ${settled} && document.getElementById("demo-said").textContent`, "a fresh copy");
      out.again.after = await one("#demo-said");
      await play("compliance");
      out.again.rows = await d.texts('#queue > li.q-card[data-tab="needs"] .q-title');
      await d.fresh(`#/workbench?as=fixture-compliance&ws=${old}&by=ins-cco`, 'document.getElementById("demo-gone")', "the copy that is gone");
      out.again.gone = await one("#demo-gone");
      await d.fresh("#/workbench?as=ins-cco", `document.querySelector("#queue > li.q-card") && document.getElementById("demo-try")`, "the sample again");
      out.sample_after = await d.texts('#queue > li.q-card[data-tab="needs"] .q-title');
      return d.finish();
    },

    shut: async () => {
      const { out, d } = await begin("#/workbench?as=ins-cco", `document.querySelector("#queue") && ${settled}`, "the sample's workbench");
      Object.assign(out, { pages: 0, pressed: 0, refused: [], live: [], shut: [], detours: [], fields: [], unexplained: [], roles: {}, no_way: [] });
      const start = posts();
      const keep = new Set();
      const off = new Set();
      for (const who of ["ins-it", "ins-cco", "ins-counsel", "ins-audit", "ins-sec", "ins-owner", "ins-approver", "ins-risk"]) {
        const seen = new Set();
        const kinds = {};
        const queue = ["/workbench", "/inventory/systems", "/cases", "/obligations", "/reports/brief", "/settings", "/propose", "/add"].map((p) => `#${p}?as=${who}`);
        const totals = { pages: 0, shut: 0, left: 0 };
        while (queue.length && totals.pages < 90) {
          const hash = queue.shift();
          if (seen.has(hash)) continue;
          seen.add(hash);
          // A press on the page before may have led here already, or to the same page with other filters, which it then
          // changes in place and draws nothing new. If so: by way of another page.
          const drawn = 'document.querySelector("#main > *") !== window.__before && document.querySelector("#main h1") && !document.getElementById("demo-bar").hidden';
          const to = (where) => t.js(`(window.__before = document.querySelector("#main > *"), location.hash === ${q(where)} ? dispatchEvent(new HashChangeEvent("hashchange")) : (location.hash = ${q(where)}), true)`);
          await to(hash);
          const there = await t.js(`(async () => { for (let n = 0; n < 160; n += 1) { if (${drawn}) return true; await new Promise((r) => setTimeout(r, 50)); } return false; })()`);
          if (!there) {
            out.detours.push(hash);
            await to(`#/settings/glossary?as=${who}`);
            await t.until(drawn, "a page between two");
            await to(hash);
            await t.until(drawn, hash);
          }
          totals.pages += 1;
          const links = await t.js(`Array.from(document.querySelectorAll('#main a[href^="#/"]')).map((a) => a.getAttribute("href"))`);
          for (const next of links) {
            if (!next.includes(`as=${who}`)) continue;
            // Every kind of page once, and four systems: a proposed one, a retired one and two in use differ.
            const kind = next.split("?")[0].replace(/_[0-9a-f]{20}/g, "");
            const known = kinds[kind] = kinds[kind] || new Set();
            if (known.has(next.split("?")[0]) || known.size >= (kind === "#/asset/agt" ? 4 : 1)) continue;
            known.add(next.split("?")[0]);
            queue.push(next);
          }
          // Open whatever the page folds away, then press every control on it, first the shut ones and then the live ones.
          const found = await inTime(hash, t.js(`(async () => {
            const main = document.getElementById("main"), here = location.hash, wait = (ms = 30) => new Promise((r) => setTimeout(r, ms));
            for (const part of main.querySelectorAll("details")) part.open = true;
            await wait();
            const label = (e) => (e.textContent || "").trim().replace(/\\s+/g, " ").replace(/ \\(\\d+\\)$/, "");
            const off = Array.from(main.querySelectorAll('[aria-disabled="true"]'));
            const unexplained = off.filter((e) => !document.getElementById(e.getAttribute("aria-describedby") || "none") || e.disabled || e.tabIndex < 0).map((e) => e.id || label(e));
            const before = off.map((e) => e.checked);
            for (const e of off) e.click();
            const changed = off.filter((e, i) => e.checked !== before[i]).map((e) => e.id);
            await wait();
            const live = Array.from(main.querySelectorAll("button:not([aria-disabled]):not(:disabled)"));
            const labels = live.map(label);
            const fields = Array.from(main.querySelectorAll("input:not([aria-disabled]), select:not([aria-disabled]), textarea:not([aria-disabled])")).filter((e) => !e.matches(":disabled")).map((e) => e.id.replace(/\\d+/g, "#") || e.className || e.type);
            window.print = () => {};                       // for good: a page may ask for it a moment later
            for (const e of live) { if (location.hash !== here || !e.isConnected || /Close|Start again/.test(label(e))) continue; e.click(); await wait(0); }
            await wait();
            const said = Array.from(main.querySelectorAll("[role=status], .error")).map(label).filter((s) => /read-only, so what would|Not recorded|Not removed|Not read|forbidden|not permitted/i.test(s));
            return { off: off.length, names: off.map((e) => (e.tagName === "BUTTON" ? label(e) : "field " + (e.id || e.getAttribute("aria-label") || e.type)).replace(/[0-9a-f_]{12,}|\\d+/g, "#")), unexplained, changed, live: labels, fields, said, way: Boolean(document.getElementById("demo-try")), reasons: document.querySelectorAll("#demo-reason").length };
          })()`));
          out.pressed += found.off;
          totals.shut += found.off;
          for (const l of found.live) keep.add(l);
          for (const l of found.names) off.add(l);
          for (const f of found.fields) if (!out.fields.includes(f)) out.fields.push(f);
          for (const x of [...found.unexplained, ...found.changed]) out.unexplained.push(`${hash}: ${x}`);
          for (const s of found.said) out.refused.push(`${hash}: ${s}`);
          if (!found.way || found.reasons !== 1) out.no_way.push(hash);
        }
        totals.left = queue.filter((hash) => !seen.has(hash)).length;
        out.pages += totals.pages;
        out.roles[who] = totals;
      }
      out.live = [...keep].sort();
      out.shut = [...off].sort();
      out.sent = posts() - start;
      return d.finish();
    },

    own: async () => {
      const { out, d } = await begin("#/workspaces?as=operator", 'document.querySelector("#main h1")', "a workspace of one's own");
      out.bar = [];
      for (const path of ["/workbench", "/inventory/systems", "/cases", "/obligations", "/assurance/evidence", "/reports/brief", "/settings", "/requests"]) {
        await d.fresh(`#${path}?as=operator`, 'document.querySelector("#main h1")', path);
        out.bar.push(await t.js('!document.getElementById("demo-bar").hidden || Boolean(document.getElementById("demo-roles") || document.getElementById("demo-try"))'));
      }
      // Naming a role in the address of one's own workspace changes nothing: it is not a role anyone plays there.
      const ws = await t.js(`fetch("/v1/account", { headers: { Authorization: "Bearer local-fixture-operator" } }).then((r) => r.json()).then((a) => a.workspaces[0].id)`);
      await d.fresh(`#/workbench?as=reviewer&ws=${ws}&by=operator`, 'document.querySelector("#main h1")', "a role named beside a workspace of one's own");
      out.named = { bar: await t.js('!document.getElementById("demo-bar").hidden'), name: await one("#who-name"), who: await one("#who-role"), playing: t.requests.some((r) => /X-DeputyGuard-Playing/i.test(r.headers)) };
      return d.finish();
    },
  };
}
