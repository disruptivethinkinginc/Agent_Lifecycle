// DeputyGuard console: gap package "compliance".
//
// Reviews, samples, evidence gaps and what is handed to an examiner.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [
  /^\/v1\/exams\/exm_[0-9a-f]{20}\/sample-previews$/, /^\/v1\/exams\/exm_[0-9a-f]{20}\/working-samples$/,
  /^\/v1\/exams\/exm_[0-9a-f]{20}\/relied-sample$/, /^\/v1\/exams\/exm_[0-9a-f]{20}\/scope$/,
  /^\/v1\/exceptions\/exc_[0-9a-f]{20}\/criteria$/, /^\/v1\/exceptions\/exc_[0-9a-f]{20}\/retests$/,
  /^\/v1\/decisions\/dcn_[0-9a-f]{20}\/lookups$/, /^\/v1\/assurance-evidence$/, /^\/v1\/assurance-evidence\/requests$/,
  /^\/v1\/providers$/, /^\/v1\/releases$/, /^\/v1\/audit-rooms$/, /^\/v1\/audit-rooms\/arm_[0-9a-f]{20}\/closure$/,
];

export function install(kit) {
}
