`timescale 1 ns / 1 ps
`include "tb_utils.svh"
// ============================================================================
// tb_log2_unit -- log2_unit (with lod) on 414 values.
// Vectors: log_in.hex (40 bit), log_out.hex ({zero, L[21:0]}, 23 bit), logtab.mem.
// ============================================================================
module tb_log2_unit;
    import slipt_pkg::*;
    parameter VEC_DIR = `VEC_DIR_PATH;
    parameter int N = 414;

    logic clk = 1'b0, rst_n = 1'b0;
    always #5 clk = ~clk;

    logic [PSUM_W-1:0] vin  [0:N-1];
    logic [L_W:0]      vout [0:N-1];
    logic              in_valid, out_valid, zero;
    logic [PSUM_W-1:0] psum;
    logic [L_W-1:0]    L;
    int i, n_out;

    log2_unit #(.LOGTAB_FILE({VEC_DIR, "logtab.mem"})) dut (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .psum(psum),
        .L(L), .zero(zero), .out_valid(out_valid));

    initial begin
        $readmemh({VEC_DIR, "log_in.hex"}, vin);
        $readmemh({VEC_DIR, "log_out.hex"}, vout);
        in_valid = 0; psum = 0; n_out = 0;
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        for (i = 0; i < N; i++) begin
            @(negedge clk);
            in_valid = 1'b1;
            psum     = vin[i];
        end
        @(negedge clk); in_valid = 0;
        repeat (4) @(posedge clk);
        if (n_out != N) $fatal(1, "expected %0d outputs, got %0d", N, n_out);
        `PASS("log2_unit", n_out)
        $finish;
    end

    always @(posedge clk) if (out_valid) begin
        `CHECK("log2 {zero,L}", n_out, {zero, L}, vout[n_out])
        n_out <= n_out + 1;
    end
endmodule
