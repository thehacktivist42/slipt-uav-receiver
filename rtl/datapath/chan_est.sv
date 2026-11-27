`timescale 1 ns / 1 ps
// ============================================================================
// chan_est -- channel estimate from the training symbol (SPEC.md section 4,
// block 6). Started by `start` when the training symbol is in fft_reorder.
//   P1 : Hraw[k] = Y[k] with the sign flipped where train_signs = 1 (k = 1..31)
//   P2 : Hs = [1 2 1]/4 across subcarriers, ends (H1+H2)/2 and (H30+H31)/2,
//        rounding half up; m = max(|Re Hs|, |Im Hs|)
//   SH : s = max(0, bitlen(m) - 15)
//   P3 : H18 = sat18(round(Hs >> s)), P = |H18|^2, T = (P * 41449 + 2^15) >> 16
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

    // ---------------- pass 2: smoothing --------------------------------------
    logic [4:0]              j;
    logic signed [FFT_W+1:0] sm_re, sm_im;     // 26-bit sums
    logic signed [FFT_W-1:0] s_re, s_im;
    logic        [FFT_W-1:0] a_re, a_im;       // absolute values
    logic        [FFT_W-1:0] m;
    assign j = i[4:0];
    always_comb begin
        if (j == 0) begin
            sm_re = hraw_re[0] + hraw_re[1] + 1;
            sm_im = hraw_im[0] + hraw_im[1] + 1;
            s_re  = FFT_W'(sm_re >>> 1);
            s_im  = FFT_W'(sm_im >>> 1);
        end else if (j == N_SC - 1) begin
            sm_re = hraw_re[N_SC-2] + hraw_re[N_SC-1] + 1;
            sm_im = hraw_im[N_SC-2] + hraw_im[N_SC-1] + 1;
            s_re  = FFT_W'(sm_re >>> 1);
            s_im  = FFT_W'(sm_im >>> 1);
        end else begin
            sm_re = hraw_re[j-1] + 2 * hraw_re[j] + hraw_re[j+1] + 2;
            sm_im = hraw_im[j-1] + 2 * hraw_im[j] + hraw_im[j+1] + 2;
            s_re  = FFT_W'(sm_re >>> 2);
            s_im  = FFT_W'(sm_im >>> 2);
        end
        a_re = s_re[FFT_W-1] ? FFT_W'(-s_re) : s_re;
        a_im = s_im[FFT_W-1] ? FFT_W'(-s_im) : s_im;
    end

    // ---------------- shift ------------------------------------------------
    logic [4:0] m_pos;
    logic       m_zero;
    lod #(.W(FFT_W)) u_lod_m (.x(m), .pos(m_pos), .zero(m_zero));

    // ---------------- pass 3: scale, |H|^2, threshold (4-stage pipeline) ----
    logic signed [FFT_W:0]   r_re, r_im;     // Hs + rounding constant, 25 bits
    logic signed [FFT_W:0]   q_re, q_im;     // after the shift
    logic signed [EQ_W-1:0]  a3_re, a3_im;   // stage A registers
    logic [4:0]  a3_i, b3_i, c3_i, d3_i;
    logic        a3_v, b3_v, c3_v, d3_v;
    logic signed [2*EQ_W-1:0] b3_pr, b3_pi;  // stage B: squares
    logic [35:0] c3_p;                       // stage C: P (< 2^32 by construction)
    logic [52:0] d3_t;                       // stage D: P * 41449
    logic [FFT_W:0] rnd;

    assign rnd = (shift == 0) ? '0 : ((FFT_W+1)'(1) << (shift - 1));
    assign r_re = $signed({hs_re[j][FFT_W-1], hs_re[j]}) + $signed(rnd);
    assign r_im = $signed({hs_im[j][FFT_W-1], hs_im[j]}) + $signed(rnd);
    assign q_re = r_re >>> shift;
    assign q_im = r_im >>> shift;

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
            a3_v <= 1'b0; b3_v <= 1'b0; c3_v <= 1'b0; d3_v <= 1'b0;
        end else begin
            done <= 1'b0;

            // pass-1 data path (1 clock behind the read)
            p1_v <= y_rd_en;
            p1_i <= i[4:0];
            if (p1_v) begin
                hraw_re[p1_i] <= signs[p1_i][0] ? -y_real : y_real;
                hraw_im[p1_i] <= signs[p1_i][0] ? -y_imag : y_imag;
            end

            // pass-3 pipeline
            a3_v <= (state == S_P3) && (i < N_SC);
            a3_i <= j;
            a3_re <= sat18(q_re);
            a3_im <= sat18(q_im);
            if (a3_v) begin
                h_re[a3_i] <= a3_re;
                h_im[a3_i] <= a3_im;
            end
            b3_v <= a3_v; b3_i <= a3_i;
            b3_pr <= a3_re * a3_re;
            b3_pi <= a3_im * a3_im;
            c3_v <= b3_v; c3_i <= b3_i;
            c3_p <= 36'(b3_pr) + 36'(b3_pi);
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
                    hs_re[j] <= s_re;
                    hs_im[j] <= s_im;
                    if (a_re > m || a_im > m) m <= (a_re > a_im) ? a_re : a_im;
                    if (j == N_SC - 1) state <= S_SH;
                    else i <= i + 6'd1;
                end
                S_SH: begin
                    shift <= (m_zero || m_pos < 15) ? 3'd0 : 3'(m_pos - 5'd14);
                    maxp  <= '0;
                    i     <= '0;
                    state <= S_P3;
                end
                S_P3: begin
                    // issue 31 indices, then drain the 4-stage pipeline
                    if (i == N_SC + 4) state <= S_DONE;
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
