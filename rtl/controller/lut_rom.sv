`timescale 1 ns / 1 ps
// ============================================================================
// lut_rom -- the 16-entry controller table and the 16 bin edges.
//   lut.mem   : 72-bit words {b[71:56], sigma[55:40], rho[39:24], O[23:0]}
//   edges.mem : 24-bit two's-complement log2 lower edges, Q7.16
// Three combinational read ports. The edges leave as one packed vector,
// edge j in bits [24*j +: 24].
// ============================================================================
module lut_rom
    import slipt_pkg::*;
#(
    parameter LUT_FILE   = "lut.mem",
    parameter EDGES_FILE = "edges.mem"
)(
    input  logic        [3:0]             k_o,        // entry whose O is needed
    input  logic        [3:0]             k_cmd,      // entry for (b, sigma)
    input  logic        [3:0]             k_rho,      // entry for rho
    output logic signed [D_W-1:0]         O,
    output logic        [15:0]            b_code,
    output logic        [15:0]            sigma_code,
    output logic        [15:0]            rho_code,
    output logic        [N_ENTRIES*D_W-1:0] edges
);
    (* rom_style = "distributed" *) logic [71:0]    lut  [0:N_ENTRIES-1];
    (* rom_style = "distributed" *) logic [D_W-1:0] edg  [0:N_ENTRIES-1];
    initial begin
        $readmemh(LUT_FILE, lut);
        $readmemh(EDGES_FILE, edg);
    end

    assign O          = $signed(lut[k_o][23:0]);
    assign b_code     = lut[k_cmd][71:56];
    assign sigma_code = lut[k_cmd][55:40];
    assign rho_code   = lut[k_rho][39:24];

    genvar j;
    generate
        for (j = 0; j < N_ENTRIES; j++) begin : g_edges
            assign edges[D_W*j +: D_W] = edg[j];
        end
    endgenerate
endmodule
