// DeputyGuard console: gap package "cases".
//
// Out-of-service, retirement and disposal cases, access requests, and what records a system leaves.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [];

export function install(kit) {
}
