`timescale 1 ns / 1 ps
// ============================================================================
// log2_unit -- L = floor(log2 P_sum) in Q6.16 (22 bits).
//   e = position of the leading one, m = the next 5 bits,
//   L = {e, LOGTAB[m]} with LOGTAB[m] = floor(log2(1 + m/32) * 2^16) < 2^16.
// zero = 1 (and L = 0) when P_sum = 0. Two clocks of latency
// (leading-one detector, then normalising shift and table).
// ============================================================================
module log2_unit
    import slipt_pkg::*;
#(
    parameter LOGTAB_FILE = "logtab.mem"
)(
    input  logic                clk,
    input  logic                rst_n,
    input  logic                in_valid,
    input  logic [PSUM_W-1:0]   psum,
    output logic [L_W-1:0]      L,
    output logic                zero,
    output logic                out_valid
);
    (* rom_style = "distributed" *) logic [15:0] logtab [0:31];
    initial $readmemh(LOGTAB_FILE, logtab);

    logic [5:0]        e;
    logic              z;
    logic [PSUM_W-1:0] norm;
    logic [4:0]        m;

    lod #(.W(PSUM_W)) u_lod (.x(psum), .pos(e), .zero(z));

    logic [PSUM_W-1:0] psum_r;
    logic [5:0]        e_r;
    logic              z_r, v1;

    assign norm = psum_r << (6'd39 - e_r);        // leading one moved to bit 39
    assign m    = norm[38:34];

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            psum_r    <= '0;
            e_r       <= '0;
            z_r       <= 1'b0;
            v1        <= 1'b0;
            L         <= '0;
            zero      <= 1'b0;
            out_valid <= 1'b0;
        end else begin
            v1 <= in_valid;
            if (in_valid) begin
                psum_r <= psum;
                e_r    <= e;
                z_r    <= z;
            end
            out_valid <= v1;
            if (v1) begin
                zero <= z_r;
                L    <= z_r ? '0 : {e_r, logtab[m]};
            end
        end
    end
endmodule
