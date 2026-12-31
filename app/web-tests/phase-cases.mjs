// Browser phases of gap package "cases": the out-of-service case as a security lead reads it, the pages a
// reviewer and an auditor open from it, and what Requests and an access request show.
//
// Each phase loads a page first and then moves by changing the address, as the other phases do. The data was
// set up over REST by the test that runs this; nothing here leaves the machine.

import { writeFileSync } from "node:fs";
import { join } from "node:path";

export function phases(t) {
  const { js, until, textOf } = t;
  const api = (path, who = "operator") => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);
  const begin = async (who = "operator") => {
    await t.send("Page.navigate", { url: `${t.base}/#/today?as=${who}` });
    await until('document.getElementById("today-headline")', "Today");
  };
  const has = (selector) => js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const count = (selector) => js(`document.querySelectorAll(${JSON.stringify(selector)}).length`);
  const text = (selector) => js(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); return e ? e.textContent.trim().replace(/\\s+/g, " ") : null; })()`);
  const controls = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(["button", "input", "select"].map((kind) => `${selector} ${kind}:not([aria-disabled])`).join(", "))})).map((e) => e.id || e.textContent.trim())`);

  return {
    // G-136 with G-021, G-034, G-044, G-062, G-063, G-091, G-093 and G-110: the case page itself.
    case: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin();
      const opened = (await api("/v1/quarantines")).cases[0];
      const page = `#/quarantine/${opened.id}`;
      const ready = 'document.getElementById("case-headline") && document.getElementById("holds-here")';
      await d.fresh(`${page}?as=operator`, ready, "the case");
      out.first = {
        headline: await text("#case-headline"), groups: await d.texts("#check-strip .check-group-title"), segments: await count("#check-strip .check-seg"),
        strip_words: await d.texts("#check-strip .check-seg .sr-only"), count_says: await text("#count-says"),
        exposed: await text("#still-exposed"), waits: await d.texts("#waits-on li"), review: await text("#review-line"),
        map: await has("#cut-map svg"), map_label: await js('(document.querySelector("#cut-map svg") || { getAttribute: () => null }).getAttribute("aria-label")'),
        columns: await d.texts("#case-checks thead th"), rows: await count("#case-checks tbody tr"),
        first_row: await text("#case-checks tbody tr"), hold_notes: await count("#case-checks .hold-note"),
        copy_buttons: await count('#case-checks button[id^="outbox-copy-"]'), task_controls: await count(".task-control"),
        record_all: await text("#record-all"), watch: await text("#case-watch"), chrono_rows: await count("#case-chronology .chrono-row"),
        chrono_kinds: await js('Array.from(new Set(Array.from(document.querySelectorAll("#case-chronology .chrono-kind")).map((e) => e.textContent.trim())))'),
        plan_words: await js('/Premium|Essentials|upgrade|when the plan changed/i.test(document.getElementById("main").textContent)'),
        report_link: await has('#case-report-link[href*="/quarantine/report/"]'),
      };
      // What stands under a hold: capture first, the vendor warning, IT's question, and a neighbour's hold.
      out.hold = {
        banner: await text("#holds-here"), capture: await count("#capture-first li"), vendor: await text("#vendor-warning"),
        questions: await d.texts("#hold-questions > li > strong"), unanswered: await text(".hold-answer.none"),
        near: await text("#holds-near"), ask_form: await has("#ask-counsel"), answer_form: await has('[id^="hold-answer-text-"]'),
      };
      // The message for one administrator is there to copy. Pressing sends nothing.
      // The message goes through the outbox, whose key names this case and this check.
      const copyC1 = '#case-checks button[id^="outbox-copy-"][id$="-C1"]';
      await js(`(document.querySelector(${JSON.stringify(copyC1)}).click(), true)`);
      await t.sleep(300);
      out.copied = { status: await text(`${copyC1} + [role=status]`), posts: t.requests.filter((r) => r.method !== "GET").length };
      // Name who a check is with, and a day to answer by.
      await d.pick("assign-C3", "Ana");
      await d.set("assign-due-C3", "2026-12-31");
      await d.record("assign-go-C3", ready, "the case after a person was named");
      out.named = { waits: await d.texts("#waits-on li"), with: await js('Array.from(document.querySelectorAll("#case-checks tbody tr")).map((r) => r.children[4].textContent.trim().replace(/\\s+/g, " "))') };
      // Every hand-off recorded as asked at once.
      await d.record("record-all", `${ready} && !document.getElementById("record-all")`, "the case after every hand-off was recorded");
      out.all_asked = { headline: await text("#case-headline"), task_controls: await count(".task-control"), acknowledged: await has("#task-C1 option[value=acknowledged]") };
      // Asking for fresh reports answers with who to ask for what.
      await d.record("ask-readings", `${ready} && document.getElementById("asked-for")`, "the case after fresh reports were asked for");
      out.asked_for = await text("#asked-for");
      // Reports arrive as a file. Its name and who brought it in are kept and shown on the check's own row.
      const now = (await api(`/v1/quarantines/${opened.id}`));
      const queue = now.checks.find((k) => k.key === "queue");
      writeFileSync(join(t.work, "queue export.csv"), `Check,Source,Result,Occurred at,Collected at\n${queue.ref},${queue.authority},${queue.desired},${now.as_of},${now.as_of}\n`, "utf8");
      await t.choose("queue export", "#readings-file");
      await until('document.getElementById("import-readings")', "the reports preview");
      await d.record("import-readings", `${ready} && document.getElementById("case-note")`, "the case after the reports");
      out.imported = { note: await text("#case-note"), row: await js(`Array.from(document.querySelectorAll("#case-checks tbody tr")).map((r) => r.textContent.replace(/\\s+/g, " ")).find((x) => x.startsWith(${JSON.stringify(queue.ref)}))`) };
      // Counsel reads the same page, is offered the answer and nothing else, and records one.
      await d.fresh(`${page}?as=counsel`, `${ready} && document.getElementById("hold-guidance")`, "the case as counsel");
      out.counsel = { controls: await controls("#main"), ask_form: await has("#ask-counsel") };
      await d.set("hold-answer-text-0", "Export the run history and the schedule definition first");
      await d.record("hold-answer-0", `${ready} && document.querySelector(".hold-answer:not(.none)")`, "the case after counsel answered");
      out.answered = await text(".hold-answer:not(.none)");
      await d.fresh(`${page}?as=operator`, ready, "the case with counsel's answer");
      out.after_answer = { note: await text("#case-checks .hold-note"), answer: await text(".hold-answer:not(.none)") };
      // A reviewer reads it and is offered nothing to record.
      await d.fresh(`${page}?as=reviewer`, ready, "the case as a reviewer");
      out.reviewer = { controls: await controls("#main"), headline: await text("#case-headline") };
      return d.finish();
    },

    // G-053, G-055, G-109, G-110, G-111, G-128, G-024, G-032: the pages around a case.
    pages: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin();
      const opened = (await api("/v1/quarantines")).cases[0];
      const full = await api(`/v1/quarantines/${opened.id}`);
      await d.fresh(`#/quarantine/report/${opened.id}?as=auditor`, 'document.getElementById("report-scope")', "the report for a reviewer");
      out.report = {
        title: await text("#main h1"), sections: await d.texts("#main h2"), buttons: await d.texts("#main button:not([aria-disabled])"),
        evidence: await count('#main a[href*="/proofs/"]'), exposed: await d.texts("#report-exposed li"), limits: await count("#report-limits li"),
        bundle: await text("#bundle-says"), head: await text("#bundle-head dd"), about: await text("#report-about"),
      };
      const proof = await js(`document.querySelector('#main a[href*="/proofs/"]').getAttribute("href")`);
      await d.fresh(proof, 'document.getElementById("proof-entry")', "one proof");
      out.proof = { title: await text("#main h1"), terms: await d.texts("#proof dt"), entry: await d.texts("#proof-entry dt"), hash: await text("#proof-entry dd .mono") };
      // The cases on one system, read together, on the system's own page.
      await d.fresh(`#/asset/${full.asset.id}?as=operator`, 'document.getElementById("cases-joined")', "the system's page with its cases");
      out.joined = { stage: await text("#joined-stage"), rows: await count("#cases-joined tbody tr"), checkpoint: await text("#joined-checkpoint") };
      // A new case: a template fills a review date in, and the page says whether one deployment can be covered.
      const other = (await api("/v1/agents?limit=200")).agents.find((a) => a.key === "A-2");
      await d.fresh(`#/quarantine/new/${other.id}?as=operator`, 'document.getElementById("case-form")', "a new out-of-service case");
      out.fresh = { templates: await d.texts("#case-template option"), deployment: await text("#deployment-says"), near: await text("#holds-near") };
      await js('(() => { const s = document.getElementById("case-template"); s.value = "incident"; s.dispatchEvent(new Event("change")); return true; })()');
      out.fresh.filled = { review: await js('document.getElementById("case-review").value'), cycle: await js('document.getElementById("case-cycle").value'), says: await text("#template-says") };
      // Requests, under Cases, opens on what waits on the person, with a list under each type and one review date.
      await d.fresh("#/requests?as=operator", 'document.getElementById("waiting-on-you")', "Requests");
      out.requests = {
        tabs: await d.texts("#case-type option"), current: await js('document.getElementById("case-type").selectedOptions[0].textContent.trim()'),
        shown: await js('Array.from(document.querySelectorAll(".tab-panel")).filter((p) => !p.hidden).map((p) => p.id)'),
        desk: await d.texts("#waiting-on-you h3"), kept: await has("#cases") && await has("#retirements") && await has("#destructions"),
        number_on_page: (await d.shown()).includes(opened.number), buttons: await d.texts("#main button:not([aria-disabled])"),
      };
      await d.fresh("#/requests/service?as=operator", 'document.querySelector("#panel-service:not([hidden])")', "the out-of-service list");
      out.list = { shown: await js('Array.from(document.querySelectorAll(".tab-panel")).filter((p) => !p.hidden).map((p) => p.id)'),
        columns: await d.texts("#panel-service thead th"), row: await text("#panel-service tbody tr"), current: await js('document.getElementById("case-type").selectedOptions[0].textContent.trim()') };
      out.review_on = full.review.on;
      // A sample sign-in reads the same screens and is offered nothing that records.
      await d.fresh("#/requests?as=acct-tech", 'document.getElementById("waiting-on-you")', "Requests for a sample sign-in");
      out.sample = { buttons: await d.texts("#main button:not([aria-disabled])"), tabs: await d.texts("#case-type option") };
      return d.finish();
    },

    // G-104: asking for fresh reports can also read the sources that are connected, and says what it read.
    sources: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin();
      const opened = (await api("/v1/quarantines")).cases[0];
      const ready = 'document.getElementById("case-headline") && document.getElementById("holds-here")';
      await d.fresh(`#/quarantine/${opened.id}?as=operator`, ready, "the case with two sources connected");
      out.offered = await has("#ask-sources");
      await d.record("ask-sources", `${ready} && document.getElementById("case-note")`, "the case after the connected sources were read");
      out.note = await text("#case-note");
      out.row = await js('Array.from(document.querySelectorAll("#case-checks tbody tr")).map((r) => r.textContent.replace(/\\s+/g, " ")).find((x) => x.startsWith("C1"))');
      out.count = await text("#count-says");
      return d.finish();
    },

    // G-109: where a source tells two deployments apart, a case can cover one of them.
    scope: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin();
      const system = (await api("/v1/agents?limit=200")).agents.find((a) => a.key === "UW-08");
      await d.fresh(`#/quarantine/new/${system.id}?as=operator`, 'document.getElementById("case-form")', "a new case for a system with two deployments");
      out.choices = await d.texts("#case-deployment option");
      out.says = await text("#deployment-says");
      await d.pick("case-deployment", "Only D8");
      await d.set("case-reason", "This deployment answers brokers on its own");
      await js('(() => { const s = document.getElementById("case-owner"); if (s.options.length > 1) s.selectedIndex = 1; return true; })()');
      await js('(window.__before = document.querySelector("#main > *"), document.getElementById("save-case").click(), true)');
      await until('document.querySelector("#main > *") !== window.__before && document.getElementById("case-headline")', "the case for one deployment");
      await d.scan();
      out.made = { says: await text("#case-deployment-says"), rows: await count("#case-checks tbody tr"), state: await text("#case-state"), count: await text("#count-says") };
      await d.fresh("#/requests/service?as=operator", 'document.querySelector("#panel-service:not([hidden])")', "the out-of-service list");
      out.listed = await text("#panel-service tbody tr");
      return d.finish();
    },

    // G-117 and the reviewer's desk: who an access request waits on, its two proofs and a renewal.
    requests: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin();
      const request = (await api("/v1/access-requests")).requests[0];
      const ready = 'document.getElementById("request-state") && document.getElementById("request-more")';
      await d.fresh(`#/requests/${request.id}?as=operator`, ready, "an approved request");
      out.request = { asks: await text("#request-asks"), handoff: await text("#request-handoff"), copy: await has("#copy-request-handoff"),
        said: await text("#said-in-place"), seen: await text("#seen-in-place"), approved_by: await text("#approved-by") };
      await d.set("in-place-admin", "Lee Park");
      await d.record("record-in-place", `${ready} && document.querySelector("ul#said-in-place")`, "the request after the administrator's word");
      out.word = { said: await text("#said-in-place"), seen: await text("#seen-in-place"), actual: await text("#actual-statement") };
      await d.set("renew-until", "2027-06-30");
      await js('(window.__before = document.querySelector("#main > *"), document.getElementById("draft-renewal").click(), true)');
      await until('document.querySelector("#main > *") !== window.__before && document.getElementById("renewal-says")', "the renewal draft");
      await d.scan();
      out.renewal = { state: await text("#request-state"), says: await text("#renewal-says"), differs: await d.texts("#renewal-differs li"), other: await js("location.hash.includes(" + JSON.stringify(request.id) + ")") };
      // A reviewer reads what waits on them and what they approved.
      await d.fresh("#/requests?as=reviewer", 'document.getElementById("waiting-on-you")', "Requests as a reviewer");
      out.desk = { says: await t.js('document.getElementById("desk-says").textContent'), heads: await d.texts("#waiting-on-you h3"), given: await text("#waiting-on-you table:nth-of-type(1)") };
      return d.finish();
    },

    // G-025, G-044 and G-115: new access that nobody asked for, refused where it is shown, and a rule about it.
    review: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin();
      const asset = (await api("/v1/access-requests")).requests[0].asset.id;
      await d.fresh(`#/asset/${asset}?as=reviewer`, 'document.getElementById("access-review")', "the system's page as a reviewer");
      out.review = { status: await text("#access-review-status"), can: await has("#refuse-change") };
      await d.set("refuse-note", "Sending outside the firm was never asked for");
      await d.record("refuse-change", 'document.getElementById("access-review") && !document.getElementById("refuse-change")', "the page after the refusal");
      out.refused = { status: await text("#access-review-status") };
      // A rule about one operation: set here, and reported as a violation only where a source shows use.
      await d.fresh("#/rules?as=operator", 'document.getElementById("rule-form")', "the rules");
      out.rules = { title: await text("#tab-title"), section: await text("#main h1"), fixed: await count("#rule-fixed li"), examples: await count("#main table:last-of-type tbody tr") };
      await js('(() => { const s = document.getElementById("rule-operation"); s.value = "send"; const w = document.getElementById("rule-where"); w.value = "outside"; w.dispatchEvent(new Event("change")); return true; })()');
      await d.set("rule-note", "No automation sends outside the firm");
      await d.record("set-rule", 'document.querySelector("#main table tbody tr")', "the rules after one was set");
      out.rule = { rules: await d.texts("#main table:first-of-type tbody tr td:first-child strong"), headings: await d.texts("#main h2"), tags: await d.texts("#main .tag") };
      await d.fresh("#/rules?as=acct-tech", 'document.querySelector("#main h1")', "the rules for a sample sign-in");
      out.sample = { buttons: await d.texts("#main button:not([aria-disabled])"), controls: await controls("#main") };
      return d.finish();
    },
  };
}
