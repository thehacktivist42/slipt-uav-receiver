`timescale 1 ns / 1 ps
// ============================================================================
// ber_counter -- bit errors per frame (SPEC.md section 4, block 9).
// ref_nibble must be the transmitted nibble of the decision on the same clock.
// After DEC_PER_FRAME (1488) decisions the count is output and cleared.
// ============================================================================
module ber_counter
    import slipt_pkg::*;
(
    input  logic        clk,
    input  logic        rst_n,
    input  logic        in_valid,
    input  logic [3:0]  nibble,
    input  logic [3:0]  ref_nibble,
    output logic [15:0] errors,
    output logic        err_valid
);
    logic [15:0] cnt;
    logic [10:0] ndec;
    logic [3:0]  x;
    logic [2:0]  pc;
    assign x  = nibble ^ ref_nibble;
    assign pc = 3'(x[0]) + 3'(x[1]) + 3'(x[2]) + 3'(x[3]);

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            cnt       <= '0;
            ndec      <= '0;
            errors    <= '0;
            err_valid <= 1'b0;
        end else begin
            err_valid <= 1'b0;
            if (in_valid) begin
                if (ndec == DEC_PER_FRAME - 1) begin
                    errors    <= cnt + 16'(pc);
                    err_valid <= 1'b1;
                    cnt       <= '0;
                    ndec      <= '0;
                end else begin
                    cnt  <= cnt + 16'(pc);
                    ndec <= ndec + 11'd1;
                end
            end
        end
    end
endmodule
