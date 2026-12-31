// Browser phases of gap package "compliance": Reports in tabs, a review with every sample kept and one relied on,
// the freeze form with its preview, a decision trace with its Approval step, documents that print, and the
// records behind a review. Run as "compliance:<phase>" by browser-check.mjs, which hands over its tools.

export function phases(t) {
  const one = (selector) => t.js(t.textOf(selector));
  const has = (selector) => t.js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const count = (selector) => t.js(`document.querySelectorAll(${JSON.stringify(selector)}).length`);
  const attr = (selector, name) => t.js(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); return el ? el.getAttribute(${JSON.stringify(name)}) : null; })()`);
  const fire = (id, type) => t.js(`(document.getElementById(${JSON.stringify(id)}).dispatchEvent(new Event(${JSON.stringify(type)}, { bubbles: true })), true)`);
  const shownNow = (id) => t.js(`(() => { const el = document.getElementById(${JSON.stringify(id)}); return Boolean(el) && !el.closest("[hidden]"); })()`);
  const rowWith = (table, text) => t.js(`(() => { const r = Array.from(document.querySelectorAll(${JSON.stringify(`${table} tbody tr`)})).find((x) => x.textContent.includes(${JSON.stringify(text)}));
    return r ? r.textContent.trim().replace(/\\s+/g, " ") : null; })()`);
  const hrefWith = (selector, text) => t.js(`(() => { const a = Array.from(document.querySelectorAll(${JSON.stringify(selector)})).find((x) => x.textContent.includes(${JSON.stringify(text)}));
    return a ? a.getAttribute("href") : null; })()`);
  const display = (selector) => t.js(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); return el ? getComputedStyle(el).display : null; })()`);
  const tabs = async () => ({ all: await t.js('Array.from(document.querySelectorAll("#section-tabs a")).map((a) => a.textContent.trim())'), current: await one('#section-tabs a[aria-current="page"]') });
  const preview = async (d, what) => {
    await d.press("sample-preview");
    await t.until('(() => { const b = document.getElementById("sample-freeze"); return Boolean(b) && !b.closest("[hidden]"); })()', what);
  };

  // The examiner's twelve of the synthetic insurer.
  const TWELVE = ["UWD-0412", "UWD-0433", "UWD-0458", "UWD-0502", "UWD-0519", "UWD-0544", "UWD-0561", "UWD-0603", "UWD-0625", "UWD-0977", "UWD-0981", "UWD-0990"];

  return {
    // The read-only insurer: everything a first visitor reads, and nothing to press that records.
    sample: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=ins-cco` });
      await t.until('document.getElementById("today-headline")', "Today as the compliance officer");

      // Assurance opens on the examinations, Reports on its downloads, and each tab is a link.
      await d.fresh("#/assurance?as=ins-cco", 'document.querySelector(\'#compliance a[href*="/exam/"]\')', "Assurance as the compliance officer");
      out.cco_tabs = await tabs();
      out.reviews_row = await rowWith("#compliance", "EX-17");
      out.record_links = await d.texts("#review-records a");
      const exam = (await attr('#compliance a[href*="/exam/"]', "href")).match(/exm_[0-9a-f]{20}/)[0];
      await d.fresh("#/reports/downloads?as=ins-cco", 'document.getElementById("digest")', "the downloads tab");
      out.downloads = { tabs: await tabs(), planned: ((await one("#about-data")) || "").includes("Not produced here. A brief every quarter"), reviews_here: await has('#main a[href*="/exam/"]') };
      await d.fresh("#/reports?as=ins-it", 'document.getElementById("inventory-file")', "Reports as IT");
      out.it = { tabs: await tabs(), review_links: await has('#main a[href*="/exam/"], #main a[href*="/matters"]') };
      await d.fresh("#/assurance?as=ins-it", 'document.getElementById("compliance")', "Assurance as IT");
      Object.assign(out.it, { note: await one("#compliance"), assurance_tabs: (await tabs()).all, assurance_links: await has('#main a[href*="/exam/"], #main a[href*="/matters"]') });
      await d.fresh("#/reports?as=lab-tech", 'document.getElementById("digest")', "Reports on the Free plan");
      out.locked_digest = { text: await one("#digest"), card: await has("#digest.card"), controls: await count("#digest button, #digest a, #digest input"), heading: await has("#digest h3") };
      await d.fresh("#/brief?as=ins-cco", 'document.getElementById("section-tabs") && document.getElementById("brief-headline")', "the brief with the Reports tabs");
      out.brief_tabs = await tabs();

      // The review: sections, a results picture, every sample, where its decisions come from.
      await d.fresh(`#/exam/${exam}?as=ins-cco`, 'document.getElementById("sample-count") && document.getElementById("samples")', "the review");
      out.review = {
        crumbs: await one("#crumbs"), jumps: await d.texts("#jumps a"), headline: await one("#sample-count"), funnel: await has("#funnel svg"),
        relied: await one("#relied"), revisions: await d.texts("#samples tbody tr"), assigned: await rowWith("#sample", "UWD-0977"), unassigned: await rowWith("#sample", "Nobody assigned"),
        picture: await has("#population-picture svg"), rule: await one("#population-rule"), outside: await d.texts("#population-outside li"),
        stated: await one("#scope-stated"), stated_outside: await d.texts("#scope-outside-list li"), reconciliation: await one("#reconciliation strong"),
        buttons: await d.texts("#main button:not([aria-disabled])"), stamp: await one("#stamp"), forms: await count("#freeze button:not([aria-disabled]), #rely-form button:not([aria-disabled]), #scope-form button:not([aria-disabled]), #release-form button:not([aria-disabled])"),
      };
      // What is folded on screen is opened for a print and folded again afterwards.
      const folded = '#main .doc details:not([open]):not(.no-print)';
      out.review.folded = await count(folded);
      await t.js('(window.dispatchEvent(new Event("beforeprint")), true)');
      out.review.folded_in_print = await count(folded);
      await t.js('(window.dispatchEvent(new Event("afterprint")), true)');
      out.review.folded_after = await count(folded);
      const before = await t.js("location.hash");
      await t.js('(document.querySelector(\'#jumps a[data-part="samples"]\').click(), true)');
      out.review.jump = { same_screen: (await t.js("location.hash")) === before, focus_in: await t.js('Boolean(document.activeElement && document.activeElement.closest("#samples"))') };

      // The sample: who drew it, on whose word the review relies on it, and nothing to redraw for a hand-picked one.
      await d.fresh(await attr("#snapshot", "href"), 'document.getElementById("rerun")', "the frozen sample");
      out.sample = { title: await one("#main h1"), standing: await one("#sample-standing"), drawn: await one("#sample-method-says"), rerun: await one("#rerun strong"),
        rerun_says: await one("#rerun"), steps: await count("#redraw-steps li"), rows: await count("#selected tbody tr"), stamp: await one("#stamp"), buttons: await d.texts("#main button:not([aria-disabled])") };
      await d.fresh("#/sampling?as=ins-cco", 'document.getElementById("method-steps")', "the published method");
      out.method = { name: await one("#method-name"), steps: await count("#method-steps li"), example: await one("#method-sample"), values: await count("#method-check tbody tr") };

      // A decision that cannot be reconstructed: back to its review, the Approval step, what went in, a plain sheet.
      await d.fresh(`#/exam/${exam}?as=ins-cco`, 'document.getElementById("sample-count")', "the review, again");
      const broken = await hrefWith('#sample tbody a[href*="/decision/"]', "UWD-0977");
      const complete = await hrefWith('#sample tbody a[href*="/decision/"]', "UWD-0412");
      await d.fresh(broken, 'document.getElementById("reconstruction")', "a decision trace");
      out.trace = { back: await one("#back-to-review"), back_href: await attr("#back-to-review", "href"), verdict: await one("#reconstruction"), approval: await one("#approval-step .chain-head"),
        approval_says: await one("#approval-step"), chain: await d.texts("#chain .chain-link .chain-name"), picture: (await d.texts("#lineage svg text")).join(" | "),
        inputs: await count("#inputs tbody tr"), kept_in: await d.texts("#chain .kept-in"), sheet: await d.texts("#sheet-lines li"), stamp: await one("#stamp"),
        buttons: await d.texts("#main button:not([aria-disabled])"), lookup_form: await has("#lookup-form button:not([aria-disabled])") };
      await d.fresh(complete, 'document.getElementById("reconstruction")', "a complete decision trace");
      out.looked_up = await one("#lookup-human_review");

      // An exception case names its people. The evidence owed, the provider and the empty hand-over list.
      await d.fresh("#/assurance?as=ins-cco", 'document.querySelector(\'#compliance a[href*="/exception/"]\')', "Assurance, for the case");
      await d.fresh(await attr('#compliance a[href*="/exception/"]', "href"), 'document.getElementById("exception-state")', "the exception case");
      out.case = { opened: await one("#case-opened"), criteria: await one("#criteria"), retests: await one("#retests"), history: await d.texts("#case-history li"), forms: await count("#criteria-form button:not([aria-disabled]), #retest-form button:not([aria-disabled]), #accept-risk button:not([aria-disabled]), #close-exception button:not([aria-disabled])") };
      await d.fresh("#/assurance/evidence?as=ins-cco", 'document.getElementById("owed")', "evidence of testing and oversight");
      out.assurance = { scope: await one("#assurance-scope"), owed: await count("#owed tbody tr"), asked: await rowWith("#owed", "Dana Okafor"), kept: await rowWith("#testing", "DOC-7781"),
        oversight: await rowWith("#oversight", "Board minutes"), states: [...new Set(await d.texts("#testing .tag, #oversight .tag"))].sort(), forms: await count("#evidence-form button:not([aria-disabled]), #ask-form button:not([aria-disabled])"), bars: await count("#testing-summary svg, #oversight-summary svg") };
      await d.fresh("#/providers?as=ins-cco", 'document.getElementById("providers")', "service providers");
      out.providers = { row: await rowWith("#providers", "credit-score-vendor"), named: await d.texts("#providers-named li"), form: await has("#provider-form button:not([aria-disabled])") };
      await d.fresh("#/releases?as=ins-cco", 'document.getElementById("releases")', "documents handed over");
      out.releases = await one("#releases");
      await d.fresh("#/audit-rooms?as=ins-cco", 'document.getElementById("rooms")', "audit rooms");
      out.rooms = { text: await one("#rooms"), form: await has("#room-form button:not([aria-disabled])") };

      // A preview reads as a document: tables, every clock, the fingerprint at its foot, and it prints.
      await d.fresh("#/previews?as=ins-cco", 'document.getElementById("linked-reports")', "report previews");
      out.previews = { tabs: await tabs(), documents: await d.texts("#linked-reports tbody tr td:first-child"), forms: await count("#preview-form button:not([aria-disabled]), #document-form button:not([aria-disabled])") };
      await d.fresh(await hrefWith('#previews a[href*="/report/"]', "RP-0001"), 'document.getElementById("report-foot")', "the appendix");
      out.report = { title: await one("#main h1"), state: await one("#report-state"), prepared: await one("#prepared-by"), foot: await one("#report-foot"), note: await one("#print-note"),
        states: await d.texts(".report-section .section-state"), tables: await count(".report-section table"), testing: await one("#section-testing"), oversight: await one("#section-oversight .section-state"),
        missing: await count(".missing-list li"), linked: await d.texts("#linked li"), buttons: [...new Set(await d.texts("#main button:not([aria-disabled])"))], handed: await one("#release-none") };

      // Printed, the document stands alone: no menu, no tools, no links to other screens; the foot stays.
      await t.send("Emulation.setEmulatedMedia", { media: "print" });
      out.report.print = { tools: await display("#doc-tools"), note: await display("#print-note"), side: await display("#side"), crumbs: await display("#crumbs"),
        linked: await display("#linked"), foot: await display("#report-foot"), facts: await display("#report-facts") };
      await t.send("Emulation.setEmulatedMedia", { media: "" });

      // On a system's page: its decisions, searched by reference. IT is told how many and shown none.
      const system = (await t.js(`fetch("/v1/agents?limit=200", { headers: { Authorization: "Bearer local-fixture-ins-cco" } }).then((r) => r.json())`)).agents.find((a) => a.key === "UW-15").id;
      await d.fresh(`#/asset/${system}?as=ins-cco`, 'document.getElementById("asset-decisions") && document.getElementById("stamp")', "the system's page");
      out.system = { says: await one("#asset-decisions p"), rows: await count("#decision-results tbody tr"), stamp: await one("#stamp"), print: await has("#print-page") };
      await d.set("decision-search", "0412");
      await fire("decision-search", "input");
      await t.until('document.querySelectorAll("#decision-results tbody tr").length === 1', "the narrowed decision search");
      out.system.found = await d.texts("#decision-results tbody tr td:first-child");
      await d.fresh(`#/asset/${system}?as=ins-it`, 'document.getElementById("stamp")', "the system's page as IT");
      out.system.it = { card: await one("#asset-decisions"), references: /UWD-\d/.test((await one("#asset-decisions")) || "") };

      // The rule sets name a quarterly brief, and it now leads somewhere.
      await d.fresh("#/obligations?as=ins-cco", 'document.getElementById("requirements")', "rule sets and scope");
      out.quarterly = { text: await one("#quarterly-brief"), href: await attr("#quarterly-brief a", "href"), tabs: await tabs() };

      // The auditor reads the same review, and a read-only sample offers nothing to freeze.
      await d.fresh(`#/exam/${exam}?as=ins-audit`, 'document.getElementById("samples")', "the review as the auditor");
      out.auditor = { buttons: await d.texts("#main button:not([aria-disabled])"), freeze: await has("#freeze button:not([aria-disabled])"), drawn_by: await rowWith("#samples", "EX-17:r1") };
      return d.finish();
    },

    // A local workspace: a review, three samples, a mark, a stated scope, a case, what was looked up, a hand-over,
    // evidence owed, a provider, an examiner package and an audit room.
    practice: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=compliance` });
      await t.until('document.getElementById("today-headline")', "Today as the compliance officer");
      await d.fresh("#/assurance?as=compliance", 'document.getElementById("exam-open")', "Assurance as the compliance officer");
      await d.set("exam-ref", "EX-31");
      await d.set("exam-title", "Underwriting review, second run");
      await d.set("exam-from", "2026-01-01");
      await d.set("exam-to", "2026-12-31");
      await d.record("exam-open", 'location.hash.includes("/exam/exm_") && document.getElementById("sample-count")', "the new review");
      const exam = (await t.js("location.hash")).match(/exm_[0-9a-f]{20}/)[0];
      out.officer_freezes = await has("#freeze");

      // The auditor: only the chosen method's fields, a preview that stores nothing, then a confirmation.
      await d.fresh(`#/exam/${exam}?as=auditor`, 'document.getElementById("sample-preview")', "the review as the auditor");
      out.form = { buttons: await d.texts("#main button:not([aria-disabled])"), random: await shownNow("sample-size"), judgment: await shownNow("sample-selected"), confirm: await has("#sample-freeze") };
      await d.set("sample-method", "judgment");
      await fire("sample-method", "change");
      out.form.after_choice = { random: await shownNow("sample-size"), judgment: await shownNow("sample-selected") };
      await d.set("sample-selected", TWELVE.join(", "));
      await d.set("sample-rationale", "Twelve decisions chosen across outcomes and issuing systems.");
      await preview(d, "the first preview");
      out.first_preview = { name: await one("#preview-name"), selected: (await one("#preview-selected")).split(", ").length };
      await fire("sample-rationale", "input");
      out.first_preview.cleared_by_an_edit = !(await shownNow("sample-preview-box"));
      await preview(d, "the first preview, again");
      await d.record("sample-freeze", 'document.getElementById("snapshot")', "the first frozen sample");
      out.first = { snapshot: await one("#snapshot"), headline: await one("#sample-count"), revisions: await count("#samples tbody tr") };

      // A second sample replaces nothing, and a working sample is the auditor's alone.
      await d.set("sample-method", "random");
      await fire("sample-method", "change");
      await d.set("sample-size", "5");
      await d.set("sample-seed", "audit-second-draw");
      await preview(d, "the second preview");
      out.second_preview = await one("#preview-name");
      await d.record("sample-freeze", 'document.querySelectorAll("#samples tbody tr").length === 2', "the second frozen sample");
      out.second = { snapshot: await one("#snapshot"), headline: await one("#sample-count"), revisions: await d.texts("#samples tbody tr"), relied: await one("#relied") };
      await d.set("sample-method", "random");
      await d.set("sample-keep", "working");
      await d.set("sample-size", "4");
      await d.set("sample-seed", "my-own-check");
      await preview(d, "the working preview");
      out.working_preview = await one("#preview-name");
      await t.js('(window.__before = document.querySelector("#main > *"), document.getElementById("sample-freeze").click(), true)');
      await t.until('document.querySelector("#main > *") !== window.__before && location.hash.includes("/sample/smp_") && document.getElementById("sample-standing")', "the working sample's page");
      await d.scan();
      out.working = { title: await one("#main h1"), standing: await one("#sample-standing strong"), rerun: await one("#rerun strong"), handed_over: await has("#handed-over") };
      await d.fresh(`#/exam/${exam}?as=auditor`, 'document.getElementById("working-list")', "the review with the auditor's working sample");
      out.working.listed_for_drawer = await d.texts("#working-list li");
      out.working.headline_after = await one("#sample-count");
      out.auditor_marks = await has("#rely-form");

      // The compliance officer marks the second sample. The headline, the page and the Reports row follow the mark.
      await d.fresh(`#/exam/${exam}?as=compliance`, 'document.getElementById("rely-ask")', "the review as the compliance officer");
      out.officer_sees_working = await has("#working-list");
      await d.pick("rely-sample", "EX-31:r2");
      await d.set("rely-reason", "The engagement letter asks for a random draw.");
      await d.press("rely-ask");
      await d.record("rely-confirm", '(document.getElementById("snapshot") || {}).textContent === "EX-31:r2"', "the marked sample");
      out.marked = { snapshot: await one("#snapshot"), relied: await one("#relied"), headline: await one("#sample-count"), marks: await count("#marks li") };
      await d.fresh("#/assurance?as=compliance", 'document.querySelector(\'#compliance a[href*="/exam/"]\')', "Assurance after the mark");
      out.marked.reports_row = await rowWith("#compliance", "EX-31");
      await d.fresh(`#/exam/${exam}?as=compliance`, 'document.getElementById("rely-ask")', "the review, to mark the first sample back");
      await d.pick("rely-sample", "EX-31:r1");
      await d.set("rely-reason", "The examiner's twelve are the sample the request letter names.");
      await d.press("rely-ask");
      await d.record("rely-confirm", '(document.getElementById("snapshot") || {}).textContent === "EX-31:r1"', "the first sample marked again");
      out.marked_back = { snapshot: await one("#snapshot"), headline: await one("#sample-count"), marks: await count("#marks li") };

      // What the review covers, in a person's words, and a count that does not reconcile.
      await d.set("scope-covers", "Underwriting and pricing decisions issued in 2026");
      await d.set("scope-outside", "Claims: no decision source is connected for claims");
      await d.set("scope-total", "21");
      await d.set("scope-source", "Underwriting system");
      await d.record("scope-record", 'document.getElementById("scope-outside-list")', "the stated scope");
      out.scope = { stated: await one("#scope-stated"), outside: await d.texts("#scope-outside-list li"), reconciliation: await one("#reconciliation") };

      // A gap is given to a person. The review then names them, and the case says what keeps it closed.
      await d.pick("exception-gap", "UWD-0977");
      await d.pick("exception-owner", "Soren Halvorsen");
      await d.set("exception-protection", "Decisions that use this score are reviewed by a second underwriter");
      await d.set("exception-due", "2027-01-15");
      await d.record("exception-open", 'location.hash.includes("/exception/exc_") && document.getElementById("criteria-save")', "the exception case");
      await d.set("criteria-text", "The provider's release notes name the revision for every decision in the period");
      await d.set("criteria-due", "2027-02-15");
      await d.record("criteria-save", '(document.getElementById("criteria") || {}).textContent.includes("release notes")', "what keeps the case closed");
      out.case = { criteria: await one("#criteria"), opened: await one("#case-opened"), retest_form: await has("#retest-form") };
      await d.fresh(`#/exam/${exam}?as=compliance`, 'document.getElementById("sample-count")', "the review with the assigned gap");
      out.case.on_review = await rowWith("#sample", "UWD-0977");

      // What a person looked up behind a reference is kept as their word, and changes no state.
      await d.fresh(await hrefWith('#sample tbody a[href*="/decision/"]', "UWD-0412"), 'document.getElementById("lookup-record")', "a decision with the look-up form");
      out.lookup = { before: await one("#reconstruction") };
      await d.set("lookup-link", "human_review");
      await d.set("lookup-found", "A second underwriter reviewed the file and agreed with the decline");
      await d.set("lookup-kept", "Underwriting workbench");
      await d.set("lookup-reviewer", "R. Okonkwo");
      await d.set("lookup-outcome", "agreed");
      await d.set("lookup-dated", "2026-03-11");
      await d.record("lookup-record", 'document.getElementById("lookup-human_review")', "what was looked up");
      out.lookup.shown = await one("#lookup-human_review");
      out.lookup.after = await one("#reconstruction");

      // A hand-over is a record of what a person did. Nothing is sent.
      await d.fresh(`#/exam/${exam}?as=compliance`, 'document.getElementById("release-record")', "the review with the hand-over form");
      await d.set("release-recipient", "Examiner (synthetic)");
      await d.set("release-format", "pdf");
      await d.record("release-record", 'document.getElementById("release-list")', "the hand-over record");
      out.release = { on_review: await d.texts("#release-list li") };
      await d.fresh("#/releases?as=compliance", 'document.querySelector("#releases tbody tr")', "everything handed over");
      out.release.listed = await d.texts("#releases tbody tr");

      // Evidence of oversight: where it is kept, as entered. Evidence of testing: who owes it and by when.
      await d.fresh("#/assurance/evidence?as=compliance", 'document.getElementById("evidence-record")', "evidence of testing and oversight");
      out.assurance = { owed_before: await count("#owed tbody tr"), on_record_before: await count("#oversight .tag.plain") };
      await d.set("evidence-kind", "policy_approval");
      await d.set("evidence-reference", "Board minutes 2026-02, item 6");
      await d.set("evidence-dated", "2026-02-24");
      await d.record("evidence-record", 'Array.from(document.querySelectorAll("#oversight tbody tr")).some((r) => r.textContent.includes("Board minutes"))', "the recorded evidence");
      out.assurance.kept = await rowWith("#oversight", "Board minutes");
      await d.set("ask-kind", "annual_report");
      await d.pick("ask-owner", "Soren Halvorsen");
      await d.set("ask-due", "2027-01-20");
      await d.record("ask-record", 'Array.from(document.querySelectorAll("#owed tbody tr")).some((r) => r.textContent.includes("Soren Halvorsen"))', "who owes the evidence");
      out.assurance.asked = await rowWith("#owed", "Soren Halvorsen");
      out.assurance.owed_after = await count("#owed tbody tr");

      await d.fresh("#/providers?as=compliance", 'document.getElementById("provider-record")', "service providers");
      await d.set("provider-name", "credit-score-vendor");
      await d.set("provider-provides", "The outside credit score used in underwriting");
      await d.set("provider-notice", "Tells us of an incident within 72 hours (clause 14.2)");
      await d.record("provider-record", 'document.querySelector("#providers tbody tr")', "the provider record");
      out.provider = await rowWith("#providers", "credit-score-vendor");

      // The examiner package is assembled from what is on record, and says what is missing.
      await d.fresh("#/previews?as=compliance", 'document.getElementById("document-draw")', "report previews");
      out.subjects = await t.js('Array.from(document.getElementById("preview-subject").options).map((o) => o.textContent.trim())');
      out.documents = await t.js('Array.from(document.getElementById("document-kind").options).map((o) => o.textContent.trim())');
      await d.pick("document-kind", "Examiner package");
      await d.pick("document-reviewer", "Imani Castellanos");
      await d.record("document-draw", 'location.hash.includes("/report/rpt_") && document.getElementById("report-foot")', "the examiner package");
      out.package = { title: await one("#main h1"), state: await one("#report-state"), sections: await d.texts(".report-section h3"), tables: await count(".report-section table"),
        missing: await d.texts(".missing-list li"), foot: await one("#report-foot"), prepared: await one("#prepared-by"), csv: await count('.report-section button[id^="csv-"]') };
      await d.set("release-recipient", "Examiner (synthetic)");
      await d.set("release-format", "print");
      await d.record("release-record", 'document.getElementById("release-list")', "the package's hand-over record");
      out.package.handed = await d.texts("#release-list li");

      // An audit room: the auditor reads this review until a date, and is told so.
      await d.fresh("#/audit-rooms?as=compliance", 'document.getElementById("room-open")', "audit rooms");
      await d.pick("room-exam", "EX-31");
      await d.set("room-ends", "2027-01-31");
      await d.record("room-open", 'document.querySelector("#rooms tbody tr")', "the open audit room");
      out.room = { row: await rowWith("#rooms", "AR-001") };
      await d.fresh("#/assurance?as=auditor", 'document.getElementById("audit-room-note")', "Assurance as the auditor, in a room");
      out.room.note = await one("#audit-room-note");
      out.room.reviews = await d.texts('#compliance a[href*="/exam/"]');
      return d.finish();
    },

    // After the missing evidence arrived and the case was closed: the auditor's retest fails and reopens it, and a
    // closed room ends the auditor's reading.
    retest: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=auditor` });
      await t.until('document.getElementById("today-headline")', "Today as the auditor");
      await d.fresh("#/assurance?as=auditor", 'document.querySelector(\'#compliance a[href*="/exception/"]\')', "Assurance as the auditor");
      const exam = (await attr('#compliance a[href*="/exam/"]', "href")).match(/exm_[0-9a-f]{20}/)[0];
      const caseHref = await attr('#compliance a[href*="/exception/"]', "href");
      await d.fresh(caseHref.replace("as=auditor", "as=compliance"), 'document.getElementById("exception-state")', "the closed case as the compliance officer");
      out.officer = { state: await one("#exception-state"), retest_form: await has("#retest-form"), closed: await one("#case-closed") };
      await d.fresh(caseHref, 'document.getElementById("retest-record")', "the closed case as the auditor");
      out.before = { state: await one("#exception-state"), criteria: await one("#criteria") };
      await d.set("retest-result", "failed");
      await d.set("retest-note", "Two decisions in the period still carry no revision in the provider's notes");
      await d.record("retest-record", 'document.getElementById("reopened")', "the failed retest");
      out.after = { state: await one("#exception-state"), reopened: await one("#reopened"), retests: await d.texts("#retests li"), history: await d.texts("#case-history li"), retest_form: await has("#retest-form") };
      await d.fresh("#/audit-rooms?as=compliance", 'document.querySelector(\'#rooms button[id^="room-close-"]\')', "audit rooms, to close one");
      await t.js('(window.__before = document.querySelector("#main > *"), document.querySelector(\'#rooms button[id^="room-close-"]\').click(), true)');
      await t.until('document.querySelector("#main > *") !== window.__before && !document.querySelector(\'#rooms button[id^="room-close-"]\')', "the closed room");
      await d.scan();
      out.room = { row: await rowWith("#rooms", "AR-001") };
      await d.fresh(`#/exam/${exam}?as=auditor`, 'document.querySelector("#main h1")', "the review as the auditor, after the room closed");
      out.room.review_title = await one("#main h1");
      await d.fresh("#/audit-rooms?as=auditor", 'document.getElementById("my-room")', "the auditor's own room page");
      out.room.mine = await one("#my-room");
      return d.finish();
    },
  };
}
