// DeputyGuard console: gap package "base".
//
// What every package shares on the server has two small writes of its own: the name a person gives for
// themselves, and the workspace's settings. Both are records kept on this computer and nothing else.

export const WRITES = [/^\/v1\/account\/name$/, /^\/v1\/settings$/];

// Words used here: every term the product uses that a first-time reader stopped on, in one place. A package
// adds its own terms through kit.contribute("glossary", () => [{ term, means }]).
const WORDS = [
  ["System", "One AI tool, automation or agent that the workspace keeps a record of. Imported lists may call it a system."],
  ["Record", "The page that holds everything known about one system: what it is, who answers for it, what it can reach, what has been decided and what stands behind each statement."],
  ["First import", "The first time a list was brought in. Later imports are compared with it, so \"new since the first import\" means it was not on that first list."],
  ["Owner", "The person who answers for a system: what it is for, whether it is still needed and what happens to it."],
  ["Connection", "Something a system is tied to: the account it runs as, a folder it reads, a place it sends to, whatever starts it."],
  ["Exit plan", "What has been agreed about how a system would be switched off: each connection, how to disconnect it and who confirms it is gone."],
  ["Out of service (quarantine)", "A system that has been stopped from running or reaching anything while a decision is made. It can be put back. Nothing is deleted."],
  ["Retired", "A system that has been switched off for good, with each connection confirmed removed by the system that governs it."],
  ["Disposal case", "The record of getting rid of what a retired system left behind, such as copies and backups. DeputyGuard disposes of nothing itself: it records what was asked for and what each holder reports."],
  ["Disposal list", "The exact list of leftovers a disposal case covers. A reviewer clears that list and no other."],
  ["Report from a system", "What a system that governs something says about it, brought in as a file or read from a connected source. Only this can confirm a check."],
  ["Proof of disposal", "What the holder of a copy reports once it is gone. A person's word is recorded as their word, not as proof."],
  ["Accepted as evidence", "A report counts toward a check only when it comes from the system that governs that check. One from anywhere else is kept and marked \"not accepted: wrong source\"."],
  ["Confirmed", "Read from the system that governs it, or from a named file of that system with who brought it in. It is never used when nothing is known."],
  ["Entered by a person, not verified", "Somebody typed it. It is kept with their name and does not count as confirmed."],
  ["Not known", "No source says, or the source that would say is out of date."],
  ["Could do, not seen doing", "A system has the access to do something, and no source shows it doing so."],
  ["Coverage", "What the imported lists and connected sources can see, and what they cannot. A count is only as complete as its coverage."],
  ["Sources out of date", "A list or connected source that has not been refreshed within the time the workspace expects. What it last said is shown as last known."],
  ["Hold", "An instruction from counsel to keep something because of a dispute or inquiry. DeputyGuard records it and stops disposal inside this workspace. It preserves nothing itself and cannot stop deletion in another system."],
  ["Matter", "The dispute or inquiry a hold belongs to. Only counsel sees its title."],
  ["Review", "A piece of compliance work with a scope, a population, a sample and a result. It is the organisation's own review, not a visit from a regulator."],
  ["Sample", "The items drawn from a review's population to be checked. Every sample drawn is kept, and one is marked as the one relied on."],
  ["Sample label", "The short text a random sample is drawn from. Anyone with the same label and the same population can draw the same sample again."],
  ["Evidence gap", "Something a review expected to find on record and did not."],
  ["Rule set", "An example set of requirements for one kind of organisation. It is a synthetic example that no lawyer has reviewed. It is not legal advice."],
  ["Deadline", "A date worked out from a fact somebody recorded and an example rule. It is shown with how it was worked out, and nothing is submitted to anyone."],
  ["Notice", "A message DeputyGuard would raise for a role. Every route is simulated in this build: nothing is sent."],
  ["Stand-in", "The sign-ins of this build. Choosing one is not signing in: there is no password and no authentication."],
  ["Simulation", "This build runs on this computer, on sample data or on files you import. It changes nothing in any other system."],
];
const REFERENCES = [
  ["DG-1042", "An out-of-service case, numbered as it is opened."],
  ["C1, C2 …", "One check of an out-of-service case, in the order its plan lists them. R1, R2 … are the checks of a retirement case."],
  ["M1, M2 …", "One line of a disposal list."],
  ["M-0001", "A matter. Only counsel sees more than this number."],
  ["LR-4F2A9C", "A legal restriction on a system, as everybody but counsel sees it. It says that something is held and whom to ask, and nothing about why."],
  ["INC-0001", "An incident."],
  ["EXC-0001", "An evidence gap that was opened as an exception: accepted for a time, or to be closed."],
  ["RP-0001", "A report preview. A preview is never a filing."],
  ["A-1, UW-07, REG-01", "The organisation's own key for a system, exactly as its imported list or registry writes it."],
  ["D-017", "A computer, as the imported device list names it."],
  ["UWD-0412", "One decision, as the organisation's own decision system numbers it."],
];

