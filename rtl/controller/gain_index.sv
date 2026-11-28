`timescale 1 ns / 1 ps
// ============================================================================
// gain_index -- d = L - O[k_tx] (log2 of the channel gain, Q7.16) and
// k_raw = (number of bin edges <= d) - 1; -1 means outage. A zero P_sum
// forces k_raw = -1 and d = 0. Two clocks of latency (subtract, then
// compare and count).
// ============================================================================
module gain_index
    import slipt_pkg::*;
(
    input  logic                         clk,
    input  logic                         rst_n,
    input  logic                         in_valid,
    input  logic        [L_W-1:0]        L,
    input  logic                         zero,
    input  logic signed [D_W-1:0]        O,
    input  logic        [N_ENTRIES*D_W-1:0] edges,
    output logic signed [D_W-1:0]        d,
    output logic signed [K_W-1:0]        k_raw,
    output logic                         out_valid
);
    logic signed [D_W-1:0] d_c;
    logic        [K_W-1:0] n_ge;               // 0 .. 16 edges passed
    logic        [K_W:0]   k_c;                // n_ge - 1 in 6 bits (16 -> 15, 0 -> -1)

    logic signed [D_W-1:0] d_r;
    logic                  z_r, v1;

    assign d_c = $signed({2'b00, L}) - O;

    always_comb begin
        n_ge = '0;
        for (int j = 0; j < N_ENTRIES; j++)
            if (d_r >= $signed(edges[D_W*j +: D_W]))
                n_ge = n_ge + 1'b1;
    end

    assign k_c = {1'b0, n_ge} - 6'd1;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            d_r       <= '0;
            z_r       <= 1'b0;
            v1        <= 1'b0;
            d         <= '0;
            k_raw     <= -5'sd1;
            out_valid <= 1'b0;
        end else begin
            v1 <= in_valid;
            if (in_valid) begin
                d_r <= d_c;
                z_r <= zero;
            end
            out_valid <= v1;
            if (v1) begin
                d     <= z_r ? '0 : d_r;
                k_raw <= z_r ? -5'sd1 : $signed(k_c[K_W-1:0]);
            end
        end
    end
endmodule
