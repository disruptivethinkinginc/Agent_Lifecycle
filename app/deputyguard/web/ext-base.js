// DeputyGuard console: gap package "base".
//
// What every package shares on the server has two small writes of its own: the name a person gives for
// themselves, and the workspace's settings. Both are records kept on this computer and nothing else.

export const WRITES = [/^\/v1\/account\/name$/, /^\/v1\/settings$/];

export function install(kit) {
  const { h } = kit;
  // Settings: the zone times are shown in, with who chose it and when.
  kit.extend("sources.top", async () => {
    const page = await kit.settings();
    const zone = page.settings.time_zone;
    const zones = Intl.supportedValuesOf ? Intl.supportedValuesOf("timeZone") : [];
    const pick = h("select", { id: "zone-pick" }, h("option", { value: "" }, "Choose a time zone"),
      ["UTC", ...zones.filter((name) => name !== "UTC")].map((name) => h("option", { value: name, selected: name === zone }, name.replace(/_/g, " "))));
    return h("section", { class: "card", id: "time-zone" },
      h("h2", {}, "Times"),
      h("p", {}, zone ? `Times are shown in ${kit.zoneWords(zone)}. ` : `No time zone is chosen for this workspace, so times are shown in this computer's zone (${kit.zoneWords(kit.zoneOf())}). `,
        "Every time is stored in UTC whatever is chosen here."),
      page.recorded.time_zone ? h("p", { class: "muted small" }, kit.recordedLine(page.recorded.time_zone, "Chosen")) : null,
      page.can_change ? h("div", { class: "row" }, kit.field("zone-pick", "Time zone", pick),
        kit.recorder("zone-save", "Save time zone", false, () => ({ time_zone: pick.value }), "/v1/settings")) : null);
  });
}
