// Browser phases of gap package "disposal". Run as: browser-check.mjs <base> <chrome> disposal:<phase>
//
// The estate is set up on the server's side by tests/test_gap_disposal.py before a phase runs: a retired
// assistant whose backup can still be recovered, a disposal case that waits for its clearance, a retention rule,
// a record set, two copies held elsewhere and a recovery plan. Nothing a browser sends says what a system holds.
// Every phase loads a page first and only then moves by changing the hash.

export function phases(t) {
  const { base, js, until, click, textOf, send, requests, consoleErrors } = t;
  const texts = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(selector)})).map((e) => e.textContent.trim().replace(/\\s+/g, " "))`);
  const one = (selector) => js(textOf(selector));
  const set = (id, value) => js(`(document.getElementById(${JSON.stringify(id)}).value = ${JSON.stringify(value)}, true)`);
  const api = (path, who = "operator") => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);
  const fresh = async (hash, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };
  // Press one control and wait for the screen to be drawn again in the state asked for.
  const press = async (id, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), document.getElementById(${JSON.stringify(id)}).click(), true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };
  const start = async (who) => {
    await send("Page.navigate", { url: `${base}/#/today?as=${who}` });
    await until('document.querySelector("#main h1")', `Today as ${who}`);
  };
  const out = { dead_controls: [], loud_dispose: [] };
  const scan = async () => {
    out.dead_controls.push(...await js(`Array.from(document.querySelectorAll('#main button[disabled], #main [aria-disabled]:not([aria-describedby="demo-reason"]), #main a:not([href]), #main a[href="#"], #main a[href=""]')).map((e) => location.hash + ": " + e.textContent.trim())`));
    // Nothing that stands out on any of these screens is called Destroy.
    const loud = await js('Array.from(document.querySelectorAll("#main button.primary, #main a.next:not(.quiet)")).map((e) => e.textContent.trim())');
    out.loud_dispose.push(...loud.filter((label) => /destroy|dispose|delete|purge|erase/i.test(label)));
  };
  const finish = () => {
    const inline = (r) => r.url.startsWith("data:") || r.url.startsWith("blob:");
    out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
    out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length).split("?")[0].replace(/[a-z]+_[0-9a-f]{20}/g, "{id}")}`);
    out.console_errors = consoleErrors;
    return out;
  };

  return {
    // The two case screens, the two documents, the recovery screen, and a clearance in part that is withdrawn.
    cases: async () => {
      await start("operator");
      const retired = (await api("/v1/retirements")).cases.find((c) => c.asset.name === "Invoice assistant");
      const today = (await api(`/v1/retirements/${retired.id}`)).as_of.slice(0, 10);
      const disposal = (await api("/v1/destructions")).cases[0];

      await fresh(`#/retirement/${retired.id}?as=operator`, 'document.getElementById("case-documents")', "the retirement case");
      out.retirement = {
        plan_notes: await texts("#case-plan-note"), people: await one("#people-says"), approved_by: await one("#approved-by"),
        decided: await texts(".check-decided"), check_histories: await js('document.querySelectorAll(".check-history").length'),
        a_history: (await texts(".check-history li"))[0], dates: await texts("#remains-list .date-source"), rules: await texts("#remains-list .rule-says"),
        history: await texts("#history > li"), chronology: await js('document.querySelectorAll("#case-chronology .chrono-row").length'),
        sells_a_plan: await js('/Premium capability/.test(document.getElementById("main").textContent)'),
      };
      await scan();

      await click("#record-document");
      await until('document.getElementById("doc-banner") && document.getElementById("doc-limits")', "the Retirement Evidence Record as a page");
      out.record = { title: await one("#main h1"), banner: await one("#doc-banner"), stamp: await texts("#doc-stamp dt, #doc-stamp dd"), fingerprint: await one("#doc-fingerprint"),
        headings: await texts(".doc-section h2"), limits: await texts("#doc-limits li"), buttons: await texts("#main button:not([aria-disabled])"), why_not: await texts("#doc-why-not li") };
      await scan();

      await fresh(`#/retention/recovery/${retired.id}?as=operator`, 'document.getElementById("recovery-standing") && document.getElementById("drill-form")', "the recovery screen as the operator");
      out.recovery = { simulation: await one("#recovery-simulation"), before: await one("#recovery-standing"), why: await one("#recovery-why"), plan: await one("#recovery-plan"),
        operator_reviews: await js('Boolean(document.getElementById("review-form"))') };
      await scan();
      await set("drill-on", today);
      await set("drill-result", "The backup was restored to a closed network and the assistant's entries were removed again");
      await press("drill-save", 'document.querySelector("#drills li")', "the recorded drill");
      out.recovery.drills = await texts("#drills li");
      await fresh(`#/retention/recovery/${retired.id}?as=reviewer`, 'document.getElementById("review-form")', "the recovery screen as the reviewer");
      out.recovery.reviewer_writes = await js('Boolean(document.getElementById("plan-form") || document.getElementById("drill-form"))');
      await scan();
      await press("plan-accept", '!document.getElementById("review-form") && document.getElementById("recovery-plan")', "the accepted plan");
      out.recovery.after = await one("#recovery-standing");

      // The reviewer reads where the case stands, clears two items with a condition, then withdraws.
      await fresh(`#/destruction/${disposal.id}?as=reviewer`, 'document.getElementById("clear-part")', "the disposal case as the reviewer");
      out.disposal = { headline: await one("#case-headline"), stage: await one("#plain-stage"), steps: await texts("#plain-steps li"), plan_notes: await texts("#case-plan-note"),
        asked: await js('document.getElementById("main").textContent.includes("asked for by Dana Whitfield, IT operator")'),
        retention: await texts("#retention-list li"), outside: await texts("#outside-copies li"), row_blocks: await texts(".retention-block"),
        items: await js('document.querySelectorAll("#clear-items .clear-item").length') };
      await scan();
      await js('(document.querySelectorAll("#clear-items .clear-item").forEach((box, i) => { box.checked = i < 2; }), true)');
      await set("clearance-condition", "Only after the month-end close");
      await press("clear-part-button", 'document.getElementById("cleared-part")', "the clearance in part");
      out.disposal.part = { headline: await one("#case-headline"), by: await one("#cleared-by"), says: await one("#cleared-part"), condition: await one("#clearance-condition-says"),
        records: await texts("#clearances .clearance-record"), still_offered: await js('Boolean(document.getElementById("clear-part-button"))'),
        withdraw_offered: await js('Boolean(document.getElementById("withdraw-clearance"))'), sign_offered: await js('Boolean(document.getElementById("sign-off"))') };
      await scan();
      await set("withdraw-note", "The month-end close moved");
      await press("withdraw-clearance", '!document.getElementById("withdraw-clearance")', "the withdrawn clearance");
      out.disposal.withdrawn = { headline: await one("#case-headline"), by: await one("#cleared-by"), records: await js('document.querySelectorAll("#clearances .clearance-record").length'),
        chronology: await js('document.querySelectorAll("#case-chronology .chrono-row").length'), history: await texts("#history > li") };
      await scan();

      await click("#proof-document");
      await until('document.getElementById("doc-banner") && document.getElementById("list-export")', "the sample proof-of-disposal page");
      out.proof = { title: await one("#main h1"), banner: await one("#doc-banner"), why_not: await texts("#doc-why-not li"), headings: await texts(".doc-section h2"),
        limits: await texts("#doc-limits li"), list_limits: await texts("#list-limits li"), buttons: await texts("#main button:not([aria-disabled])"), fingerprint: await one("#doc-fingerprint"),
        list: await one("#list-export") };
      await scan();
      return finish();
    },

    // Record sets, copies and their links, the rule set, the disposition log, the kinds and a recipe.
    records: async () => {
      await start("operator");
      const system = (await api("/v1/agents?limit=50")).agents.find((a) => a.display_name === "Invoice assistant").id;
      const retired = (await api("/v1/retirements")).cases.find((c) => c.asset.name === "Invoice assistant");
      const today = (await api(`/v1/retirements/${retired.id}`)).as_of.slice(0, 10);

      await fresh(`#/asset/${system}?as=operator`, 'document.getElementById("retention-block")', "the record of the system with its retention block");
      out.passport = { says: await one("#retention-says"), lines: await texts("#retention-lines li"), outside: await one("#retention-outside") };
      await scan();
      await click("#retention-open");
      await until('document.getElementById("record-sets") && document.getElementById("copies")', "records and copies for the system");
      out.system = { says: await one("#system-says"), records: await texts("#record-sets tbody tr"), copies: await texts("#copies tbody tr"),
        picture: await js('Boolean(document.querySelector("#copy-links svg"))'), picture_label: await js('(document.querySelector("#copy-links svg") || { getAttribute: () => "" }).getAttribute("aria-label")'),
        operator_forms: await js('Boolean(document.getElementById("record-form")) && Boolean(document.getElementById("copy-form"))'),
        suggestions: await texts("#suggestions li") };
      await js('(document.querySelectorAll("details.section").forEach((d) => { d.open = true; }), true)');
      out.system.links = await texts("details.section table tbody tr");
      await scan();

      // The records manager lists a second record set with no date, and records what a holder said.
      await fresh(`#/retention/system/${system}?as=records`, 'document.getElementById("record-form")', "records and copies as the records manager");
      await set("record-what", "Invoice images");
      await set("record-kept-in", "Assistant memory");
      await set("record-holder", "Storage administrator");
      await press("record-save", 'document.querySelectorAll("#record-sets tbody tr").length === 2', "the second record set");
      out.system.after_record = await texts("#record-sets tbody tr");
      const copy = await js('(document.querySelector("#copies select[id^=says-]") || {}).id');
      await set(copy, "deleted");
      await set(copy.replace("says-", "said-on-"), today);
      await press(copy.replace("says-", "statement-"), 'document.getElementById("copies").textContent.includes("Said deleted, not proved")', "what the holder said");
      out.system.after_statement = await texts("#copies tbody tr");
      await scan();

      await fresh("#/retention?as=records", 'document.getElementById("rule-form")', "the rule set as the records manager");
      out.rules = { note: await one("#rules-note"), before: await texts("#rules tbody tr") };
      await set("rule-name", "Payroll records");
      await set("rule-covers", "Pay runs and what they were worked out from");
      await set("rule-period", "6 years");
      await set("rule-trigger", "after the tax year ends");
      await press("rule-save", 'document.querySelectorAll("#rules tbody tr").length === 2', "the second rule");
      out.rules.after = await texts("#rules tbody tr");
      await scan();

      await fresh("#/retention/ledger?as=operator", 'document.getElementById("ledger")', "the disposition log");
      out.ledger = { says: await one("#ledger-says"), counts: await texts("#ledger-counts .tag"), rows: await js('document.querySelectorAll("#ledger tbody tr").length'),
        dispositions: await js('Array.from(new Set(Array.from(document.querySelectorAll("#ledger tbody tr td:nth-child(4)")).map((e) => e.textContent.trim())))'),
        limits: await texts("#doc-limits li"), buttons: await texts("#main button:not([aria-disabled])"), fingerprint: await one("#doc-fingerprint") };
      await scan();

      await fresh("#/retention/kinds?as=operator", 'document.getElementById("kinds")', "the kinds of thing");
      out.kinds = { rows: await js('document.querySelectorAll("#kinds tbody tr").length'), added: await js('Array.from(document.querySelectorAll("#kinds tbody tr")).filter((r) => r.textContent.includes("Added")).length'),
        not_added: await texts("#kinds-not-added li"), lede: await one("#main .lede"), about: await one("#about-data"), buttons: await texts("#main button:not([aria-disabled])") };
      await scan();

      // A recipe is saved from the retirement case, and a case is drafted for another system from it.
      await fresh("#/retention/recipes?as=operator", 'document.getElementById("recipes")', "the recipes, none yet");
      out.recipes = { empty: await one("#recipes"), form_before: await js('Boolean(document.getElementById("cohort-form"))') };
      await fresh(`#/retention/recovery/${retired.id}?as=operator`, 'document.getElementById("recipe-form")', "the recovery screen with its recipe form");
      out.replaced_before = await one("#replacements");
      await set("replacement-name", "Month-end close helper");
      await press("replacement-save", 'document.getElementById("replaced-by")', "the recorded replacement");
      out.replaced = await one("#replaced-by");
      await set("recipe-name", "Retire a finance helper");
      await press("recipe-save", 'document.getElementById("cohort-form")', "the saved recipe and the form to draft from it");
      out.recipes.saved = await texts("#recipes tbody tr");
      out.recipes.systems = await texts("#cohort-systems .pick");
      await js('(document.querySelectorAll("#cohort-systems .cohort-system").forEach((box) => { box.checked = true; }), true)');
      await click("#cohort-draft");
      await until('document.querySelector("#cohort-result p")', "what was drafted from the recipe");
      out.recipes.result = await one("#cohort-result p");
      out.recipes.drafted = await texts("#cohort-drafted li");
      out.recipes.refused = await texts("#cohort-refused li");
      await scan();

      await fresh("#/reports?as=operator", 'document.getElementById("retention-links")', "Reports with its ways in");
      out.reports = await texts("#retention-links a");
      await fresh("#/obligations/rules?as=operator", 'document.getElementById("retention-rules-link")', "Obligations with the way to the retention rule set");
      out.obligations = await texts("#retention-rules-link a");
      await fresh("#/requests?as=operator", 'document.getElementById("recipe-links")', "Requests with its ways in");
      out.requests = await texts("#recipe-links a");
      await scan();
      return finish();
    },

    // A sample sign-in reads every one of these screens and is offered nothing that writes.
    sample: async () => {
      await send("Page.navigate", { url: `${base}/#/today?as=acct-tech` });
      await until('document.getElementById("today-headline")', "Today");
      out.buttons = [];
      out.case_buttons = [];
      const read = async (hash, ready, what, kept = out.buttons) => {
        await fresh(hash, ready, what);
        for (const label of await texts("#main button:not([aria-disabled])")) if (!kept.includes(label)) kept.push(label);
        await scan();
      };
      const who = "premium-tech";
      const system = (await api("/v1/agents?limit=200", who)).agents.find((a) => a.key);
      await read("#/retention", 'document.getElementById("rules")', "the rule set of a sample");
      out.rule_form = await js('Boolean(document.querySelector("#rule-form button:not([aria-disabled])"))');
      out.rules_note = await one("#rules-note");
      await read("#/retention/ledger", 'document.getElementById("ledger") || document.getElementById("ledger-says")', "the disposition log of a sample");
      out.ledger = await one("#ledger-says");
      await read("#/retention/kinds", 'document.getElementById("kinds")', "the kinds of thing");
      await read("#/retention/recipes", 'document.getElementById("recipes")', "the recipes of a sample");
      out.cohort_form = await js('Boolean(document.querySelector("#cohort-form button:not([aria-disabled])"))');
      await read(`#/retention/system/${system.id}?as=${who}`, 'document.getElementById("record-sets")', "records and copies of a sample system");
      out.system = await one("#system-says");
      out.system_forms = await js('Boolean(document.querySelector("#record-form button:not([aria-disabled]), #copy-form button:not([aria-disabled])"))');
      const retired = (await api("/v1/retirements", who)).cases[0];
      const disposal = (await api("/v1/destructions", who)).cases[0];
      out.has_cases = { retirement: Boolean(retired), disposal: Boolean(disposal) };
      if (retired) {
        await read(`#/retirement/${retired.id}?as=${who}`, 'document.getElementById("case-documents")', "a sample retirement case", out.case_buttons);
        await read(`#/retention/record/${retired.id}?as=${who}`, 'document.getElementById("doc-banner")', "a sample Retirement Evidence Record page");
        out.record_banner = await one("#doc-banner");
        await read(`#/retention/recovery/${retired.id}?as=${who}`, 'document.getElementById("recovery-standing")', "a sample recovery screen");
        out.recovery_forms = await js('Boolean(document.querySelector("#plan-form, #drill-form, #review-form, #replacement-form, #recipe-form"))');
      }
      if (disposal) {
        await read(`#/destruction/${disposal.id}?as=${who}`, 'document.getElementById("plain-account")', "a sample disposal case", out.case_buttons);
        out.disposal_stage = await one("#plain-stage");
        await read(`#/retention/proof/${disposal.id}?as=${who}`, 'document.getElementById("doc-banner")', "a sample proof-of-disposal page");
        out.proof_banner = await one("#doc-banner");
      }
      return finish();
    },
  };
}
