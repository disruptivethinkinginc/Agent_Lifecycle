// DeputyGuard console: gap package "cases".
//
// Out-of-service, retirement and disposal cases, access requests, and what records a system leaves.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/assignments$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/tasks\/all$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/reports$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/rechecks\/collection$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/hold-questions$/,
  /^\/v1\/hold-questions\/hqn_[0-9a-f]{20}\/answer$/,
  /^\/v1\/findings\/fnd_[0-9a-f]{20}\/refusal$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/deployment-cases$/,
  /^\/v1\/operation-rules$/,
  /^\/v1\/operation-rules\/opr_[0-9a-f]{20}\/withdrawal$/,
  /^\/v1\/access-requests\/req_[0-9a-f]{20}\/put-in-place$/,
  /^\/v1\/access-requests\/req_[0-9a-f]{20}\/renewal$/,
];

export function install(kit) {
}
