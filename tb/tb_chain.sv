`timescale 1 ns / 1 ps
`include "tb_utils.svh"
// ============================================================================
// tb_chain -- 10 ms of the whole receiver (slipt_rx_top): 200 000 samples,
// 10 controller decisions, 50 frames. The golden run starts already linked
// on table entry 9, so the policy is reset to k_tx = k_rho = 9.
// Checked: every controller stage per window, the commands, every decision
// and the error count of every frame. Also reports the decision latency.
// (The testbench stops feeding samples after 10 ms; anything later is not checked.)
// fft_top reads twiddles_real.hex / twiddles_imag.hex from the run directory.
// ============================================================================
module tb_chain;
    import slipt_pkg::*;
    parameter VEC_DIR = `VEC_DIR_PATH;

    localparam int NW     = 10;
    localparam int NSAMP  = NW * WINDOW;
    localparam int FRAMES = NSAMP / (SYMS_PER_FRAME * N_SYM);
    localparam int NDEC   = FRAMES * DEC_PER_FRAME;

    logic clk = 1'b0, rst_n = 1'b0;
    always #5 clk = ~clk;

    logic [PD_W-1:0]   v_adc  [0:NSAMP-1];
    logic [PV_W-1:0]   v_pv   [0:NW-1];
    logic [ACC_W-1:0]  v_acc  [0:NW-1];
    logic [PSUM_W-1:0] v_psum [0:NW-1];
    logic [L_W-1:0]    v_L    [0:NW-1];
    logic [D_W-1:0]    v_d    [0:NW-1];
    logic [K_W-1:0]    v_k    [0:NW-1];
    logic [15:0]       v_b [0:NW-1], v_s [0:NW-1], v_r [0:NW-1];
    logic [0:0]        v_u    [0:NW-1];
    logic [3:0]        v_bits [0:NDEC-1];
    logic [3:0]        v_tx   [0:NDEC-1];
    logic [15:0]       v_err  [0:FRAMES-1];

    logic sample_strobe, frame_start, cmd_valid, rho_upd, dec_valid, err_valid, evm_valid;
    logic signed [PD_W-1:0] pd_sample;
    logic [PV_W-1:0] pv_code;
    logic [3:0]  ref_nibble, dec_nibble;
    logic [15:0] b_code, sigma_code, rho_code, err_count, frame_count;
    logic [4:0]  evm_q;
    logic [63:0] evm_ss, evm_es;
    logic signed [K_W-1:0] last_k_raw;
    int idx, nd, nw, n_acc, n_err, lat, t_end;

    assign pd_sample   = (idx < NSAMP) ? $signed(v_adc[idx]) : '0;
    assign frame_start = (idx < NSAMP) && ((idx % (SYMS_PER_FRAME * N_SYM)) == 0);
    assign pv_code     = (idx < NSAMP) ? v_pv[idx / WINDOW] : '0;
    assign ref_nibble  = (nd < NDEC) ? v_tx[nd] : 4'd0;

    slipt_rx_top #(
        .LUT_FILE({VEC_DIR, "lut.mem"}), .EDGES_FILE({VEC_DIR, "edges.mem"}),
        .LOGTAB_FILE({VEC_DIR, "logtab.mem"}), .SIGNS_FILE({VEC_DIR, "train_signs.mem"}),
        .K_TX_INIT(9), .K_RHO_INIT(9)
    ) dut (
        .clk(clk), .rst_n(rst_n), .sample_strobe(sample_strobe), .pd_sample(pd_sample),
        .frame_start(frame_start), .pv_code(pv_code), .ref_nibble(ref_nibble),
        .b_code(b_code), .sigma_code(sigma_code), .rho_code(rho_code),
        .cmd_valid(cmd_valid), .rho_upd(rho_upd),
        .dec_valid(dec_valid), .dec_nibble(dec_nibble), .err_valid(err_valid),
        .err_count(err_count), .evm_valid(evm_valid), .evm_q(evm_q), .evm_ss(evm_ss),
        .evm_es(evm_es), .frame_count(frame_count), .last_k_raw(last_k_raw));

    always_ff @(posedge clk) if (rst_n && sample_strobe && idx < NSAMP) idx <= idx + 1;

    initial begin
        $readmemh({VEC_DIR, "chain_adc.hex"},        v_adc);
        $readmemh({VEC_DIR, "chain_pv.hex"},         v_pv);
        $readmemh({VEC_DIR, "chain_acc.hex"},        v_acc);
        $readmemh({VEC_DIR, "chain_psum.hex"},       v_psum);
        $readmemh({VEC_DIR, "chain_L.hex"},          v_L);
        $readmemh({VEC_DIR, "chain_d.hex"},          v_d);
        $readmemh({VEC_DIR, "chain_k_raw.hex"},      v_k);
        $readmemh({VEC_DIR, "chain_b_code.hex"},     v_b);
        $readmemh({VEC_DIR, "chain_sigma_code.hex"}, v_s);
        $readmemh({VEC_DIR, "chain_rho_code.hex"},   v_r);
        $readmemh({VEC_DIR, "chain_rho_upd.hex"},    v_u);
        $readmemh({VEC_DIR, "chain_bits.hex"},       v_bits);
        $readmemh({VEC_DIR, "chain_txbits.hex"},     v_tx);
        $readmemh({VEC_DIR, "chain_errors.hex"},     v_err);
        idx = 0; nd = 0; nw = 0; n_acc = 0; n_err = 0; lat = 0;
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        wait (idx == NSAMP);
        repeat (2000) @(posedge clk);
        if (nw < NW)        $fatal(1, "commands: %0d", nw);
        if (nd < NDEC)      $fatal(1, "decisions: %0d", nd);
        if (n_err < FRAMES) $fatal(1, "error counts: %0d", n_err);
        $display("decision latency: %0d clocks from the last sample of a window to cmd_valid", lat);
        `PASS("full chain", NW * 9 + NDEC + FRAMES)
        $finish;
    end

    // controller stages (after the last sample the strobe keeps running on
    // zeros, so results beyond the golden run are not checked)
    always @(posedge clk) begin
        if (dut.window_end) t_end = $time;
        if (dut.acc_valid && n_acc < NW) begin `CHECK("acc", n_acc, dut.acc, $signed(v_acc[n_acc])) n_acc <= n_acc + 1; end
        if (dut.dbg_psum_valid && nw < NW) `CHECK("psum", nw, dut.dbg_psum, v_psum[nw])
        if (dut.dbg_L_valid && nw < NW)    `CHECK("L", nw, dut.dbg_L, v_L[nw])
        if (dut.dbg_k_valid && nw < NW) begin
            `CHECK("k_raw", nw, dut.dbg_k_raw, $signed(v_k[nw]))
            `CHECK("d", nw, dut.dbg_d, $signed(v_d[nw]))
        end
        if (cmd_valid && nw < NW) begin
            `CHECK("b_code", nw, b_code, v_b[nw])
            `CHECK("sigma_code", nw, sigma_code, v_s[nw])
            `CHECK("rho_code", nw, rho_code, v_r[nw])
            `CHECK("rho_upd", nw, rho_upd, v_u[nw][0])
            lat <= ($time - t_end) / 10;
            nw <= nw + 1;
        end
        if (dec_valid && nd < NDEC) begin `CHECK("bits", nd, dec_nibble, v_bits[nd]) nd <= nd + 1; end
        if (err_valid && n_err < FRAMES) begin `CHECK("errors", n_err, err_count, v_err[n_err]) n_err <= n_err + 1; end
    end
endmodule
