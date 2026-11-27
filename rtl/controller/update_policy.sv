// ============================================================================
// update_policy
// ----------------------------------------------------------------------------
// Purpose : rho down at once, up only after HOLD_MS = 30 windows in a row (to the running minimum); (b, sigma) follow k_raw.
// Spec    : docs/RTL_PLAN.md §3.6, SPEC.md §3 update policy
// Vectors : golden/vectors/: ctrl_<case>_b_code, _sigma_code, _rho_code, _rho_upd
// Status  : not written yet
// ============================================================================
