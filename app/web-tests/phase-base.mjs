// Browser phases of gap package "base": the glossary, a person's name at creation and the workspace's time zone.
// Run as "base:<phase>" by browser-check.mjs, which hands over its tools.

export function phases(t) {
  return {
    words: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=acct-tech` });
      await t.until('document.getElementById("today-headline")', "Today in the sample");
      await d.fresh("#/words?as=acct-tech", 'document.querySelectorAll("#words-list .word").length > 10', "the glossary");
      out.title = await t.js("document.title");
      out.terms = await d.texts("#words-list dt");
      out.references = await d.texts("#references tbody td:first-child");
      await t.js('(() => { const f = document.getElementById("words-filter"); f.value = "quarantine"; f.dispatchEvent(new Event("input")); return true; })()');
      out.filtered = await t.js('Array.from(document.querySelectorAll("#words-list .word")).filter((w) => !w.hidden).map((w) => w.querySelector("dt").textContent)');
      out.nav = await d.texts("#nav a");
      out.tabs = await d.texts("#section-tabs a");
      // A sample is read-only: it is told which zone its times are in and offered nothing to change.
      await d.fresh("#/sources?as=acct-tech", 'document.getElementById("time-zone")', "the times card of a sample");
      out.sample_zone = await t.js(t.textOf("#time-zone"));
      out.sample_zone_controls = await t.js('document.querySelectorAll("#time-zone select, #time-zone button").length');

      // A person makes a workspace and says what they are called. Their name is on what they record from then on.
      await d.fresh("#/?as=operator", 'document.getElementById("create-workspace")', "the start screen");
      out.name_help = await t.js(t.textOf("#your-name-help"));
      await d.set("new-workspace-name", "Harbor Line Architecture");
      await d.set("your-name", "Dana Whitfield");
      await t.js('(document.getElementById("create-workspace").click(), true)');
      await t.until('location.hash.startsWith("#/add")', "the lists screen after creating");
      await d.fresh("#/sources?as=operator", 'document.getElementById("zone-save")', "the times card of a local workspace");
      out.zone_before = await t.js(t.textOf("#time-zone"));
      await t.js('(document.getElementById("zone-pick").value = "Europe/London", true)');
      await d.record("zone-save", 'document.getElementById("time-zone").textContent.includes("London time")', "the saved time zone");
      out.zone_after = await t.js(t.textOf("#time-zone"));
      return d.finish();
    },
  };
}
