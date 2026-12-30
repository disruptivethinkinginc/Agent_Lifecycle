// Browser phases of gap package "industry". Run as: node browser-check.mjs <base> <chrome> industry:<phase>
//
// samples   the seeded samples: the first screen offers one for each kind of organisation, and each shows what
//           is its own (an adviser's words, a clinic's recorded risk assessment, a utility's boundary).
// kind      a local operator's own workspace: the question is asked with nothing chosen, the answer is kept, a
//           zone is stated as left out, and a compliance officer records a risk assessment.

export function phases(t) {
  const { base, js, until, textOf, send, driver } = t;
  const one = (selector) => js(textOf(selector));
  const has = (selector) => js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const api = (path, who) => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);

  return {
    samples: async () => {
      const out = { dead_controls: [] };
      const d = driver(out);
      await send("Page.navigate", { url: `${base}/` });
      await until('document.getElementById("kind-samples") && document.getElementById("start-sample")', "the start screen with a sample for each kind");
      out.start = { kinds: await d.texts("#kind-samples .kind-sample h4"), links: await js('Array.from(document.querySelectorAll("#kind-samples .kind-as a")).map((a) => a.getAttribute("href"))'),
        view_as: await d.texts("#start-sample .view-as a") };
      await d.scan();

      await d.fresh("#/today?as=studio-it", 'document.getElementById("org-kind")', "the studio's Today");
      out.studio = { line: await one("#org-kind"), workspace: await one("#workspace-name"), asked: await has("#org-kind-ask") };

      await d.fresh("#/today?as=adv-cco", 'document.getElementById("org-kind")', "the adviser's Today");
      out.adviser = { line: await one("#org-kind") };
      await d.fresh("#/reports?as=adv-cco", 'document.getElementById("kind-note-reports")', "the adviser's Reports");
      out.adviser.reports = await one("#kind-note-reports");
      await d.fresh("#/deadlines?as=adv-cco", 'document.getElementById("kind-note-deadlines")', "the adviser's deadlines");
      out.adviser.deadlines = await one("#kind-note-deadlines");

      const incident = (await api("/v1/incidents", "clinic-privacy")).incidents[0].id;
      await d.fresh(`#/incident/${incident}?as=clinic-privacy`, 'document.getElementById("assessment")', "the clinic's incident with its risk assessment");
      out.clinic = { factors: await d.texts("#assessment-factors tbody tr td:first-child"), says: await one("#assessment > p"),
        recorded: await one("#assessment .recorded-line"), form: await has("#assess-form button:not([aria-disabled])"), note: await one("#kind-note-incident"),
        disclosures: (await d.texts("#assessment h3")).includes("Disclosures to account for") };

      const scope = await api("/v1/boundary", "util-sec");
      const inside = Object.keys(scope.assets)[0];
      // What the workspace covers is shown once in Inventory, on its Coverage page.
      await d.fresh("#/inventory/coverage?as=util-sec", 'document.getElementById("boundary")', "the utility's inventory with what the workspace covers");
      out.utility = { states: await d.texts("#boundary table .tag"), says: await d.texts("#boundary .boundary-says li") };
      await d.fresh(`#/asset/${inside}?as=util-sec`, 'document.getElementById("asset-boundary")', "a system inside the operational-technology boundary");
      out.utility.system = await one("#asset-boundary");

      // Reports says it in one line, with the way to the table.
      await d.fresh("#/reports?as=ins-cco", 'document.getElementById("boundary")', "the insurer's Reports with its lines of business");
      out.insurer_line = { says: await one("#boundary"), tables: await js('document.querySelectorAll("#boundary table").length'), href: await js('document.querySelector("#boundary a").getAttribute("href")') };
      await d.fresh("#/inventory/coverage?as=ins-cco", 'document.getElementById("boundary")', "the insurer's Coverage page with its lines of business");
      out.insurer = { parts: await d.texts("#boundary table tbody tr td:first-child"), claims: (await d.texts("#boundary .boundary-says li")).find((s) => s.startsWith("Claims")) || null,
        buttons: await d.texts("#boundary button:not([aria-disabled])") };
      return d.finish();
    },

    kind: async () => {
      const out = { dead_controls: [] };
      const d = driver(out);
      await send("Page.navigate", { url: `${base}/#/today?as=operator` });
      await until('document.getElementById("org-kind-ask")', "Today asking what kind of organisation this is");
      out.asked = { kinds: await d.texts("#org-kind-ask .kind-choice strong"), chosen: await js('document.querySelectorAll("#org-kind-ask input:checked").length'),
        line: await has("#org-kind") };
      await d.scan();
      // Saving with nothing chosen records nothing and says why.
      await d.press("org-kind-save");
      await until('/choose one/.test(document.querySelector("#org-kind-ask [role=status]").textContent)', "the refusal to save no answer");
      out.asked.unanswered = await one("#org-kind-ask [role=status]");
      await js('(document.getElementById("org-kind-today-healthcare").click(), true)');
      await d.record("org-kind-save", 'document.getElementById("org-kind") && !document.getElementById("org-kind-ask")', "Today after the answer");
      out.answered = { line: await one("#org-kind"), sample: await js('(document.getElementById("org-sample") || { getAttribute: () => null }).getAttribute("href")') };

      // Settings: the answer is shown with who gave it, and a zone is stated as left out by choice.
      await d.fresh("#/sources?as=operator", 'document.getElementById("boundary-edit") && document.getElementById("org-kind-settings")', "Settings");
      out.settings = { kind: await one("#org-kind-settings p"), picked: await js('document.getElementById("org-kind-pick").value') };
      await d.set("boundary-kind", "zone");
      await d.set("boundary-label", "Imaging network");
      await d.set("boundary-state", "out_by_choice");
      await d.set("boundary-note", "Left to the imaging vendor");
      await d.record("boundary-save", 'document.getElementById("boundary-stated")', "the stated zone");
      out.stated_line = await one("#boundary-stated");
      await d.fresh("#/inventory/coverage?as=operator", 'document.querySelector("#boundary table")', "the stated zone on Coverage");
      out.stated = await d.texts("#boundary table tbody tr");
      await d.fresh("#/sources?as=operator", 'document.getElementById("boundary-edit")', "Settings again");

      // A compliance officer records the four factors on the incident that was opened for this test.
      const incident = (await api("/v1/incidents", "compliance")).incidents[0].id;
      await d.fresh(`#/incident/${incident}?as=compliance`, 'document.getElementById("assess-form")', "the incident with the assessment form");
      out.before = { empty: await one("#assessment .empty"), questions: await d.texts("#assess-form .factor-row .field:first-child label") };
      for (const factor of ["information", "recipient", "acquired", "mitigation"]) await d.set(`factor-${factor}`, `Found about ${factor} (synthetic)`);
      await d.set("weight-information", "higher");
      await d.set("assess-reading", "not_low");
      await d.set("assess-kept", "Case file PF-7 (synthetic)");
      await d.set("disclosure-to", "A vendor (synthetic)");
      await d.set("disclosure-on", "2026-12-20");
      await d.set("disclosure-purpose", "Routing");
      await d.set("disclosure-people", "12");
      await d.record("assess-save", 'document.getElementById("assessment-reading")', "the recorded assessment");
      out.after = { reading: await one("#assessment-reading"), recorded: await one("#assessment .recorded-line"),
        disclosures: await d.texts("#assessment-disclosures tbody td") };

      // The operator corrects the answer in Settings, and Add then points at sample files that look like a studio.
      await d.fresh("#/sources?as=operator", 'document.getElementById("org-kind-change")', "Settings, to correct the kind");
      await d.set("org-kind-pick", "small_business");
      await d.record("org-kind-change", '/small business/i.test(document.querySelector("#org-kind-settings p").textContent)', "the corrected kind");
      out.corrected = await one("#org-kind-settings p");
      await d.fresh("#/add?as=operator", 'document.getElementById("kind-files")', "Add with the studio's sample files");
      out.files = await one("#kind-files");
      return d.finish();
    },
  };
}
