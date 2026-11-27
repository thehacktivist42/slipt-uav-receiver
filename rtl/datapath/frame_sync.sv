`timescale 1 ns / 1 ps
// ============================================================================
// frame_sync -- cyclic-prefix removal and symbol labels (aligned frames).
// frame_start is high together with sample 0 of a frame. Samples before the
// first frame_start are ignored. All outputs are registered (1 clock).
//   wr_en/wr_addr/wr_data : the 64 useful samples of each symbol (CP dropped)
//   sym_done              : the 80th sample of a symbol has been written
//   sym_n                 : symbol number in the frame (0 = preamble,
//                           1 = training, 2..49 = data), valid with wr_en/sym_done
//   frame_done            : sym_done of symbol 49
// ============================================================================
module frame_sync
    import slipt_pkg::*;
(
    input  logic                   clk,
    input  logic                   rst_n,
    input  logic                   sample_en,
    input  logic                   frame_start,
    input  logic signed [PD_W-1:0] pd_sample,
    output logic                   wr_en,
    output logic [5:0]             wr_addr,
    output logic signed [PD_W-1:0] wr_data,
    output logic                   sym_done,
    output logic [5:0]             sym_n,
    output logic                   frame_done
);
    logic       synced;
    logic [6:0] s_r;            // index of the next sample within its symbol
    logic [5:0] n_r;            // index of the next symbol within its frame
    logic [6:0] cur_s;
    logic [5:0] cur_n;
    logic       active;

    assign active = sample_en && (synced || frame_start);
    assign cur_s  = frame_start ? 7'd0 : s_r;
    assign cur_n  = frame_start ? 6'd0 : n_r;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            synced     <= 1'b0;
            s_r        <= '0;
            n_r        <= '0;
            wr_en      <= 1'b0;
            wr_addr    <= '0;
            wr_data    <= '0;
            sym_done   <= 1'b0;
            sym_n      <= '0;
            frame_done <= 1'b0;
        end else begin
            wr_en      <= 1'b0;
            sym_done   <= 1'b0;
            frame_done <= 1'b0;
            if (active) begin
                synced <= 1'b1;
                if (cur_s == N_SYM - 1) begin
                    s_r <= '0;
                    n_r <= (cur_n == SYMS_PER_FRAME - 1) ? 6'd0 : cur_n + 6'd1;
                end else begin
                    s_r <= cur_s + 7'd1;
                    n_r <= cur_n;
                end
                wr_en      <= (cur_s >= N_CP);
                wr_addr    <= 6'(cur_s - N_CP);
                wr_data    <= pd_sample;
                sym_done   <= (cur_s == N_SYM - 1);
                sym_n      <= cur_n;
                frame_done <= (cur_s == N_SYM - 1) && (cur_n == SYMS_PER_FRAME - 1);
            end
        end
    end
endmodule
