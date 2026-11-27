`timescale 1 ns / 1 ps
// ============================================================================
// update_policy -- SPEC.md section 3:
//   k_raw <  k_rho : rho goes down at once (protects the data rate)
//   k_raw >  k_rho : rho goes up only after HOLD_MS decisions in a row, to the
//                    smallest k_raw seen in them
//   k_raw == k_rho : the run is broken
//   (b, sigma) always follow k_tx = max(k_raw, 0).
// Reset state: k_tx = K_TX_INIT (0), k_rho = K_RHO_INIT (-1: outage, all light
// to the PV cell). The full-chain test starts from a linked state instead.
// upd_done pulses one clock after each in_valid, when k_tx / k_rho are new.
// ============================================================================
module update_policy
    import slipt_pkg::*;
#(
    parameter int K_TX_INIT  = 0,
    parameter int K_RHO_INIT = -1
)(
    input  logic                  clk,
    input  logic                  rst_n,
    input  logic                  in_valid,
    input  logic signed [K_W-1:0] k_raw,
    output logic        [3:0]     k_tx,
    output logic signed [K_W-1:0] k_rho,
    output logic                  rho_upd,
    output logic                  upd_done
);
    logic [4:0] cnt;                 // consecutive decisions with k_raw > k_rho
    logic [3:0] umin;                // smallest k_raw in the current run
    logic [3:0] nmin;

    // running minimum including this decision (only used when k_raw > k_rho >= -1,
    // so k_raw >= 0 and its low four bits are its value)
    assign nmin = (cnt == 5'd0) ? k_raw[3:0]
                : ((k_raw[3:0] < umin) ? k_raw[3:0] : umin);

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            k_tx     <= 4'(K_TX_INIT);
            k_rho    <= 5'(K_RHO_INIT);
            cnt      <= 5'd0;
            umin     <= 4'd0;
            rho_upd  <= 1'b0;
            upd_done <= 1'b0;
        end else begin
            upd_done <= in_valid;
            rho_upd  <= 1'b0;
            if (in_valid) begin
                if (k_raw < k_rho) begin
                    k_rho   <= k_raw;
                    cnt     <= 5'd0;
                    rho_upd <= 1'b1;
                end else if (k_raw > k_rho) begin
                    umin <= nmin;
                    if (cnt + 5'd1 == HOLD_MS) begin
                        k_rho   <= $signed({1'b0, nmin});
                        cnt     <= 5'd0;
                        rho_upd <= 1'b1;
                    end else begin
                        cnt <= cnt + 5'd1;
                    end
                end else begin
                    cnt <= 5'd0;
                end
                k_tx <= k_raw[K_W-1] ? 4'd0 : k_raw[3:0];
            end
        end
    end
endmodule
