`timescale 1 ns / 1 ps
// ============================================================================
// dc_accumulator -- sum of the WINDOW photodiode samples of each 1 ms window.
//   sample_en  : a new pd_sample is present (qualify with ms_timer.in_window)
//   window_end : this sample is the last of the window
// acc (31-bit signed) and acc_valid appear one clock after the last sample.
// ============================================================================
module dc_accumulator
    import slipt_pkg::*;
(
    input  logic                     clk,
    input  logic                     rst_n,
    input  logic                     sample_en,
    input  logic                     window_end,
    input  logic signed [PD_W-1:0]   pd_sample,
    output logic signed [ACC_W-1:0]  acc,
    output logic                     acc_valid
);
    logic signed [ACC_W-1:0] acc_r;
    logic signed [ACC_W-1:0] acc_next;

    // sign extension happens because both operands are signed
    assign acc_next = acc_r + pd_sample;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            acc_r     <= '0;
            acc       <= '0;
            acc_valid <= 1'b0;
        end else begin
            acc_valid <= 1'b0;
            if (sample_en) begin
                if (window_end) begin
                    acc       <= acc_next;      // includes the last sample
                    acc_valid <= 1'b1;
                    acc_r     <= '0;
                end else begin
                    acc_r     <= acc_next;
                end
            end
        end
    end
endmodule
