// DeputyGuard console: gap package "base".
//
// What every package shares on the server has two small writes of its own: the name a person gives for
// themselves, and the workspace's settings. Both are records kept on this computer and nothing else.

export const WRITES = [/^\/v1\/account\/name$/, /^\/v1\/settings$/];

// The glossary: each word the product uses in a sense of its own, once, with one meaning. Forty at the most, all of
// them here, so that a word is added only by taking another out.
const WORDS = [
  ["Accountable owner", "The person who answers for a system: what it is for, whether it is still needed and what happens to it."],
  ["Approval claimed", "A list or a source says that a system is approved, and no approval record is kept here."],
  ["Approved", "An approval record is kept here: who approved which version, on what date, until when and where the approval itself is kept. It grants no access."],
  ["Assessed against a rule set", "A named person recorded whether one rule set reaches one system. It is that person's decision and not a legal conclusion."],
  ["Case", "A piece of work with its own number, steps and history: taking a system out of service, a retirement, a disposal, an incident, an exception or a legal hold."],
  ["Check-back date", "The day a person looks again at something that was stopped or kept. Nothing happens by itself when it passes."],
  ["Condition", "Something that is true of a system now, such as Owner missing. It is worked out from current evidence, and the inventory can be filtered by it."],
  ["Confirmed", "Read from the system that governs it, or from a named file of that system with who brought it in. It is never used when nothing is known."],
  ["Could do, not seen doing", "A system has the access to do something, and no source shows it doing so."],
  ["Coverage", "What the imported lists and connected sources can see, and what they cannot. A count is only as complete as its coverage."],
  ["Deputy", "The person who stands in when the accountable owner is away or leaves."],
  ["Disposal list", "The exact copies, files and backups a disposal case covers. An approver clears that list and no other."],
  ["Entered by a person, not verified", "Somebody typed it. It is kept with their name and does not count as confirmed."],
  ["Examination", "A check of sampled decisions, with a scope, a population, a sample and a result. It is the organisation's own work, not a visit from a regulator."],
  ["Exception case", "The case opened when evidence for a sampled decision is missing: who has to supply it, by when, and what is done meanwhile."],
  ["Exit plan", "What has been agreed about how a system would be switched off: each connection, how to disconnect it and who confirms it is gone. Recording one stops nothing."],
  ["Found, not registered", "A source found it and nobody has added it to the inventory. It is counted beside systems and never as one."],
  ["Hold", "An instruction from counsel to keep something because of a dispute or inquiry. DeputyGuard records it and stops disposal inside this workspace. It preserves nothing itself and cannot stop deletion in another system."],
  ["Legal deadline", "A due time worked out from a fact a person recorded, under a rule set a named approver switched on. Nothing is submitted to anyone."],
  ["Member", "Somebody who has access to this workspace, in one role."],
  ["Not known", "No source says, or the source that would say is out of date."],
  ["Offboarding record", "The record of a person who is leaving: the systems they answer for, who takes each over, and the tasks with a name and a date. It changes no other system."],
  ["Out of service (quarantine)", "A system that people have stopped from running or reaching anything while a decision is made. It can be put back, and nothing is deleted."],
  ["Person", "Somebody named on a system or on the staff list. A person needs no access to this workspace."],
  ["Practice copy", "A disposable copy of a sample, where one person can play every role and record what the sample only shows. It is gone when DeputyGuard stops."],
  ["Proof of disposal", "A report from the system that governs an item, with that system's own reference, saying the item is gone. A person's word is recorded as their word, not as proof."],
  ["Registered", "In the inventory: somebody added it, or the systems list names it."],
  ["Report from a system", "What a system that governs something says about it, read from a connected source or brought in as a file. Only this can confirm a check."],
  ["Request", "Something one person asks another to decide, such as new access. Approving it grants nothing."],
  ["Retired", "Switched off for good. The record says whether a retirement case confirmed each connection removed, or only a list says so."],
  ["Review", "The accountable owner's periodic statement that a system's record is still right. One entered by somebody else says so and is not verified."],
  ["Risk tier", "Low, medium or high, worked out from five answers under an example scheme. It says which evidence is needed, who approves and how often the system is reviewed."],
  ["Rule set", "An example set of requirements for one kind of organisation. It is a synthetic example that no lawyer has checked. It is not legal advice."],
  ["Sample of decisions", "The decisions drawn from an examination's population to be checked. Every sample drawn is kept, and one is marked as the one relied on."],
  ["Saved view", "A set of filters, columns and order for the inventory, kept under a name. It keeps the question, not the rows."],
  ["Second check", "Another person's reading of a recorded decision and its basis. The person who decided never makes it."],
  ["Stage", "Where a system stands, in eight steps from Proposed to Disposed, each with what it rests on."],
  ["Stand-in", "A sign-in here, which stands for a person and proves nothing about who is at the keyboard. There is no password and no authentication."],
  ["System", "An automation, an agent or an AI tool that is registered. A retired system stays a system."],
  ["Triage", "Giving something a source found one outcome: registered, not AI, a duplicate or not allowed."],
];
const REFERENCES = [
  ["DG-1042", "An out-of-service case, numbered as it is opened."],
  ["C1, C2 …", "One check of an out-of-service case, in the order its plan lists them. R1, R2 … are the checks of a retirement case."],
  ["M1, M2 …", "One line of a disposal list."],
  ["M-0001", "A matter. Only counsel sees more than this number."],
  ["LR-4F2A9C", "A legal restriction on a system, as everybody but counsel sees it. It says that something is held and whom to ask, and nothing about why."],
  ["INC-0001", "An incident."],
  ["EXC-0001", "An exception case: evidence that is missing for a sampled decision."],
  ["RP-0001", "A report preview. A preview is never a filing."],
  ["A-1, UW-07, REG-01", "The organisation's own key for a system, exactly as its imported list or registry writes it."],
  ["D-017", "A computer, as the imported device list names it."],
  ["UWD-0412", "One decision, as the organisation's own decision system numbers it."],
];

