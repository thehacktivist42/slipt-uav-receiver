`timescale 1 ns / 1 ps
// ============================================================================
// lod -- leading-one detector: position of the highest set bit of x.
// zero = 1 when x == 0 (pos is then 0). "bitlen(x)" of SPEC.md = pos + 1.
// Purely combinational.
// ============================================================================
module lod #(
    parameter int W = 40
)(
    input  logic [W-1:0]         x,
    output logic [$clog2(W)-1:0] pos,
    output logic                 zero
);
    localparam int PW = $clog2(W);

    always_comb begin
        pos = '0;
        for (int i = 0; i < W; i++)
            if (x[i]) pos = PW'(i);           // the highest set bit is assigned last
        zero = (x == '0);
    end
endmodule
