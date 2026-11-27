`timescale 1 ns / 1 ps
// ============================================================================
// ms_timer -- 1 ms windows of WINDOW samples, the first one starting at the
// first frame_start (frames are aligned, so each window holds 5 frames).
//   in_window  : the current sample belongs to a window (counts toward the sum)
//   window_end : the current sample is the last one of its window
// Both are combinational and qualified by sample_en.
// ============================================================================
module ms_timer
    import slipt_pkg::*;
(
    input  logic clk,
    input  logic rst_n,
    input  logic sample_en,
    input  logic frame_start,     // high with sample 0 of a frame
    output logic in_window,
    output logic window_end
);
    logic        armed;
    logic [14:0] cnt;             // index of the NEXT sample within the window

    // index of the current sample: 0 when it starts the first window
    logic [14:0] cur;
    assign cur        = armed ? cnt : 15'd0;
    assign in_window  = sample_en && (armed || frame_start);
    assign window_end = in_window && (cur == WINDOW - 1);

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            armed <= 1'b0;
            cnt   <= '0;
        end else if (in_window) begin
            armed <= 1'b1;
            cnt   <= (cur == WINDOW - 1) ? 15'd0 : cur + 15'd1;
        end
    end
endmodule
