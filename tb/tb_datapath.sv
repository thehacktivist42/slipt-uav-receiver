`timescale 1 ns / 1 ps
`include "tb_utils.svh"
// ============================================================================
// tb_datapath -- datapath_top on one golden case: 2 frames (8000 samples).
// CASE = strong | edge0 | edge8 | clip | lpf | big.
// Checked: every FFT output, the channel estimate of each frame (raw,
// smoothed, shift, H18, P, T), every equaliser output Z, every decision,
// the error count and the EVM sums of each frame.
// fft_top reads twiddles_real.hex / twiddles_imag.hex from the run directory.
// ============================================================================
module tb_datapath;
    import slipt_pkg::*;
    parameter VEC_DIR    = `VEC_DIR_PATH;
    parameter CASE       = "edge8";
    parameter int FRAMES = 2;

    localparam int NSAMP = FRAMES * SYMS_PER_FRAME * N_SYM;
    localparam int NDEC  = FRAMES * DEC_PER_FRAME;

    logic clk = 1'b0, rst_n = 1'b0;
    always #5 clk = ~clk;

    logic [PD_W-1:0]    v_adc  [0:NSAMP-1];
    logic [2*FFT_W-1:0] v_fft  [0:FRAMES*SYMS_PER_FRAME*N_FFT-1];
    logic [2*FFT_W-1:0] v_hraw [0:FRAMES*N_SC-1];
    logic [2*FFT_W-1:0] v_hs   [0:FRAMES*N_SC-1];
    logic [2*EQ_W-1:0]  v_h    [0:FRAMES*N_SC-1];
    logic [31:0]        v_p    [0:FRAMES*N_SC-1];
    logic [31:0]        v_t    [0:FRAMES*N_SC-1];
    logic [4:0]         v_sh   [0:FRAMES-1];
    logic [79:0]        v_z    [0:NDEC-1];
    logic [3:0]         v_bits [0:NDEC-1];
    logic [3:0]         v_tx   [0:NDEC-1];
    logic [15:0]        v_err  [0:FRAMES-1];
    logic [63:0]        v_evm  [0:3*FRAMES-1];

    // stimulus: one sample every 5 clocks
    logic [2:0]  div;
    logic        sample_en, frame_start;
    logic signed [PD_W-1:0] pd_sample;
    int idx, nd, n_fft, n_ce, n_z, n_err, n_evm;
    logic        dec_valid, err_valid, evm_valid, frame_done;
    logic [3:0]  dec_nibble, ref_nibble;
    logic [15:0] err_count, frame_count;
    logic [4:0]  evm_q;
    logic [63:0] evm_ss, evm_es;

    assign sample_en   = rst_n && (div == 3'd4) && (idx < NSAMP);
    assign pd_sample   = (idx < NSAMP) ? $signed(v_adc[idx]) : '0;
    assign frame_start = (idx % (SYMS_PER_FRAME * N_SYM)) == 0;
    assign ref_nibble  = (nd < NDEC) ? v_tx[nd] : 4'd0;

    datapath_top #(.SIGNS_FILE({VEC_DIR, "train_signs.mem"})) dut (
        .clk(clk), .rst_n(rst_n), .sample_en(sample_en), .frame_start(frame_start),
        .pd_sample(pd_sample), .ref_nibble(ref_nibble),
        .dec_valid(dec_valid), .dec_nibble(dec_nibble),
        .err_valid(err_valid), .err_count(err_count),
        .evm_valid(evm_valid), .evm_q(evm_q), .evm_ss(evm_ss), .evm_es(evm_es),
        .frame_done(frame_done), .frame_count(frame_count));

    always_ff @(posedge clk) begin
        if (!rst_n) begin div <= '0; idx <= 0; end
        else begin
            div <= (div == 3'd4) ? 3'd0 : div + 3'd1;
            if (sample_en) idx <= idx + 1;
        end
    end

    initial begin
        $readmemh({VEC_DIR, "dp_", CASE, "_adc.hex"},    v_adc);
        $readmemh({VEC_DIR, "dp_", CASE, "_fft.hex"},    v_fft);
        $readmemh({VEC_DIR, "dp_", CASE, "_hraw.hex"},   v_hraw);
        $readmemh({VEC_DIR, "dp_", CASE, "_hs.hex"},     v_hs);
        $readmemh({VEC_DIR, "dp_", CASE, "_h.hex"},      v_h);
        $readmemh({VEC_DIR, "dp_", CASE, "_p.hex"},      v_p);
        $readmemh({VEC_DIR, "dp_", CASE, "_thr.hex"},    v_t);
        $readmemh({VEC_DIR, "dp_", CASE, "_shift.hex"},  v_sh);
        $readmemh({VEC_DIR, "dp_", CASE, "_z.hex"},      v_z);
        $readmemh({VEC_DIR, "dp_", CASE, "_bits.hex"},   v_bits);
        $readmemh({VEC_DIR, "dp_", CASE, "_txbits.hex"}, v_tx);
        $readmemh({VEC_DIR, "dp_", CASE, "_errors.hex"}, v_err);
        $readmemh({VEC_DIR, "dp_", CASE, "_evm.hex"},    v_evm);
        nd = 0; n_fft = 0; n_ce = 0; n_z = 0; n_err = 0; n_evm = 0;
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        wait (idx == NSAMP);
        repeat (2000) @(posedge clk);
        if (n_fft != FRAMES * SYMS_PER_FRAME * N_FFT) $fatal(1, "FFT outputs: %0d", n_fft);
        if (n_ce != FRAMES)  $fatal(1, "channel estimates: %0d", n_ce);
        if (nd != NDEC)      $fatal(1, "decisions: %0d", nd);
        if (n_err != FRAMES) $fatal(1, "error counts: %0d", n_err);
        if (n_evm != FRAMES) $fatal(1, "EVM results: %0d", n_evm);
        $display("bit errors per frame: %0d %0d (golden %0d %0d)", v_err[0], v_err[FRAMES-1], v_err[0], v_err[FRAMES-1]);
        `PASS({"datapath ", CASE}, n_fft + NDEC * 2 + FRAMES * (6 * N_SC + 4))
        $finish;
    end

    // FFT outputs, compared in natural-order positions
    logic [5:0] rev;
    always_comb for (int b = 0; b < 6; b++) rev[b] = dut.fft_out_count[5 - b];
    always @(posedge clk) if (dut.fft_out_valid) begin
        `CHECK("fft", n_fft, {dut.fft_out_real, dut.fft_out_imag}, v_fft[(n_fft / N_FFT) * N_FFT + rev])
        n_fft <= n_fft + 1;
    end

    // channel estimate, checked when chan_est finishes
    always @(posedge clk) if (dut.ce_done) begin
        `CHECK("shift", n_ce, dut.u_ce.shift, v_sh[n_ce][2:0])
        for (int i = 0; i < N_SC; i++) begin
            `CHECK("hraw", n_ce * N_SC + i, {dut.u_ce.hraw_re[i], dut.u_ce.hraw_im[i]}, v_hraw[n_ce * N_SC + i])
            `CHECK("hs",   n_ce * N_SC + i, {dut.u_ce.hs_re[i],   dut.u_ce.hs_im[i]},   v_hs[n_ce * N_SC + i])
            `CHECK("h18",  n_ce * N_SC + i, {dut.u_ce.h_re[i],    dut.u_ce.h_im[i]},    v_h[n_ce * N_SC + i])
            `CHECK("P",    n_ce * N_SC + i, dut.u_ce.p_arr[i], v_p[n_ce * N_SC + i])
            `CHECK("T",    n_ce * N_SC + i, dut.u_ce.t_arr[i], v_t[n_ce * N_SC + i])
        end
        n_ce <= n_ce + 1;
    end

    // equaliser output Z (golden: 40-bit sign-extended re and im)
    always @(posedge clk) if (dut.z_valid) begin
        `CHECK("z", n_z, {40'($signed(dut.z_re)), 40'($signed(dut.z_im))}, v_z[n_z])
        n_z <= n_z + 1;
    end

    always @(posedge clk) if (dec_valid) begin
        `CHECK("bits", nd, dec_nibble, v_bits[nd])
        nd <= nd + 1;
    end

    always @(posedge clk) if (err_valid) begin
        `CHECK("errors", n_err, err_count, v_err[n_err])
        n_err <= n_err + 1;
    end

    always @(posedge clk) if (evm_valid) begin
        `CHECK("evm q",  n_evm, 64'(evm_q), v_evm[3 * n_evm])
        `CHECK("evm SS", n_evm, evm_ss,     v_evm[3 * n_evm + 1])
        `CHECK("evm ES", n_evm, evm_es,     v_evm[3 * n_evm + 2])
        n_evm <= n_evm + 1;
    end
endmodule
