`timescale 1 ns / 1 ps
// ============================================================================
// chan_est -- channel estimate from the training symbol (SPEC.md section 4,
// block 6). Started by `start` when the training symbol is in fft_reorder.
//   P1 : Hraw[k] = Y[k] with the sign flipped where train_signs = 1 (k = 1..31)
//   P2 : Hs = [1 2 1]/4 across subcarriers, ends (H1+H2)/2 and (H30+H31)/2,
//        rounding half up; m = max(|Re Hs|, |Im Hs|)   (4-stage pipeline)
//   SH : s = max(0, bitlen(m) - 15)
//   P3 : H18 = sat18(round(Hs >> s)), P = |H18|^2, T = (P * 41449 + 2^15) >> 16
//        (5-stage pipeline). The passes are pipelined so no path is longer
//        than one add, compare or multiply per clock (100 MHz on Artix-7 -1).
// Results stay in small arrays for the frame; the equaliser reads them with
// an asynchronous read port (rd_idx = subcarrier - 1). maxp gives evm_acc q.
// ============================================================================
module chan_est
    import slipt_pkg::*;
#(
    parameter SIGNS_FILE = "train_signs.mem"
)(
    input  logic                    clk,
    input  logic                    rst_n,
    input  logic                    start,
    // fft_reorder read port (1-clock latency)
    output logic                    y_rd_en,
    output logic [5:0]              y_rd_addr,
    input  logic signed [FFT_W-1:0] y_real,
    input  logic signed [FFT_W-1:0] y_imag,
    // results
    output logic                    busy,
    output logic                    done,          // one-clock pulse
    output logic                    ch_valid,      // an estimate is available
    output logic [2:0]              shift,
    output logic [31:0]             maxp,
    input  logic [4:0]              rd_idx,        // 0..30 = subcarrier 1..31
    output logic signed [EQ_W-1:0]  h18_re,
    output logic signed [EQ_W-1:0]  h18_im,
    output logic [31:0]             p_out,
    output logic [31:0]             t_out
);
    (* rom_style = "distributed" *) logic [0:0] signs [0:N_SC-1];
    initial $readmemh(SIGNS_FILE, signs);

    logic signed [FFT_W-1:0] hraw_re [0:N_SC-1];
    logic signed [FFT_W-1:0] hraw_im [0:N_SC-1];
    logic signed [FFT_W-1:0] hs_re   [0:N_SC-1];
    logic signed [FFT_W-1:0] hs_im   [0:N_SC-1];
    logic signed [EQ_W-1:0]  h_re    [0:N_SC-1];
    logic signed [EQ_W-1:0]  h_im    [0:N_SC-1];
    logic [31:0]             p_arr   [0:N_SC-1];
    logic [31:0]             t_arr   [0:N_SC-1];

    assign h18_re = h_re[rd_idx];
    assign h18_im = h_im[rd_idx];
    assign p_out  = p_arr[rd_idx];
    assign t_out  = t_arr[rd_idx];

    typedef enum logic [2:0] {S_IDLE, S_P1, S_P2, S_SH, S_P3, S_DONE} state_t;
    state_t state;
    logic [5:0] i;                       // pass counter

    // ---------------- pass 1: read and sign flip --------------------------
    logic       p1_v;                     // data of index p1_i arrives this clock
    logic [4:0] p1_i;
    assign y_rd_en   = (state == S_P1) && (i < N_SC);
    assign y_rd_addr = 6'(i + 6'd1);      // subcarrier i + 1

    // ---------------- pass 2: smoothing (4-stage pipeline) --------------------
    //   A2: read the three neighbours   B2: sum and shift (write Hs)
    //   C2: absolute values             D2: running maximum m
    logic [4:0]              j;
    assign j = i[4:0];
    logic                    a2_v, b2_v, c2_v, a2_end;
    logic [4:0]              a2_i, b2_i;
    logic signed [FFT_W-1:0] a2_x0r, a2_x1r, a2_x2r, a2_x0i, a2_x1i, a2_x2i;
    logic signed [FFT_W+1:0] sm_re, sm_im;      // 26-bit sums
    logic signed [FFT_W-1:0] b2_re, b2_im;      // smoothed values
    logic        [FFT_W-1:0] c2_ar, c2_ai;      // absolute values
    logic        [FFT_W-1:0] m;

    always_comb begin
        if (a2_end) begin                        // ends: (H1 + H2 + 1) >> 1
            sm_re = a2_x0r + a2_x1r + 1;
            sm_im = a2_x0i + a2_x1i + 1;
        end else begin                           // interior: (H[k-1] + 2H[k] + H[k+1] + 2) >> 2
            sm_re = a2_x0r + 2 * a2_x1r + a2_x2r + 2;
            sm_im = a2_x0i + 2 * a2_x1i + a2_x2i + 2;
        end
    end

    // ---------------- shift ------------------------------------------------
    logic [4:0] m_pos;
    logic       m_zero;
    lod #(.W(FFT_W)) u_lod_m (.x(m), .pos(m_pos), .zero(m_zero));

    // ---------------- pass 3: scale, |H|^2, threshold (5-stage pipeline) ----
    //   R3: read Hs   A3: round, shift, saturate (write H18)   B3: squares
    //   C3: P (write P)   D3: T = (P * 41449 + 2^15) >> 16 (write T)
    logic signed [FFT_W-1:0] r3_re, r3_im;
    logic signed [FFT_W:0]   q_re, q_im;     // after rounding and the shift
    logic signed [EQ_W-1:0]  a3_re, a3_im;
    logic [4:0]  r3_i, a3_i, b3_i, c3_i, d3_i;
    logic        r3_v, a3_v, b3_v, c3_v, d3_v;
    logic signed [2*EQ_W-1:0] b3_pr, b3_pi;  // squares
    logic [35:0] c3_p;                       // P (< 2^32 by construction)
    logic [52:0] d3_t;                       // P * 41449 + 2^15
    logic [FFT_W:0] rnd;

    assign rnd  = (shift == 0) ? '0 : ((FFT_W+1)'(1) << (shift - 1));
    assign q_re = ($signed({r3_re[FFT_W-1], r3_re}) + $signed(rnd)) >>> shift;
    assign q_im = ($signed({r3_im[FFT_W-1], r3_im}) + $signed(rnd)) >>> shift;

    localparam logic signed [FFT_W:0] SAT_MAX = (1 <<< (EQ_W - 1)) - 1;   //  131071
    localparam logic signed [FFT_W:0] SAT_MIN = -(1 <<< (EQ_W - 1));      // -131072

    function automatic logic signed [EQ_W-1:0] sat18(input logic signed [FFT_W:0] x);
        if (x > SAT_MAX)      sat18 = SAT_MAX[EQ_W-1:0];
        else if (x < SAT_MIN) sat18 = SAT_MIN[EQ_W-1:0];
        else                  sat18 = x[EQ_W-1:0];
    endfunction

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            state    <= S_IDLE;
            i        <= '0;
            busy     <= 1'b0;
            done     <= 1'b0;
            ch_valid <= 1'b0;
            shift    <= '0;
            maxp     <= '0;
            m        <= '0;
            p1_v     <= 1'b0;
            p1_i     <= '0;
            a2_v <= 1'b0; b2_v <= 1'b0; c2_v <= 1'b0;
            r3_v <= 1'b0; a3_v <= 1'b0; b3_v <= 1'b0; c3_v <= 1'b0; d3_v <= 1'b0;
        end else begin
            done <= 1'b0;

            // ---- pass 1 (1 clock behind the read) ----
            p1_v <= y_rd_en;
            p1_i <= i[4:0];
            if (p1_v) begin
                hraw_re[p1_i] <= signs[p1_i][0] ? -y_real : y_real;
                hraw_im[p1_i] <= signs[p1_i][0] ? -y_imag : y_imag;
            end

            // ---- pass 2 pipeline ----
            a2_v <= (state == S_P2) && (i < N_SC);
            a2_i <= j;
            if (j == 0) begin
                a2_end <= 1'b1;
                a2_x0r <= hraw_re[0];  a2_x1r <= hraw_re[1];  a2_x2r <= '0;
                a2_x0i <= hraw_im[0];  a2_x1i <= hraw_im[1];  a2_x2i <= '0;
            end else if (j == N_SC - 1) begin
                a2_end <= 1'b1;
                a2_x0r <= hraw_re[N_SC-2];  a2_x1r <= hraw_re[N_SC-1];  a2_x2r <= '0;
                a2_x0i <= hraw_im[N_SC-2];  a2_x1i <= hraw_im[N_SC-1];  a2_x2i <= '0;
            end else begin
                a2_end <= 1'b0;
                a2_x0r <= hraw_re[j-1];  a2_x1r <= hraw_re[j];  a2_x2r <= hraw_re[j+1];
                a2_x0i <= hraw_im[j-1];  a2_x1i <= hraw_im[j];  a2_x2i <= hraw_im[j+1];
            end
            b2_v  <= a2_v;
            b2_i  <= a2_i;
            b2_re <= a2_end ? FFT_W'(sm_re >>> 1) : FFT_W'(sm_re >>> 2);
            b2_im <= a2_end ? FFT_W'(sm_im >>> 1) : FFT_W'(sm_im >>> 2);
            if (b2_v) begin
                hs_re[b2_i] <= b2_re;
                hs_im[b2_i] <= b2_im;
            end
            c2_v  <= b2_v;
            c2_ar <= b2_re[FFT_W-1] ? FFT_W'(-b2_re) : b2_re;
            c2_ai <= b2_im[FFT_W-1] ? FFT_W'(-b2_im) : b2_im;
            if (c2_v) begin
                if (c2_ar >= c2_ai) begin
                    if (c2_ar > m) m <= c2_ar;
                end else begin
                    if (c2_ai > m) m <= c2_ai;
                end
            end

            // ---- pass 3 pipeline ----
            r3_v  <= (state == S_P3) && (i < N_SC);
            r3_i  <= j;
            r3_re <= hs_re[j];
            r3_im <= hs_im[j];
            a3_v  <= r3_v;
            a3_i  <= r3_i;
            a3_re <= sat18(q_re);
            a3_im <= sat18(q_im);
            if (a3_v) begin
                h_re[a3_i] <= a3_re;
                h_im[a3_i] <= a3_im;
            end
            b3_v  <= a3_v; b3_i <= a3_i;
            b3_pr <= a3_re * a3_re;
            b3_pi <= a3_im * a3_im;
            c3_v  <= b3_v; c3_i <= b3_i;
            c3_p  <= 36'(b3_pr) + 36'(b3_pi);
            if (c3_v) begin
                p_arr[c3_i] <= c3_p[31:0];
                if (c3_p[31:0] > maxp) maxp <= c3_p[31:0];
            end
            d3_v <= c3_v; d3_i <= c3_i;
            d3_t <= 53'(c3_p[31:0]) * 53'(SLICE_C) + 53'(32768);
            if (d3_v) t_arr[d3_i] <= 32'(d3_t >> 16);

            case (state)
                S_IDLE: if (start) begin
                    state    <= S_P1;
                    i        <= '0;
                    busy     <= 1'b1;
                    ch_valid <= 1'b0;
                end
                S_P1: begin
                    // issue 31 reads, then wait one clock for the last write
                    if (i == N_SC + 1) begin
                        state <= S_P2;
                        i     <= '0;
                        m     <= '0;
                    end else begin
                        i <= i + 6'd1;
                    end
                end
                S_P2: begin
                    // issue 31 indices, then drain the 4-stage pipeline
                    if (i == N_SC + 3) state <= S_SH;
                    else i <= i + 6'd1;
                end
                S_SH: begin
                    shift <= (m_zero || m_pos < 15) ? 3'd0 : 3'(m_pos - 5'd14);
                    maxp  <= '0;
                    i     <= '0;
                    state <= S_P3;
                end
                S_P3: begin
                    // issue 31 indices, then drain the 5-stage pipeline
                    if (i == N_SC + 5) state <= S_DONE;
                    else i <= i + 6'd1;
                end
                S_DONE: begin
                    ch_valid <= 1'b1;
                    done     <= 1'b1;
                    busy     <= 1'b0;
                    state    <= S_IDLE;
                end
                default: state <= S_IDLE;
            endcase
        end
    end
endmodule
