`timescale 1 ns / 1 ps
// ============================================================================
// controller_top -- power_sum -> log2_unit -> gain_index -> update_policy,
// with lut_rom. One decision per acc_valid (once per 1 ms window); the new
// commands appear 8 clocks after acc_valid, with cmd_valid.
// dc_accumulator stays outside so tb_controller can feed acc directly.
// ============================================================================
module controller_top
    import slipt_pkg::*;
#(
    parameter LUT_FILE    = "lut.mem",
    parameter EDGES_FILE  = "edges.mem",
    parameter LOGTAB_FILE = "logtab.mem",
    parameter int K_TX_INIT  = 0,       // reset state of the update policy
    parameter int K_RHO_INIT = -1
)(
    input  logic                     clk,
    input  logic                     rst_n,
    input  logic                     acc_valid,
    input  logic signed [ACC_W-1:0]  acc,
    input  logic        [PV_W-1:0]   pv,
    // commands
    output logic        [15:0]       b_code,
    output logic        [15:0]       sigma_code,
    output logic        [15:0]       rho_code,
    output logic                     cmd_valid,
    output logic                     rho_upd,
    // debug taps (each with its own valid) for the testbench
    output logic        [PSUM_W-1:0] dbg_psum,
    output logic                     dbg_psum_valid,
    output logic        [L_W-1:0]    dbg_L,
    output logic                     dbg_zero,
    output logic                     dbg_L_valid,
    output logic signed [D_W-1:0]    dbg_d,
    output logic signed [K_W-1:0]    dbg_k_raw,
    output logic                     dbg_k_valid,
    output logic        [3:0]        dbg_k_tx,
    output logic signed [K_W-1:0]    dbg_k_rho
);
    logic                     upd_done, rho_upd_p;
    logic        [3:0]        k_tx;
    logic signed [K_W-1:0]    k_rho;
    logic signed [D_W-1:0]    O;
    logic        [15:0]       b_t, s_t, r_t;
    logic [N_ENTRIES*D_W-1:0] edges;

    power_sum u_ps (
        .clk(clk), .rst_n(rst_n), .in_valid(acc_valid), .acc(acc), .pv(pv),
        .psum(dbg_psum), .out_valid(dbg_psum_valid));

    log2_unit #(.LOGTAB_FILE(LOGTAB_FILE)) u_log (
        .clk(clk), .rst_n(rst_n), .in_valid(dbg_psum_valid), .psum(dbg_psum),
        .L(dbg_L), .zero(dbg_zero), .out_valid(dbg_L_valid));

    gain_index u_idx (
        .clk(clk), .rst_n(rst_n), .in_valid(dbg_L_valid), .L(dbg_L), .zero(dbg_zero),
        .O(O), .edges(edges), .d(dbg_d), .k_raw(dbg_k_raw), .out_valid(dbg_k_valid));

    update_policy #(.K_TX_INIT(K_TX_INIT), .K_RHO_INIT(K_RHO_INIT)) u_pol (
        .clk(clk), .rst_n(rst_n), .in_valid(dbg_k_valid), .k_raw(dbg_k_raw),
        .k_tx(k_tx), .k_rho(k_rho), .rho_upd(rho_upd_p), .upd_done(upd_done));

    // O uses the entry being transmitted now (k_tx before this decision's update)
    lut_rom #(.LUT_FILE(LUT_FILE), .EDGES_FILE(EDGES_FILE)) u_lut (
        .k_o(k_tx), .k_cmd(k_tx), .k_rho(k_rho[3:0]),
        .O(O), .b_code(b_t), .sigma_code(s_t), .rho_code(r_t), .edges(edges));

    // output register: the commands of the updated state
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            b_code     <= '0;
            sigma_code <= '0;
            rho_code   <= 16'hFFFF;
            cmd_valid  <= 1'b0;
            rho_upd    <= 1'b0;
        end else begin
            cmd_valid <= upd_done;
            rho_upd   <= upd_done & rho_upd_p;
            if (upd_done) begin
                b_code     <= b_t;
                sigma_code <= s_t;
                rho_code   <= k_rho[K_W-1] ? 16'hFFFF : r_t;   // -1: all light to the PV cell
            end
        end
    end

    assign dbg_k_tx  = k_tx;
    assign dbg_k_rho = k_rho;
endmodule
