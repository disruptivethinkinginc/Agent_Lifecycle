// Browser phases of package "lifecycle": a system proposed, tiered, accepted, evidenced, approved and put to use, with
// a sign-in for each role; the four outcomes for something a source found; a review that is overdue beside a version
// that changed. Run as "lifecycle:<phase>" by browser-check.mjs. Every name is made up. The window is 1100 by 700.

const LOW = { affects_people: "no", data_class: "public", autonomy: "suggests", sends_outside: "no", undo: "yes" };
const BAR = 'document.getElementById("lifecycle")';

export function phases(t) {
  const one = (selector) => t.js(t.textOf(selector));
  const has = (selector) => t.js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const count = (selector) => t.js(`document.querySelectorAll(${JSON.stringify(selector)}).length`);
  const change = (id, value) => t.js(`(() => { const s = document.getElementById(${JSON.stringify(id)}); s.value = ${JSON.stringify(value)}; s.dispatchEvent(new Event("change")); return s.value; })()`);
  const small = () => t.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  const start = async (hash, ready, what) => { await small(); await t.send("Page.navigate", { url: `${t.base}/${hash}` }); await t.until(ready, what); };
  const stage = () => one("#lifecycle-now .lc-label");
  // Follow the one action of a row on the workbench, as the person it waits on would.
  const follow = async (d, who, ask, ready) => {
    if (await t.js("location.hash") !== `#/workbench?as=${who}`) await d.fresh(`#/workbench?as=${who}`, 'document.querySelector("#queue > li.q-card")', `the workbench as ${who}`);
    const href = await t.js(`(() => { const row = Array.from(document.querySelectorAll("#queue > li.q-card")).find((e) => !e.hidden && e.textContent.includes(${JSON.stringify(ask)}));
      return row ? row.querySelector("a.q-next").getAttribute("href") : null; })()`);
    if (!href) throw new Error(`No row for ${who} asks: ${ask}`);
    await d.fresh(href, ready, `${ask} as ${who}`);
    return href;
  };
  const says = () => t.until('document.getElementById("lc-done")', "the step to be recorded");
  const act = async (d, id) => { await t.js('(() => { const e = document.getElementById("lc-done"); if (e) e.remove(); return true; })()'); await d.press(id); await says(); await d.scan(); };

  return {
    // A sample is read only: the bar is drawn from what its sources say, and no control of this package is.
    sample: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await start("#/inventory/systems?as=ins-cco", 'document.querySelector("#systems-table tr[data-row]")', "the insurer sample");
      const controls = () => t.js('Array.from(document.querySelectorAll(".lc-form, #lc-triage, #lc-next, #propose-link, #lc-accept, #lc-approve, #propose")).filter((e) => e.matches("#propose-link:not(a)") || e.querySelector("button:not([aria-disabled]):not([data-reads])")).map((e) => e.id)');
      out.controls = await controls();
      const href = await t.js(`Array.from(document.querySelectorAll("#systems-table tr[data-row] th.name a")).find((a) => a.textContent.includes("Renewal Pricing Assistant")).getAttribute("href")`);
      await d.fresh(href, BAR, "a sample system's bar");
      out.controls.push(...await controls());
      out.bar = { stages: await d.texts("#lifecycle .stage-name"), words: await d.texts("#lifecycle .stage-word"),
        overflow: await t.js('(() => { const r = document.querySelector("#lifecycle .rail"); return r.scrollWidth > r.clientWidth + 1 || document.documentElement.scrollWidth > innerWidth + 1; })()') };
      await d.fresh("#/propose?as=ins-it", 'document.getElementById("lp-go")', "the intake in a sample");
      out.controls.push(...await controls());
      out.propose_says = await one("#demo-reason");
      // A name that is markup is drawn as text, on the list and on the record.
      await d.fresh("#/inventory/systems?as=operator", 'document.querySelector("#systems-table tr[data-row]")', "the operator's inventory");
      const hostile = await t.js(`Array.from(document.querySelectorAll("#systems-table th.name a")).find((a) => a.textContent.startsWith("<img")).getAttribute("href")`);
      await d.fresh(hostile, BAR, "the record with a hostile name");
      out.hostile = { as_text: (await one("#main h1")).startsWith("<img src=x"), elements: await count("#main img") };
      return d.finish();
    },

    // W1, from the first step to the last. IT proposes; the owner, the compliance officer and the reviewer each act
    // under their own sign-in.
    intake: async () => {
      const out = { dead_controls: [], opened_from: {}, tiers: {}, stages: [] };
      const d = t.driver(out);
      await start("#/workbench?as=owner", 'document.querySelector("#quick-actions, .quick")', "the business owner's workbench");
      out.window = await t.js("[innerWidth, innerHeight]");
      out.opened_from.workbench = await has('#main a[href^="#/propose"]');
      await d.fresh("#/inventory/systems?as=owner", 'document.getElementById("propose-link")', "Inventory as the owner");
      out.opened_from.inventory = true;
      await d.fresh("#/propose?as=operator", 'document.getElementById("lp-go") && document.querySelector("#lp-t-says .lc-tier-why")', "the intake");

      const tier = async () => ({ tier: (await one("#lp-t-says .lc-tier-lead")).replace(" tier", ""), reason: await one("#lp-t-says .lc-tier-why"),
        evidence: await d.texts("#lp-t-says .lc-required li"), approver: await one("#lp-t-says .lc-approver") });
      for (const [key, value] of Object.entries(LOW)) await change(`lp-t-${key}`, value);
      await t.until('(document.querySelector("#lp-t-says .lc-tier-lead") || {}).textContent === "Low tier"', "a low tier");
      out.tiers.low = await tier();
      await change("lp-t-affects_people", "decides");
      await t.until('document.querySelector("#lp-t-says .lc-tier-lead").textContent === "High tier"', "a high tier");
      out.tiers.high = await tier();
      await change("lp-t-affects_people", "informs");
      await t.until('document.querySelector("#lp-t-says .lc-tier-lead").textContent === "Medium tier"', "a medium tier");

      for (const [id, value] of [["lp-name", "Refund helper"], ["lp-purpose", "Drafts a refund decision for a claims handler"], ["lp-unit", "Claims"], ["lp-vendor", "Harbor Labs"], ["lp-model", "Harbor small 2"],
        ["lp-version", "1.0"], ["lp-data", "Claim files"], ["lp-decisions", "Informs whether a refund is paid"], ["lp-golive", "2027-01-15"]]) await d.set(id, value);
      await d.pick("lp-owner", "Ana Ruiz");
      await d.press("lp-go");
      await t.until(`location.hash.includes("/asset/agt_") && ${BAR}`, "the new record");
      await d.scan();
      out.stages.push(await stage());
      const id = (await t.js("location.hash")).match(/agt_[0-9a-f]{20}/)[0];
      const record = (who, ready = BAR) => d.fresh(`#/asset/${id}?as=${who}&part=overview`, ready, `the record as ${who}`);

      // The named owner accepts from their own workbench, attaches the evidence and names a deputy.
      await follow(d, "owner", "Will you be accountable for Refund helper?", 'document.getElementById("lc-accept-yes")');
      out.accepted_from_workbench = await t.js('(() => { const r = document.getElementById("lc-accept").getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight; })()');
      await d.record("lc-accept-yes", '!document.getElementById("lc-accept")', "the acceptance");
      out.attached = { asked: await count('#lc-evidence li[data-held="false"] input') - await count('#lc-evidence li[data-item="other"] input') };
      for (const item of ["validation", "monitoring", "exit_plan"]) {
        await d.set(`lc-ev-${item}`, `Shared drive, ${item}`);
        await act(d, `lc-ev-${item}-go`);
      }
      out.attached.missing_after = await count('#lc-evidence li[data-held="false"]:not([data-item="other"])');
      await d.pick("lc-deputy-who", "Cy Okoro");
      await act(d, "lc-deputy-go");
      out.deputy = (await one("#lc-done")).includes("Cy Okoro");

      // The compliance officer follows their own row to the assessing form, ticks this one system and says why.
      await follow(d, "compliance", "Decide which rule sets reach Refund helper", 'document.getElementById("assess-save")');
      out.rule_row_lands = await t.js('(() => { const r = document.getElementById("assess-form").getBoundingClientRect(); return r.top >= 0 && r.top < 400; })()');
      out.ticked = await t.js(`(() => { const box = Array.from(document.querySelectorAll("#assess-form [data-pick]")).find((b) => b.getAttribute("aria-label") === "Tick Refund helper"); box.checked = true; return !box.disabled; })()`);
      await change("assess-decision", "applies");
      await t.js('(() => { const s = document.getElementById("assess-activity"); s.value = Array.from(s.options).find((o) => o.value).value; s.dispatchEvent(new Event("change")); })()');
      await d.set("assess-basis", "It informs refunds");
      await d.set("assess-due", "2027-01-10");
      await d.record("assess-save", 'document.querySelector(".cw-said")', "the rule-set decision");
      out.rule_said = await one(".cw-said");
      await record("operator");
      out.stages.push(await stage());
      out.proposer_may_approve = await has("#lc-approve-go");

      await follow(d, "reviewer", "Approve or refuse Refund helper", 'document.getElementById("lc-approve-go")');
      await d.set("lc-a-kept", "Board minutes, 28 December");
      await d.set("lc-a-conditions", "A handler reads every draft");
      await act(d, "lc-approve-go");
      out.stages.push(await stage());
      out.approval_text = (await one("#lifecycle-facts")).replace(/\s+/g, " ");

      await follow(d, "operator", "Record the go-live of Refund helper", 'document.getElementById("lc-golive-go")');
      await d.set("lc-golive-on", "2026-12-28");
      await act(d, "lc-golive-go");
      out.stages.push(await stage());
      out.next_review = (await d.texts("#lifecycle-facts dd"))[2];
      return d.finish();
    },

    // W2: each of the four outcomes for something a source found.
    triage: async () => {
      const out = { dead_controls: [], outcomes: [] };
      const d = t.driver(out);
      await start("#/workbench?as=operator", 'document.querySelector("#queue > li.q-card")', "IT's workbench");
      const row = await t.js('Array.from(document.querySelectorAll("#queue > li.q-card")).find((e) => e.textContent.includes("Decide what Claude desktop app is")).textContent');
      out.asked = { count: (row.match(/\d+ devices?/) || [""])[0] };

      const open = (name) => follow(d, "operator", `Decide what ${name} is`, 'document.getElementById("lc-triage")');
      await open("Claude desktop app");
      await d.press("lc-outcome-add");
      await d.fresh(await t.js('document.getElementById("lc-triage-add").getAttribute("href")'), 'document.getElementById("propose-found") && document.querySelector("#lp-t-says .lc-tier-why")', "the intake filled from its source");
      out.filled_name = await t.js('document.getElementById("lp-name").value');
      for (const [id, value] of [["lp-purpose", "Drafts text"], ["lp-unit", "Claims"], ["lp-vendor", "Harbor Labs"], ["lp-model", "Not known"], ["lp-data", "Public pages"], ["lp-decisions", "None"], ["lp-golive", "2027-02-01"]]) await d.set(id, value);
      await d.pick("lp-owner", "Cy Okoro");
      for (const [key, value] of Object.entries(LOW)) await change(`lp-t-${key}`, value);
      await d.set("lp-is-ai", "ai");
      await d.press("lp-go");
      await t.until(`location.hash.includes("/asset/agt_") && ${BAR}`, "the added record");
      out.outcomes.push((await one("#lc-done")).includes("in the inventory as Proposed") ? "Added" : "");

      const settle = async (name, outcome, fill) => { await open(name); await d.press(`lc-outcome-${outcome}`); await fill(); await d.set("lc-triage-reason", "Settled in the test"); await d.press("lc-triage-go"); await says(); await d.scan(); return one("#lc-done"); };
      out.outcomes.push((await settle("Cursor", "not_ai", async () => {})).includes("not AI") ? "Not AI" : "");
      out.outcomes.push((await settle("ChatGPT desktop app", "duplicate", async () => { await d.set("lc-triage-ai", "ai"); await d.pick("lc-triage-target", "Claude desktop app"); })).includes("duplicate") ? "Duplicate" : "");
      out.outcomes.push((await settle("GitHub Copilot", "not_allowed", async () => { await d.set("lc-triage-ai", "not_sure"); })).includes("not allowed") ? "Not allowed" : "");

      await d.fresh("#/workbench?as=operator", 'document.querySelector("#queue > li.q-card")', "IT's workbench afterwards");
      out.left = await t.js('Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => e.textContent.includes("Decide what ")).length');
      await follow(d, "security", "Take GitHub Copilot out of service", 'document.querySelector("#main h1") && location.hash.includes("/quarantine/new/")');
      out.security_lands_on = await t.js("location.hash");
      return d.finish();
    },

    // W4: the review is overdue and a source reports a new version. The owner attests; the approval reopens.
    review: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await start("#/inventory/systems?as=operator&c=review_overdue", 'document.querySelector("#systems-table tr[data-row]")', "the Review overdue view");
      out.overdue_view = await d.texts("#systems-table tr[data-row] th.name a");
      await d.fresh("#/workbench?as=owner", 'document.querySelector("#queue > li.q-card")', "the owner's workbench");
      out.owner_actions = await d.texts("#queue > li.q-card:not([hidden]) a.q-next");
      await follow(d, "owner", "Attest Refund helper", 'document.getElementById("lc-review-go")');
      out.before = { stage: await stage() };
      await t.js('(document.querySelectorAll("#lc-review input[type=checkbox]").forEach((e) => { e.checked = true; }), true)');
      await act(d, "lc-review-go");
      out.attested = await one("#lc-done");
      await follow(d, "reviewer", "Approve Refund helper again", 'document.getElementById("lc-approve-go")');
      out.reopened = (await one("#lifecycle-facts")).includes("Approval out of date");
      await d.set("lc-a-kept", "Board minutes, 5 July");
      await act(d, "lc-approve-go");
      out.after = { stage: await stage() };
      return d.finish();
    },
  };
}
