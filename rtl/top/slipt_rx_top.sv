`timescale 1 ns / 1 ps
// ============================================================================
// slipt_rx_top -- the whole FPGA receiver.
//   sample_enable : 20 MS/s strobe (sample_strobe tells the ADC side / testbench
//                   when pd_sample is taken)
//   ms_timer      : 1 ms windows from the first frame_start
//   dc_accumulator + controller_top : one (b, sigma, rho) decision per window
//   datapath_top  : DCO-OFDM demodulation, error count, EVM
// pd_sample and frame_start are taken on sample_strobe; frame_start is high
// with sample 0 of each frame (frames are assumed aligned). pv_code is the
// PV-current reading of the current window and is latched at its last sample.
// ============================================================================
module slipt_rx_top
    import slipt_pkg::*;
#(
    parameter LUT_FILE    = "lut.mem",
    parameter EDGES_FILE  = "edges.mem",
    parameter LOGTAB_FILE = "logtab.mem",
    parameter SIGNS_FILE  = "train_signs.mem",
    parameter int K_TX_INIT  = 0,
    parameter int K_RHO_INIT = -1
)(
    input  logic                   clk,
    input  logic                   rst_n,
    // inputs
    output logic                   sample_strobe,
    input  logic signed [PD_W-1:0] pd_sample,
    input  logic                   frame_start,
    input  logic [PV_W-1:0]        pv_code,
    input  logic [3:0]             ref_nibble,
    // controller commands
    output logic [15:0]            b_code,
    output logic [15:0]            sigma_code,
    output logic [15:0]            rho_code,
    output logic                   cmd_valid,
    output logic                   rho_upd,
    // data path
    output logic                   dec_valid,
    output logic [3:0]             dec_nibble,
    output logic                   err_valid,
    output logic [15:0]            err_count,
    output logic                   evm_valid,
    output logic [4:0]             evm_q,
    output logic [63:0]            evm_ss,
    output logic [63:0]            evm_es,
    // status
    output logic [15:0]            frame_count,
    output logic signed [K_W-1:0]  last_k_raw
);
    logic sample_en, in_window, window_end, acc_valid, frame_done;
    logic signed [ACC_W-1:0] acc;
    logic [PV_W-1:0] pv_lat;

    // debug taps of the controller (only used by testbenches)
    logic [PSUM_W-1:0] dbg_psum;
    logic              dbg_psum_valid, dbg_L_valid, dbg_zero, dbg_k_valid;
    logic [L_W-1:0]    dbg_L;
    logic signed [D_W-1:0] dbg_d;
    logic signed [K_W-1:0] dbg_k_raw, dbg_k_rho;
    logic [3:0]        dbg_k_tx;

    sample_enable u_se (.clk(clk), .rst_n(rst_n), .sample_en(sample_en));
    assign sample_strobe = sample_en;

    ms_timer u_ms (
        .clk(clk), .rst_n(rst_n), .sample_en(sample_en), .frame_start(frame_start),
        .in_window(in_window), .window_end(window_end));

    dc_accumulator u_acc (
        .clk(clk), .rst_n(rst_n), .sample_en(in_window), .window_end(window_end),
        .pd_sample(pd_sample), .acc(acc), .acc_valid(acc_valid));

    always_ff @(posedge clk) begin
        if (!rst_n) pv_lat <= '0;
        else if (window_end) pv_lat <= pv_code;
    end

    controller_top #(
        .LUT_FILE(LUT_FILE), .EDGES_FILE(EDGES_FILE), .LOGTAB_FILE(LOGTAB_FILE),
        .K_TX_INIT(K_TX_INIT), .K_RHO_INIT(K_RHO_INIT)
    ) u_ctrl (
        .clk(clk), .rst_n(rst_n), .acc_valid(acc_valid), .acc(acc), .pv(pv_lat),
        .b_code(b_code), .sigma_code(sigma_code), .rho_code(rho_code),
        .cmd_valid(cmd_valid), .rho_upd(rho_upd),
        .dbg_psum(dbg_psum), .dbg_psum_valid(dbg_psum_valid), .dbg_L(dbg_L),
        .dbg_zero(dbg_zero), .dbg_L_valid(dbg_L_valid), .dbg_d(dbg_d),
        .dbg_k_raw(dbg_k_raw), .dbg_k_valid(dbg_k_valid), .dbg_k_tx(dbg_k_tx),
        .dbg_k_rho(dbg_k_rho));

    datapath_top #(.SIGNS_FILE(SIGNS_FILE)) u_dp (
        .clk(clk), .rst_n(rst_n), .sample_en(sample_en), .frame_start(frame_start),
        .pd_sample(pd_sample), .ref_nibble(ref_nibble),
        .dec_valid(dec_valid), .dec_nibble(dec_nibble),
        .err_valid(err_valid), .err_count(err_count),
        .evm_valid(evm_valid), .evm_q(evm_q), .evm_ss(evm_ss), .evm_es(evm_es),
        .frame_done(frame_done), .frame_count(frame_count));

    always_ff @(posedge clk) begin
        if (!rst_n) last_k_raw <= -5'sd1;
        else if (dbg_k_valid) last_k_raw <= dbg_k_raw;
    end
endmodule
