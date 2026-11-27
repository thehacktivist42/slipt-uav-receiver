// ============================================================================
// tb_utils.svh -- shared testbench helpers (include inside a testbench module).
//   `CHECK(name, index, got, expected)  stops at the first mismatch
//   `PASS(name, count)                  prints the pass line
// Every bench reads golden vectors from VEC_DIR (a parameter of the bench,
// ending in '/'), so the run directory does not matter. Its default comes
// from vec_dir.svh, which sim/run_icarus.sh and vivado/create_project.tcl
// write with the absolute path of golden/vectors/ (the file is not in git).
// Include this file before the testbench module.
// ============================================================================
`ifndef TB_UTILS_SVH
`define TB_UTILS_SVH

`include "vec_dir.svh"
`ifndef VEC_DIR_PATH
`define VEC_DIR_PATH "golden/vectors/"
`endif

`define CHECK(NAME, IDX, GOT, EXP) \
    if ((GOT) !== (EXP)) begin \
        $display("FAIL %s[%0d]: got %h, expected %h (time %0t)", NAME, IDX, GOT, EXP, $time); \
        $fatal(1, "mismatch"); \
    end

`define PASS(NAME, N) \
    $display("PASS %s: %0d values, zero mismatches", NAME, N);

`endif
