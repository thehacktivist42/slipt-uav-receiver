`timescale 1 ns / 1 ps
`include "tb_utils.svh"
// ============================================================================
// tb_dc_accumulator -- 3 windows of 20 000 PD samples -> 3 sums.
// Vectors: dcacc_in.hex (60 000 x 16 bit), dcacc_out.hex (3 x 31 bit).
// ============================================================================
module tb_dc_accumulator;
    import slipt_pkg::*;
    parameter VEC_DIR = `VEC_DIR_PATH;

    localparam int NS = 3 * WINDOW;
    logic clk = 1'b0, rst_n = 1'b0;
    always #5 clk = ~clk;

    logic [PD_W-1:0]  vin  [0:NS-1];
    logic [ACC_W-1:0] vout [0:2];
    logic                    sample_en, window_end, acc_valid;
    logic signed [PD_W-1:0]  pd_sample;
    logic signed [ACC_W-1:0] acc;
    int n_in, n_out;

    dc_accumulator dut (.clk(clk), .rst_n(rst_n), .sample_en(sample_en), .window_end(window_end),
                        .pd_sample(pd_sample), .acc(acc), .acc_valid(acc_valid));

    initial begin
        $readmemh({VEC_DIR, "dcacc_in.hex"}, vin);
        $readmemh({VEC_DIR, "dcacc_out.hex"}, vout);
        sample_en = 0; window_end = 0; pd_sample = 0; n_out = 0;
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        for (n_in = 0; n_in < NS; n_in++) begin
            @(negedge clk);
            sample_en  = 1'b1;                      // one sample per clock is fine here
            pd_sample  = vin[n_in];
            window_end = ((n_in % WINDOW) == WINDOW - 1);
        end
        @(negedge clk); sample_en = 0; window_end = 0;
        repeat (5) @(posedge clk);
        if (n_out != 3) $fatal(1, "expected 3 sums, got %0d", n_out);
        `PASS("dc_accumulator", n_out)
        $finish;
    end

    always @(posedge clk) if (acc_valid) begin
        `CHECK("acc", n_out, acc, $signed(vout[n_out]))
        n_out <= n_out + 1;
    end
endmodule
