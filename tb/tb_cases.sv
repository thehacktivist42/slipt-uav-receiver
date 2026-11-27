`timescale 1 ns / 1 ps
// ============================================================================
// tb_cases -- one simulation top per golden case, so no parameters have to be
// set in the simulator: in Vivado, pick e.g. tb_ctrl_flight as the simulation
// top and run all. Each wrapper only instantiates the bench with its case.
// ============================================================================

module tb_ctrl_step;  tb_controller #(.CASE("step"), .N(90)) u_tb ();  endmodule
module tb_ctrl_dip;  tb_controller #(.CASE("dip"), .N(70)) u_tb ();  endmodule
module tb_ctrl_ramp;  tb_controller #(.CASE("ramp"), .N(480)) u_tb ();  endmodule
module tb_ctrl_flight;  tb_controller #(.CASE("flight"), .N(40000)) u_tb ();  endmodule

module tb_fft_impulse;  tb_fft64 #(.CASE("impulse")) u_tb ();  endmodule
module tb_fft_tone;  tb_fft64 #(.CASE("tone")) u_tb ();  endmodule
module tb_fft_fullscale;  tb_fft64 #(.CASE("fullscale")) u_tb ();  endmodule
module tb_fft_dcmax;  tb_fft64 #(.CASE("dcmax")) u_tb ();  endmodule
module tb_fft_random;  tb_fft64 #(.CASE("random")) u_tb ();  endmodule

module tb_dp_strong;  tb_datapath #(.CASE("strong")) u_tb ();  endmodule
module tb_dp_edge0;  tb_datapath #(.CASE("edge0")) u_tb ();  endmodule
module tb_dp_edge8;  tb_datapath #(.CASE("edge8")) u_tb ();  endmodule
module tb_dp_clip;  tb_datapath #(.CASE("clip")) u_tb ();  endmodule
module tb_dp_lpf;  tb_datapath #(.CASE("lpf")) u_tb ();  endmodule
module tb_dp_big;  tb_datapath #(.CASE("big")) u_tb ();  endmodule
