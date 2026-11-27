`timescale 1 ns / 1 ps
`include "tb_utils.svh"
// ============================================================================
// tb_controller -- controller_top on one golden case, one decision per window.
// CASE = "step" (N 90), "dip" (70), "ramp" (480) or "flight" (40000).
// Inputs ctrl_<CASE>_acc.hex, _pv.hex; every stage output is checked:
// _psum, _L, _d, _k_raw, _b_code, _sigma_code, _rho_code, _rho_upd.
// Windows are fed every 16 clocks instead of every 100 000 (the controller
// only acts on acc_valid). Also reports the decision latency in clocks.
// ============================================================================
module tb_controller;
    import slipt_pkg::*;
    parameter VEC_DIR = `VEC_DIR_PATH;
    parameter CASE    = "step";
    parameter int N   = 90;

    logic clk = 1'b0, rst_n = 1'b0;
    always #5 clk = ~clk;

    logic [ACC_W-1:0]  v_acc  [0:N-1];
    logic [PV_W-1:0]   v_pv   [0:N-1];
    logic [PSUM_W-1:0] v_psum [0:N-1];
    logic [L_W-1:0]    v_L    [0:N-1];
    logic [D_W-1:0]    v_d    [0:N-1];
    logic [K_W-1:0]    v_k    [0:N-1];
    logic [15:0]       v_b [0:N-1], v_s [0:N-1], v_r [0:N-1];
    logic [0:0]        v_u    [0:N-1];

    logic                    acc_valid, cmd_valid, rho_upd;
    logic signed [ACC_W-1:0] acc;
    logic        [PV_W-1:0]  pv;
    logic [15:0]             b_code, sigma_code, rho_code;
    logic [PSUM_W-1:0]       psum;
    logic                    psum_valid, L_valid, zero, k_valid;
    logic [L_W-1:0]          L;
    logic signed [D_W-1:0]   d;
    logic signed [K_W-1:0]   k_raw, k_rho;
    logic [3:0]              k_tx;
    int t, np, nl, nk, nc, lat, t_start;

    controller_top #(
        .LUT_FILE({VEC_DIR, "lut.mem"}), .EDGES_FILE({VEC_DIR, "edges.mem"}),
        .LOGTAB_FILE({VEC_DIR, "logtab.mem"})
    ) dut (
        .clk(clk), .rst_n(rst_n), .acc_valid(acc_valid), .acc(acc), .pv(pv),
        .b_code(b_code), .sigma_code(sigma_code), .rho_code(rho_code),
        .cmd_valid(cmd_valid), .rho_upd(rho_upd),
        .dbg_psum(psum), .dbg_psum_valid(psum_valid), .dbg_L(L), .dbg_zero(zero),
        .dbg_L_valid(L_valid), .dbg_d(d), .dbg_k_raw(k_raw), .dbg_k_valid(k_valid),
        .dbg_k_tx(k_tx), .dbg_k_rho(k_rho));

    initial begin
        $readmemh({VEC_DIR, "ctrl_", CASE, "_acc.hex"},        v_acc);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_pv.hex"},         v_pv);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_psum.hex"},       v_psum);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_L.hex"},          v_L);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_d.hex"},          v_d);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_k_raw.hex"},      v_k);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_b_code.hex"},     v_b);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_sigma_code.hex"}, v_s);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_rho_code.hex"},   v_r);
        $readmemh({VEC_DIR, "ctrl_", CASE, "_rho_upd.hex"},    v_u);
        acc_valid = 0; acc = 0; pv = 0;
        np = 0; nl = 0; nk = 0; nc = 0; lat = 0;
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        repeat (2) @(posedge clk);
        for (t = 0; t < N; t++) begin
            @(negedge clk);
            acc = v_acc[t]; pv = v_pv[t]; acc_valid = 1'b1;
            t_start = $time;
            @(negedge clk);
            acc_valid = 1'b0;
            repeat (14) @(negedge clk);
        end
        repeat (10) @(posedge clk);
        if (nc != N) $fatal(1, "expected %0d commands, got %0d", N, nc);
        $display("decision latency: %0d clocks from acc_valid to cmd_valid", lat);
        `PASS({"controller ", CASE}, N)
        $finish;
    end

    always @(posedge clk) begin
        if (psum_valid) begin `CHECK("psum", np, psum, v_psum[np]) np <= np + 1; end
        if (L_valid)    begin `CHECK("L", nl, L, v_L[nl]) nl <= nl + 1; end
        if (k_valid) begin
            `CHECK("k_raw", nk, k_raw, $signed(v_k[nk]))
            `CHECK("d", nk, d, $signed(v_d[nk]))
            nk <= nk + 1;
        end
        if (cmd_valid) begin
            `CHECK("b_code", nc, b_code, v_b[nc])
            `CHECK("sigma_code", nc, sigma_code, v_s[nc])
            `CHECK("rho_code", nc, rho_code, v_r[nc])
            `CHECK("rho_upd", nc, rho_upd, v_u[nc][0])
            lat <= ($time - t_start) / 10;
            nc <= nc + 1;
        end
    end
endmodule