export function install(kit) {
  const { h } = kit;
  // Words used here.
  kit.routes.push([/^\/words$/, async () => {
    const added = await kit.collect("glossary", {});
    const seen = new Set(WORDS.map(([term]) => term.toLowerCase()));
    const terms = [...WORDS.map(([term, means]) => ({ term, means })), ...added.filter((w) => w && w.term && w.means && !seen.has(String(w.term).toLowerCase()))]
      .sort((a, b) => a.term.localeCompare(b.term));
    const filter = h("input", { type: "search", id: "words-filter", placeholder: "Find a word", autocomplete: "off" });
    const list = h("dl", { class: "words", id: "words-list" }, terms.map((w) => h("div", { class: "word" }, h("dt", {}, w.term), h("dd", {}, w.means))));
    filter.addEventListener("input", () => {
      const wanted = filter.value.trim().toLowerCase();
      for (const row of list.children) row.hidden = Boolean(wanted) && !row.textContent.toLowerCase().includes(wanted);
    });
    return h("div", {},
      kit.head("Words used here", "What each word means in DeputyGuard, and how to read the reference numbers.", null),
      h("section", { class: "card" }, kit.field("words-filter", "Find a word", filter), list),
      h("section", { class: "card", id: "references" }, h("h2", {}, "Reference numbers"),
        h("p", { class: "muted" }, "Examples. The letters say what kind of thing a number belongs to."),
        kit.table([{ label: "Looks like", cell: (r) => h("span", { class: "mono" }, r[0]) }, { label: "What it is", cell: (r) => r[1] }], REFERENCES, "")));
  }, "words", "words"]);

  // Settings: the zone times are shown in, with who chose it and when.
  kit.extend("sources.top", async () => {
    const page = await kit.settings();
    const zone = page.settings.time_zone;
    const zones = Intl.supportedValuesOf ? Intl.supportedValuesOf("timeZone") : [];
    const pick = h("select", { id: "zone-pick" }, h("option", { value: "" }, "Choose a time zone"),
      ["UTC", ...zones.filter((name) => name !== "UTC")].map((name) => h("option", { value: name, selected: name === zone }, name.replace(/_/g, " "))));
    return h("section", { class: "card", id: "time-zone" },
      h("h2", {}, "Times"),
      h("p", {}, zone ? `Times are shown in ${kit.zoneWords(zone)}. ` : page.shown_in ? `Times are shown in ${kit.zoneWords(page.shown_in)}, where this sample's organisation is. ` : `No time zone is chosen for this workspace, so times are shown in this computer's zone (${kit.zoneWords(kit.zoneOf())}). `,
        "Every time is stored in UTC whatever is chosen here."),
      page.recorded.time_zone ? h("p", { class: "muted small" }, kit.recordedLine(page.recorded.time_zone, "Chosen")) : null,
      page.can_change ? h("div", { class: "row" }, kit.field("zone-pick", "Time zone", pick),
        kit.recorder("zone-save", "Save time zone", false, () => ({ time_zone: pick.value }), "/v1/settings")) : null);
  });
}
