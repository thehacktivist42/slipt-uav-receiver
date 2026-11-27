`timescale 1 ns / 1 ps
// ============================================================================
// datapath_top -- the OFDM receiver around the fft-fpga FFT core:
// frame_sync -> symbol_buffer -> fft_top -> fft_reorder -> chan_est (training)
// / equalizer (data) -> qam_slicer -> ber_counter, evm_acc.
// The preamble (symbol 0) goes through the FFT but is not used.
// ============================================================================
module datapath_top
    import slipt_pkg::*;
#(
    parameter SIGNS_FILE = "train_signs.mem"
)(
    input  logic                   clk,
    input  logic                   rst_n,
    input  logic                   sample_en,
    input  logic                   frame_start,
    input  logic signed [PD_W-1:0] pd_sample,
    input  logic [3:0]             ref_nibble,     // transmitted nibble of the current decision
    // decisions
    output logic                   dec_valid,
    output logic [3:0]             dec_nibble,
    // per-frame results
    output logic                   err_valid,
    output logic [15:0]            err_count,
    output logic                   evm_valid,
    output logic [4:0]             evm_q,
    output logic [63:0]            evm_ss,
    output logic [63:0]            evm_es,
    output logic                   frame_done,
    output logic [15:0]            frame_count
);
    // frame_sync -> symbol_buffer
    logic                    wr_en, sym_done;
    logic [5:0]              wr_addr, sym_n;
    logic signed [PD_W-1:0]  wr_data;
    // symbol_buffer -> fft_top
    logic [5:0]              cnt6, burst_n;
    logic signed [FFT_W-1:0] fft_in_real;
    logic                    fft_in_valid;
    // fft_top -> fft_reorder
    logic signed [FFT_W-1:0] fft_out_real, fft_out_imag;
    logic [5:0]              fft_out_count;
    logic                    fft_out_valid;
    // fft_reorder
    logic                    ro_ready, ro_rd_en;
    logic [5:0]              ro_ready_n, ro_rd_addr;
    logic signed [FFT_W-1:0] ro_real, ro_imag;
    // chan_est
    logic                    ce_start, ce_busy, ce_done, ce_valid, ce_rd_en;
    logic [5:0]              ce_rd_addr;
    logic [2:0]              ce_shift;
    logic [31:0]             ce_maxp;
    logic [4:0]              h_idx;
    logic signed [EQ_W-1:0]  h18_re, h18_im;
    logic [31:0]             h_p, h_t;
    // equalizer
    logic                    eq_start, eq_busy, eq_rd_en, z_valid;
    logic [5:0]              eq_rd_addr;
    logic signed [Z_W-1:0]   z_re, z_im;
    logic [31:0]             z_t, z_p;
    // slicer
    logic signed [2:0]       lvl_i, lvl_q;
    logic signed [Z_W-1:0]   s_re, s_im;
    logic [31:0]             s_p;

    frame_sync u_fs (
        .clk(clk), .rst_n(rst_n), .sample_en(sample_en), .frame_start(frame_start),
        .pd_sample(pd_sample), .wr_en(wr_en), .wr_addr(wr_addr), .wr_data(wr_data),
        .sym_done(sym_done), .sym_n(sym_n), .frame_done(frame_done));

    symbol_buffer u_sb (
        .clk(clk), .rst_n(rst_n), .wr_en(wr_en), .wr_addr(wr_addr), .wr_data(wr_data),
        .sym_done(sym_done), .sym_n(sym_n), .cnt6(cnt6), .fft_in_real(fft_in_real),
        .fft_in_valid(fft_in_valid), .burst_n(burst_n));

    // the author's SDF FFT, unchanged
    fft_top #(.WIDTH(N_FFT), .IN_WIDTH(FFT_W), .TWIDDLE_WIDTH(TW_W)) u_fft (
        .clk(clk), .rst_n(rst_n),
        .in_real(fft_in_real), .in_imag('0), .sample_count(cnt6), .in_valid(fft_in_valid),
        .out_real(fft_out_real), .out_imag(fft_out_imag),
        .out_sample_count(fft_out_count), .out_valid(fft_out_valid));

    fft_reorder u_ro (
        .clk(clk), .rst_n(rst_n), .in_valid(fft_out_valid), .in_real(fft_out_real),
        .in_imag(fft_out_imag), .in_count(fft_out_count), .in_n(burst_n),
        .ready(ro_ready), .ready_n(ro_ready_n),
        .rd_en(ro_rd_en), .rd_addr(ro_rd_addr), .rd_real(ro_real), .rd_imag(ro_imag));

    // dispatch: symbol 1 = training, 2..49 = data, 0 = preamble (ignored)
    assign ce_start = ro_ready && (ro_ready_n == 6'd1);
    assign eq_start = ro_ready && (ro_ready_n >= 6'd2) && ce_valid;
    assign ro_rd_en   = ce_busy ? ce_rd_en   : eq_rd_en;
    assign ro_rd_addr = ce_busy ? ce_rd_addr : eq_rd_addr;

    chan_est #(.SIGNS_FILE(SIGNS_FILE)) u_ce (
        .clk(clk), .rst_n(rst_n), .start(ce_start),
        .y_rd_en(ce_rd_en), .y_rd_addr(ce_rd_addr), .y_real(ro_real), .y_imag(ro_imag),
        .busy(ce_busy), .done(ce_done), .ch_valid(ce_valid), .shift(ce_shift), .maxp(ce_maxp),
        .rd_idx(h_idx), .h18_re(h18_re), .h18_im(h18_im), .p_out(h_p), .t_out(h_t));

    equalizer u_eq (
        .clk(clk), .rst_n(rst_n), .start(eq_start),
        .y_rd_en(eq_rd_en), .y_rd_addr(eq_rd_addr), .y_real(ro_real), .y_imag(ro_imag),
        .shift(ce_shift), .h_idx(h_idx), .h18_re(h18_re), .h18_im(h18_im),
        .p_in(h_p), .t_in(h_t), .busy(eq_busy),
        .z_valid(z_valid), .z_re(z_re), .z_im(z_im), .z_t(z_t), .z_p(z_p));

    qam_slicer u_sl (
        .clk(clk), .rst_n(rst_n), .in_valid(z_valid), .z_re(z_re), .z_im(z_im),
        .t(z_t), .p(z_p), .out_valid(dec_valid), .nibble(dec_nibble),
        .lvl_i(lvl_i), .lvl_q(lvl_q), .out_re(s_re), .out_im(s_im), .out_p(s_p));

    ber_counter u_ber (
        .clk(clk), .rst_n(rst_n), .in_valid(dec_valid), .nibble(dec_nibble),
        .ref_nibble(ref_nibble), .errors(err_count), .err_valid(err_valid));

    evm_acc u_evm (
        .clk(clk), .rst_n(rst_n), .load_q(ce_done), .maxp(ce_maxp),
        .in_valid(dec_valid), .z_re(s_re), .z_im(s_im), .lvl_i(lvl_i), .lvl_q(lvl_q),
        .p(s_p), .out_valid(evm_valid), .q_out(evm_q), .ss_out(evm_ss), .es_out(evm_es));

    always_ff @(posedge clk) begin
        if (!rst_n) frame_count <= '0;
        else if (err_valid) frame_count <= frame_count + 16'd1;
    end
endmodule
