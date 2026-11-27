// ============================================================================
// symbol_buffer
// ----------------------------------------------------------------------------
// Purpose : 2 x 64 ping-pong buffer; sends each symbol to fft_top as a 64-clock burst aligned to the free-running sample_count.
// Spec    : docs/RTL_PLAN.md §4.2, SPEC.md §4 block 4
// Vectors : golden/vectors/: dp_<case>_fft (through the FFT)
// Status  : not written yet
// ============================================================================
