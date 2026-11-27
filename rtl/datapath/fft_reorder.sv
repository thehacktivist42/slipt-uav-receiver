`timescale 1 ns / 1 ps
// ============================================================================
// fft_reorder -- bit-reversed FFT output -> natural order (replaces the
// free-running read side of fft-fpga's output_formatter, which stays unused
// and unchanged). Writes bin bitrev(out_sample_count) on every fft out_valid;
// after the 64th value, ready pulses with the burst's symbol number.
// Random-access read port: data appear 1 clock after rd_en/rd_addr.
// One bank is enough: a symbol is consumed within ~100 clocks and the next
// FFT output arrives 400 clocks after the previous one.
// ============================================================================
module fft_reorder
    import slipt_pkg::*;
(
    input  logic                    clk,
    input  logic                    rst_n,
    input  logic                    in_valid,
    input  logic signed [FFT_W-1:0] in_real,
    input  logic signed [FFT_W-1:0] in_imag,
    input  logic [5:0]              in_count,     // fft_top out_sample_count
    input  logic [5:0]              in_n,         // symbol number of this burst
    output logic                    ready,
    output logic [5:0]              ready_n,
    input  logic                    rd_en,
    input  logic [5:0]              rd_addr,
    output logic signed [FFT_W-1:0] rd_real,
    output logic signed [FFT_W-1:0] rd_imag
);
    logic signed [FFT_W-1:0] mem_re [0:N_FFT-1];
    logic signed [FFT_W-1:0] mem_im [0:N_FFT-1];
    logic [5:0] waddr;

    // bit reversal is only wiring
    genvar b;
    generate
        for (b = 0; b < 6; b++) begin : g_rev
            assign waddr[b] = in_count[5 - b];
        end
    endgenerate

    always_ff @(posedge clk) begin
        if (in_valid) begin
            mem_re[waddr] <= in_real;
            mem_im[waddr] <= in_imag;
        end
        if (rd_en) begin
            rd_real <= mem_re[rd_addr];
            rd_imag <= mem_im[rd_addr];
        end
    end

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            ready   <= 1'b0;
            ready_n <= '0;
        end else begin
            ready <= in_valid && (in_count == 6'd63);
            if (in_valid && in_count == 6'd63) ready_n <= in_n;
        end
    end
endmodule