export function install(kit) {
  const { h } = kit;
  // Words used here.
  kit.routes.push([/^\/words$/, async () => {
    const own = await kit.collect("kindwords", {});
    const filter = h("input", { type: "search", id: "words-filter", placeholder: "Find a word", autocomplete: "off" });
    const list = h("dl", { class: "words", id: "words-list" }, WORDS.map(([term, means]) => h("div", { class: "word" }, h("dt", {}, term), h("dd", {}, means))));
    filter.addEventListener("input", () => {
      const wanted = filter.value.trim().toLowerCase();
      for (const row of list.children) row.hidden = Boolean(wanted) && !row.textContent.toLowerCase().includes(wanted);
    });
    return h("div", {},
      kit.head("Words used here", "What each word means in DeputyGuard, and how to read the reference numbers.", null),
      h("section", { class: "card" }, kit.field("words-filter", "Find a word", filter), list),
      own.length ? h("section", { class: "card", id: "kind-words" }, h("h2", {}, "The same things, in this organisation's words"),
        kit.table([{ label: "Said here", cell: (w) => w.said }, { label: "Said elsewhere in DeputyGuard", cell: (w) => w.plain }], own, "")) : null,
      h("section", { class: "card", id: "references" }, h("h2", {}, "Reference numbers"),
        h("p", { class: "muted" }, "Examples. The letters say what kind of thing a number belongs to."),
        kit.table([{ label: "Looks like", cell: (r) => h("span", { class: "mono" }, r[0]) }, { label: "What it is", cell: (r) => r[1] }], REFERENCES, "")));
  }, "words", "words"]);

  // Settings: the zone times are shown in, with who chose it and when.
  kit.extend("sources.top", async ({ node }) => {
    const first = node.querySelector("#settings-sources");      // one card, on the first part only
    if (!first || first.hidden) return null;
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
