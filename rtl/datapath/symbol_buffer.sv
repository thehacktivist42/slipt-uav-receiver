`timescale 1 ns / 1 ps
// ============================================================================
// symbol_buffer -- 2 x 64 ping-pong buffer between the 20 MS/s samples and the
// FFT. Each symbol is sent to fft_top as one burst on 64 consecutive clocks,
// starting when the free-running counter cnt6 (fft_top's sample_count) is 0.
// cnt6 never stops: the SDF stages need it to flush their second halves.
// Uses memory_bank (fft-fpga, unchanged): registered read, 1 clock latency,
// so address a is read while cnt6 = a - 1 and arrives while cnt6 = a.
// ============================================================================
module symbol_buffer
    import slipt_pkg::*;
(
    input  logic                    clk,
    input  logic                    rst_n,
    // from frame_sync
    input  logic                    wr_en,
    input  logic [5:0]              wr_addr,
    input  logic signed [PD_W-1:0]  wr_data,
    input  logic                    sym_done,
    input  logic [5:0]              sym_n,
    // to fft_top
    output logic [5:0]              cnt6,
    output logic signed [FFT_W-1:0] fft_in_real,
    output logic                    fft_in_valid,
    // symbol number of the burst in flight (held until the next burst)
    output logic [5:0]              burst_n
);
    typedef enum logic {S_IDLE, S_BURST} state_t;
    state_t state;

    logic        wbank, rbank, pending;
    logic [5:0]  pend_n;
    logic        re;
    logic [6:0]  raddr;
    logic signed [PD_W-1:0] rd_real, rd_imag;

    // read address 0 while cnt6 = 63 (end of IDLE), then cnt6 + 1 during the burst
    assign re    = ((state == S_IDLE) && pending && (cnt6 == 6'd63)) ||
                   ((state == S_BURST) && (cnt6 != 6'd63));
    assign raddr = {rbank, 6'(cnt6 + 6'd1)};

    memory_bank #(.IN_WIDTH(PD_W), .BANK_DEPTH(128)) u_mem (
        .clk(clk),
        .in_real(wr_data), .in_imag('0),
        .we(wr_en), .waddr({wbank, wr_addr}),
        .re(re), .raddr(raddr),
        .out_real(rd_real), .out_imag(rd_imag));

    assign fft_in_valid = (state == S_BURST);
    assign fft_in_real  = fft_in_valid ? FFT_W'(rd_real) : '0;   // sign-extended

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            cnt6    <= '0;
            state   <= S_IDLE;
            wbank   <= 1'b0;
            rbank   <= 1'b0;
            pending <= 1'b0;
            pend_n  <= '0;
            burst_n <= '0;
        end else begin
            cnt6 <= cnt6 + 6'd1;
            if (sym_done) begin
                pending <= 1'b1;
                rbank   <= wbank;
                pend_n  <= sym_n;
                wbank   <= ~wbank;
            end
            case (state)
                S_IDLE:
                    if (pending && cnt6 == 6'd63) begin
                        state   <= S_BURST;
                        pending <= sym_done;          // normally 0
                        burst_n <= pend_n;
                    end
                S_BURST:
                    if (cnt6 == 6'd63) state <= S_IDLE;
            endcase
        end
    end
endmodule
