`timescale 1 ns / 1 ps
// ============================================================================
// evm_acc -- per-frame signal and error energy for the SNR estimate
// (SPEC.md section 4, block 11). Per decision and axis:
//   Zhat = (P * a * 20724 + 2^15) >>> 16,  e = Z - Zhat
//   SS += round(Zhat >> q)^2,  ES += round(e >> q)^2      (64-bit, wrapping)
// q = max(0, bitlen(max P) - 20) is loaded once per frame (load_q).
// After DEC_PER_FRAME decisions, {q, SS, ES} is output and the sums clear.
// ============================================================================
module evm_acc
    import slipt_pkg::*;
(
    input  logic                  clk,
    input  logic                  rst_n,
    input  logic                  load_q,        // pulse when chan_est finishes
    input  logic [31:0]           maxp,
    input  logic                  in_valid,
    input  logic signed [Z_W-1:0] z_re,
    input  logic signed [Z_W-1:0] z_im,
    input  logic signed [2:0]     lvl_i,
    input  logic signed [2:0]     lvl_q,
    input  logic [31:0]           p,
    output logic                  out_valid,
    output logic [4:0]            q_out,
    output logic [63:0]           ss_out,
    output logic [63:0]           es_out
);
    // ---------------- q for the frame --------------------------------------
    logic [4:0] mp_pos;
    logic       mp_zero;
    logic [4:0] q;
    lod #(.W(32)) u_lod (.x(maxp), .pos(mp_pos), .zero(mp_zero));

    // ---------------- per-decision pipeline ---------------------------------
    // A: P*a (|a| = 1 or 3), 35-bit signed
    function automatic logic signed [34:0] times_a(input logic [31:0] pv, input logic signed [2:0] a);
        logic signed [34:0] p1;
        p1 = $signed({3'b000, pv});
        case (a)
            3'sd3:   times_a = p1 + (p1 <<< 1);
            3'sd1:   times_a = p1;
            -3'sd1:  times_a = -p1;
            default: times_a = -(p1 + (p1 <<< 1));
        endcase
    endfunction

    logic                  a_v, b_v, b2_v, c_v, d_v, e_v, f_v;
    logic signed [34:0]    a_pr, a_pi;
    logic signed [Z_W-1:0] a_zr, a_zi, b_zr, b_zi;
    logic signed [50:0]    b_mr, b_mi;            // P*a*20724
    logic signed [50:0]    b2_mr, b2_mi;          // extra register (DSP output pipeline)
    logic signed [Z_W-1:0] b2_zr, b2_zi;
    logic signed [Z_W:0]   c_hr, c_hi, c_er, c_ei; // Zhat and e
    logic signed [Z_W:0]   d_hr, d_hi, d_er, d_ei; // after the q shift
    logic [63:0]           ss, es;
    logic [10:0]           ndec;
    // 38 x 38 squares (76-bit), registered twice so Vivado can use the DSP
    // pipeline registers; the sums are kept modulo 2^64, as in the golden model
    logic signed [2*Z_W+1:0] e_hr, e_hi, e_er, e_ei, f_hr, f_hi, f_er, f_ei;
    logic [63:0]             sq_s, sq_e;
    assign sq_s = f_hr[63:0] + f_hi[63:0];
    assign sq_e = f_er[63:0] + f_ei[63:0];

    function automatic logic signed [Z_W:0] rshift(input logic signed [Z_W:0] x, input logic [4:0] s);
        logic signed [Z_W+1:0] r;
        if (s == 0) rshift = x;
        else begin
            r = $signed({x[Z_W], x}) + $signed((Z_W+2)'(1) << (s - 1));
            rshift = (Z_W+1)'(r >>> s);
        end
    endfunction

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            q <= '0;
            a_v <= 1'b0; b_v <= 1'b0; b2_v <= 1'b0; c_v <= 1'b0; d_v <= 1'b0;
            e_v <= 1'b0; f_v <= 1'b0;
            ss <= '0; es <= '0; ndec <= '0;
            out_valid <= 1'b0;
            q_out <= '0; ss_out <= '0; es_out <= '0;
        end else begin
            if (load_q) q <= (mp_zero || mp_pos < 20) ? 5'd0 : 5'(mp_pos - 5'd19);

            a_v  <= in_valid;
            a_pr <= times_a(p, lvl_i);
            a_pi <= times_a(p, lvl_q);
            a_zr <= z_re;
            a_zi <= z_im;

            b_v  <= a_v;
            b_mr <= a_pr * $signed(16'(CA));
            b_mi <= a_pi * $signed(16'(CA));
            b_zr <= a_zr;
            b_zi <= a_zi;

            b2_v  <= b_v;
            b2_mr <= b_mr;
            b2_mi <= b_mi;
            b2_zr <= b_zr;
            b2_zi <= b_zi;

            c_v  <= b2_v;
            c_hr <= (Z_W+1)'((b2_mr + 51'sd32768) >>> 16);
            c_hi <= (Z_W+1)'((b2_mi + 51'sd32768) >>> 16);
            c_er <= $signed({b2_zr[Z_W-1], b2_zr}) - (Z_W+1)'((b2_mr + 51'sd32768) >>> 16);
            c_ei <= $signed({b2_zi[Z_W-1], b2_zi}) - (Z_W+1)'((b2_mi + 51'sd32768) >>> 16);

            d_v  <= c_v;
            d_hr <= rshift(c_hr, q);
            d_hi <= rshift(c_hi, q);
            d_er <= rshift(c_er, q);
            d_ei <= rshift(c_ei, q);

            e_v  <= d_v;
            e_hr <= d_hr * d_hr;
            e_hi <= d_hi * d_hi;
            e_er <= d_er * d_er;
            e_ei <= d_ei * d_ei;
            f_v  <= e_v;
            f_hr <= e_hr;  f_hi <= e_hi;  f_er <= e_er;  f_ei <= e_ei;

            out_valid <= 1'b0;
            if (f_v) begin
                if (ndec == DEC_PER_FRAME - 1) begin
                    ss_out    <= ss + sq_s;
                    es_out    <= es + sq_e;
                    q_out     <= q;
                    out_valid <= 1'b1;
                    ss <= '0; es <= '0; ndec <= '0;
                end else begin
                    ss   <= ss + sq_s;
                    es   <= es + sq_e;
                    ndec <= ndec + 11'd1;
                end
            end
        end
    end
endmodule
