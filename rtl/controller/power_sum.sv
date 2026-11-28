`timescale 1 ns / 1 ps
// ============================================================================
// power_sum -- P_sum = PV * 20000 + (ACC << 2), clamped to 0 .. 2^40 - 1.
// P_r [W] = P_sum * 2^-27 / 20000 because both responsivities are 0.5 A/W.
// Two clocks of latency (sum, then clamp).
// ============================================================================
module power_sum
    import slipt_pkg::*;
(
    input  logic                     clk,
    input  logic                     rst_n,
    input  logic                     in_valid,
    input  logic signed [ACC_W-1:0]  acc,
    input  logic        [PV_W-1:0]   pv,
    output logic        [PSUM_W-1:0] psum,
    output logic                     out_valid
);
    localparam int SW = PSUM_W + 2;              // 42-bit signed working width

    logic        [PSUM_W-1:0] pv_x;               // pv * 20000 < 2^39
    logic signed [SW-1:0]     pv_s, acc_s, sum;

    // 20000 = 16384 + 2048 + 1024 + 512 + 32
    assign pv_x  = ({16'd0, pv} << 14) + ({16'd0, pv} << 11) + ({16'd0, pv} << 10)
                 + ({16'd0, pv} << 9)  + ({16'd0, pv} << 5);
    assign pv_s  = $signed({2'b00, pv_x});
    assign acc_s = acc;                           // sign-extended to 42 bits
    assign sum   = pv_s + (acc_s <<< 2);

    logic signed [SW-1:0] sum_r;
    logic                 v1;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            sum_r     <= '0;
            v1        <= 1'b0;
            psum      <= '0;
            out_valid <= 1'b0;
        end else begin
            v1        <= in_valid;
            if (in_valid) sum_r <= sum;
            out_valid <= v1;
            if (v1) begin
                if (sum_r < 0)
                    psum <= '0;
                else if (sum_r > $signed({2'b00, {PSUM_W{1'b1}}}))
                    psum <= {PSUM_W{1'b1}};
                else
                    psum <= sum_r[PSUM_W-1:0];
            end
        end
    end
endmodule
