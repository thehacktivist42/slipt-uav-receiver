`timescale 1 ns / 1 ps
// ============================================================================
// slipt_pkg -- constants of golden/SPEC.md shared by every new module.
// ============================================================================
package slipt_pkg;
    // clocks and OFDM framing
    localparam int CLK_PER_SAMPLE = 5;      // 100 MHz / 20 MS/s
    localparam int N_FFT          = 64;
    localparam int N_CP           = 16;
    localparam int N_SYM          = 80;     // samples per symbol (CP + 64)
    localparam int SYMS_PER_FRAME = 50;     // preamble + training + 48 data
    localparam int N_DATA_SYM     = 48;
    localparam int N_SC           = 31;     // data subcarriers 1..31
    localparam int DEC_PER_FRAME  = N_DATA_SYM * N_SC;   // 1488 decisions per frame

    // controller
    localparam int WINDOW    = 20000;       // samples per 1 ms window
    localparam int HOLD_MS   = 30;          // rho hold-off (windows)
    localparam int N_ENTRIES = 16;

    // word lengths
    localparam int PD_W   = 16;             // photodiode ADC
    localparam int PV_W   = 24;             // PV-current ADC
    localparam int ACC_W  = 31;             // 1 ms sum
    localparam int PSUM_W = 40;             // power sum
    localparam int L_W    = 22;             // log2, Q6.16
    localparam int D_W    = 24;             // log2 gain, Q7.16 signed
    localparam int K_W    = 5;              // table index, signed (-1 .. 15)
    localparam int FFT_W  = 24;             // FFT data
    localparam int TW_W   = 16;             // FFT twiddles
    localparam int EQ_W   = 18;             // H and Y after the block shift
    localparam int Z_W    = 37;             // equaliser output

    // constants
    localparam int SLICE_C = 41449;         // round(2/sqrt(10) * 2^16)
    localparam int CA      = 20724;         // round(2^16/sqrt(10))
endpackage
