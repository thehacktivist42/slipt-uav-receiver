`timescale 1 ns / 1 ps
`include "tb_utils.svh"
// ============================================================================
// tb_fft64 -- fft_top (fft-fpga, unchanged) at WIDTH=64, IN_WIDTH=24,
// TWIDDLE_WIDTH=16 on one golden case, sent as a 64-clock burst with idle
// gaps before and after (the counter keeps running, as in symbol_buffer).
// CASE = impulse | tone | fullscale | dcmax | random.
// Vectors: fft_<CASE>_in.hex (64 x 16 bit), fft_<CASE>_out_bitrev.hex
// ({re, im}, 2 x 24 bit, in the bit-reversed order fft_top produces).
// fft_top reads twiddles_real.hex / twiddles_imag.hex from the run directory.
// ============================================================================
module tb_fft64;
    import slipt_pkg::*;
    parameter VEC_DIR = `VEC_DIR_PATH;
    parameter CASE    = "random";

    logic clk = 1'b0, rst_n = 1'b0;
    always #5 clk = ~clk;

    logic [PD_W-1:0]      vin  [0:N_FFT-1];
    logic [2*FFT_W-1:0]   vout [0:N_FFT-1];
    logic signed [FFT_W-1:0] in_real, out_real, out_imag;
    logic [5:0] cnt, out_count;
    logic in_valid, out_valid;
    int k, n_out;

    fft_top #(.WIDTH(N_FFT), .IN_WIDTH(FFT_W), .TWIDDLE_WIDTH(TW_W)) dut (
        .clk(clk), .rst_n(rst_n), .in_real(in_real), .in_imag('0), .sample_count(cnt),
        .in_valid(in_valid), .out_real(out_real), .out_imag(out_imag),
        .out_sample_count(out_count), .out_valid(out_valid));

    always_ff @(posedge clk) cnt <= rst_n ? cnt + 6'd1 : 6'd0;

    initial begin
        $readmemh({VEC_DIR, "fft_", CASE, "_in.hex"}, vin);
        $readmemh({VEC_DIR, "fft_", CASE, "_out_bitrev.hex"}, vout);
        in_valid = 0; in_real = 0; n_out = 0;
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        repeat (150) @(posedge clk);
        while (cnt != 6'd63) @(posedge clk);       // the burst starts when cnt = 0
        for (k = 0; k < N_FFT; k++) begin
            @(negedge clk);
            in_valid = 1'b1;
            in_real  = $signed(vin[k]);             // sign-extended to 24 bits
        end
        @(negedge clk); in_valid = 0; in_real = 0;
        repeat (400) @(posedge clk);
        if (n_out != N_FFT) $fatal(1, "expected 64 outputs, got %0d", n_out);
        `PASS({"fft64 ", CASE}, n_out)
        $finish;
    end

    always @(posedge clk) if (out_valid) begin
        `CHECK("fft {re,im}", n_out, {out_real, out_imag}, vout[n_out])
        `CHECK("fft out_sample_count", n_out, out_count, 6'(n_out))
        n_out <= n_out + 1;
    end
endmodule
