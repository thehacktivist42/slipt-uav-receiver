`timescale 1 ns / 1 ps
// ============================================================================
// qam_slicer -- 16-QAM decisions (SPEC.md section 4, block 8), per axis:
//   z >= 0 : +3 if z >= T else +1
//   z <  0 : -3 if z < -T else -1
// Gray pair per axis: -3 -> 00, -1 -> 01, +1 -> 11, +3 -> 10
// nibble = {I pair, Q pair}. Levels a (I) and b (Q) go on to evm_acc.
// One clock of latency.
// ============================================================================
module qam_slicer
    import slipt_pkg::*;
(
    input  logic                  clk,
    input  logic                  rst_n,
    input  logic                  in_valid,
    input  logic signed [Z_W-1:0] z_re,
    input  logic signed [Z_W-1:0] z_im,
    input  logic [31:0]           t,
    input  logic [31:0]           p,
    output logic                  out_valid,
    output logic [3:0]            nibble,
    output logic signed [2:0]     lvl_i,
    output logic signed [2:0]     lvl_q,
    output logic signed [Z_W-1:0] out_re,
    output logic signed [Z_W-1:0] out_im,
    output logic [31:0]           out_p
);
    logic signed [Z_W:0] tp, tn;
    assign tp = $signed({{(Z_W-31){1'b0}}, t});      // +T, 38-bit signed
    assign tn = -tp;

    function automatic logic signed [2:0] level(input logic signed [Z_W-1:0] z,
                                                input logic signed [Z_W:0] tpos,
                                                input logic signed [Z_W:0] tneg);
        if (z >= 0) level = (z >= tpos) ? 3'sd3 : 3'sd1;
        else        level = (z <  tneg) ? -3'sd3 : -3'sd1;
    endfunction

    // Gray pair {b0, b1}: b0 = (level > 0), b1 = (|level| == 1)
    function automatic logic [1:0] gray(input logic signed [2:0] l);
        gray = {(l > 0), (l == 1 || l == -1)};
    endfunction

    logic signed [2:0] li, lq;
    assign li = level(z_re, tp, tn);
    assign lq = level(z_im, tp, tn);

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            out_valid <= 1'b0;
        end else begin
            out_valid <= in_valid;
            nibble    <= {gray(li), gray(lq)};
            lvl_i     <= li;
            lvl_q     <= lq;
            out_re    <= z_re;
            out_im    <= z_im;
            out_p     <= p;
        end
    end
endmodule
