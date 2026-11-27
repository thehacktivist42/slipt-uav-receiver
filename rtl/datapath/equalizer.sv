`timescale 1 ns / 1 ps
// ============================================================================
// equalizer -- one data symbol, subcarriers 1..31 (SPEC.md section 4, block 7):
//   Y18 = sat18(round(Y >> s));  Z = Y18 * conj(H18)
//   Zr = Yr*Hr + Yi*Hi,  Zi = Yi*Hr - Yr*Hi  (37-bit)
// Started by `start` when a data symbol is in fft_reorder. Pipeline: read (1),
// scale + fetch H (A), products (B), sums (C). T and P travel with Z for the
// slicer and evm_acc.
// ============================================================================
module equalizer
    import slipt_pkg::*;
(
    input  logic                    clk,
    input  logic                    rst_n,
    input  logic                    start,
    // fft_reorder read port
    output logic                    y_rd_en,
    output logic [5:0]              y_rd_addr,
    input  logic signed [FFT_W-1:0] y_real,
    input  logic signed [FFT_W-1:0] y_imag,
    // chan_est read port (asynchronous)
    input  logic [2:0]              shift,
    output logic [4:0]              h_idx,
    input  logic signed [EQ_W-1:0]  h18_re,
    input  logic signed [EQ_W-1:0]  h18_im,
    input  logic [31:0]             p_in,
    input  logic [31:0]             t_in,
    // output, one subcarrier per clock
    output logic                    busy,
    output logic                    z_valid,
    output logic signed [Z_W-1:0]   z_re,
    output logic signed [Z_W-1:0]   z_im,
    output logic [31:0]             z_t,
    output logic [31:0]             z_p
);
    localparam logic signed [FFT_W:0] SAT_MAX = (1 <<< (EQ_W - 1)) - 1;
    localparam logic signed [FFT_W:0] SAT_MIN = -(1 <<< (EQ_W - 1));

    function automatic logic signed [EQ_W-1:0] sat18(input logic signed [FFT_W:0] x);
        if (x > SAT_MAX)      sat18 = SAT_MAX[EQ_W-1:0];
        else if (x < SAT_MIN) sat18 = SAT_MIN[EQ_W-1:0];
        else                  sat18 = x[EQ_W-1:0];
    endfunction

    logic [5:0] i;                         // 0..30 issue, then drain
    logic       r_v;                       // read data valid this clock
    logic [4:0] r_i;

    assign y_rd_en   = busy && (i < N_SC);
    assign y_rd_addr = 6'(i + 6'd1);
    assign h_idx     = r_i;                // H for the data arriving now

    // stage A: scale Y (round half up, arithmetic shift, saturate)
    logic [FFT_W:0]          rnd;
    logic signed [FFT_W:0]   yr_s, yi_s;
    assign rnd  = (shift == 0) ? '0 : ((FFT_W+1)'(1) << (shift - 1));
    assign yr_s = ($signed({y_real[FFT_W-1], y_real}) + $signed(rnd)) >>> shift;
    assign yi_s = ($signed({y_imag[FFT_W-1], y_imag}) + $signed(rnd)) >>> shift;

    logic signed [EQ_W-1:0]   a_yr, a_yi, a_hr, a_hi;
    logic [31:0]              a_t, a_p, b_t, b_p;
    logic                     a_v, b_v;
    logic signed [2*EQ_W-1:0] b_m1, b_m2, b_m3, b_m4;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            busy <= 1'b0;
            i    <= '0;
            r_v  <= 1'b0;
            r_i  <= '0;
            a_v  <= 1'b0;
            b_v  <= 1'b0;
            z_valid <= 1'b0;
        end else begin
            // control
            if (start) begin
                busy <= 1'b1;
                i    <= '0;
            end else if (busy) begin
                if (i == N_SC + 3) busy <= 1'b0;
                i <= i + 6'd1;
            end
            r_v <= y_rd_en;
            r_i <= i[4:0];

            // stage A
            a_v  <= r_v;
            a_yr <= sat18(yr_s);
            a_yi <= sat18(yi_s);
            a_hr <= h18_re;
            a_hi <= h18_im;
            a_t  <= t_in;
            a_p  <= p_in;

            // stage B: four 18 x 18 products
            b_v  <= a_v;
            b_m1 <= a_yr * a_hr;
            b_m2 <= a_yi * a_hi;
            b_m3 <= a_yi * a_hr;
            b_m4 <= a_yr * a_hi;
            b_t  <= a_t;
            b_p  <= a_p;

            // stage C
            z_valid <= b_v;
            z_re    <= Z_W'(b_m1) + Z_W'(b_m2);
            z_im    <= Z_W'(b_m3) - Z_W'(b_m4);
            z_t     <= b_t;
            z_p     <= b_p;
        end
    end
endmodule
