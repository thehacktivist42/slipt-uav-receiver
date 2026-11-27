`timescale 1 ns / 1 ps
// ============================================================================
// sample_enable -- one-clock pulse every CLK_PER_SAMPLE clocks (20 MS/s at
// 100 MHz). In hardware this would be the ADC data-ready strobe.
// ============================================================================
module sample_enable
    import slipt_pkg::*;
(
    input  logic clk,
    input  logic rst_n,
    output logic sample_en
);
    logic [2:0] cnt;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            cnt       <= '0;
            sample_en <= 1'b0;
        end else begin
            cnt       <= (cnt == CLK_PER_SAMPLE - 1) ? 3'd0 : cnt + 3'd1;
            sample_en <= (cnt == CLK_PER_SAMPLE - 1);
        end
    end
endmodule
