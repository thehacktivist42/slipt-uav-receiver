# ============================================================================
# create_project.tcl -- Vivado project for the SLIPT receiver (XC7A35T-1CPG236).
#
#   Vivado Tcl console:   cd <repo>/vivado ; source create_project.tcl
#   or batch mode:        vivado -mode batch -source vivado/create_project.tcl
#
# Creates vivado/build/slipt_rx.xpr with
#   * the RTL (rtl/common, rtl/controller, rtl/datapath, rtl/top) and the FFT
#     (only rtl/fft/fft_pipelined.sv is added: it `includes its submodules)
#   * the ROM files of rtl/mem as Memory Initialization Files
#   * the testbenches of tb/ (simulation top: tb_ctrl_step)
#   * the 100 MHz clock constraint; synthesis out of context (the receiver has
#     far more ports than the CPG236 package has pins)
# and defines two helper commands for the Tcl console:
#   run_tb tb_ctrl_flight      simulate one testbench top to the end
#   run_all_tbs                simulate all 18 testbench tops one after another
# ============================================================================
set root     [file normalize [file join [file dirname [info script]] ..]]
set proj_dir [file join $root vivado build]

create_project slipt_rx $proj_dir -part xc7a35tcpg236-1 -force
set_property target_language Verilog [current_project]
set_property simulator_language Mixed [current_project]

# --- vector path for the testbenches (tb/vec_dir.svh is generated, not in git)
set fh [open [file join $root tb vec_dir.svh] w]
puts $fh "`define VEC_DIR_PATH \"$root/golden/vectors/\""
close $fh

# --- design sources -----------------------------------------------------------
add_files -norecurse -fileset sources_1 [list \
    $root/rtl/common/slipt_pkg.sv \
    $root/rtl/common/lod.sv \
    $root/rtl/common/sample_enable.sv \
    $root/rtl/common/ms_timer.sv \
    $root/rtl/common/memory_bank.sv \
    $root/rtl/fft/fft_pipelined.sv \
    {*}[glob $root/rtl/controller/*.sv] \
    {*}[glob $root/rtl/datapath/*.sv] \
    $root/rtl/top/slipt_rx_top.sv ]
set_property include_dirs [list $root/rtl/fft $root/rtl/fft/submodules] [get_filesets sources_1]

# ROM contents: lut.mem, edges.mem, logtab.mem, train_signs.mem, twiddles_*.hex
add_files -norecurse -fileset sources_1 [glob $root/rtl/mem/*]
foreach f [get_files -of_objects [get_filesets sources_1] -filter {NAME =~ "*.hex" || NAME =~ "*.mem"}] {
    set_property file_type {Memory Initialization Files} $f
}
set_property top slipt_rx_top [get_filesets sources_1]

# --- constraints and out-of-context synthesis -----------------------------------
add_files -norecurse -fileset constrs_1 $root/constraints/timing.xdc
set_property -name {STEPS.SYNTH_DESIGN.ARGS.MORE OPTIONS} -value {-mode out_of_context} \
    -objects [get_runs synth_1]

# --- simulation sources ------------------------------------------------------------
add_files -norecurse -fileset sim_1 [glob $root/tb/tb_*.sv]
add_files -norecurse -fileset sim_1 [list $root/tb/tb_utils.svh $root/tb/vec_dir.svh]
set_property file_type {Verilog Header} [get_files -of_objects [get_filesets sim_1] *.svh]
set_property include_dirs [list $root/tb $root/rtl/fft $root/rtl/fft/submodules] [get_filesets sim_1]
set_property top tb_ctrl_step [get_filesets sim_1]
set_property top_lib xil_defaultlib [get_filesets sim_1]
set_property -name {xsim.simulate.runtime} -value {all} -objects [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1

# fft_top reads twiddles_real.hex / twiddles_imag.hex from the simulation run
# directory. Vivado copies Memory Initialization Files there; copy them as well
# in case it does not.
set xsim_dir [file join $proj_dir slipt_rx.sim sim_1 behav xsim]
file mkdir $xsim_dir
foreach f [glob $root/rtl/mem/twiddles_*.hex] { file copy -force $f $xsim_dir }

# --- helpers ---------------------------------------------------------------------
proc run_tb {top} {
    catch {close_sim -force}
    set_property top $top [get_filesets sim_1]
    launch_simulation
    run all
}

proc run_all_tbs {} {
    set tops {tb_dc_accumulator tb_log2_unit
              tb_ctrl_step tb_ctrl_dip tb_ctrl_ramp tb_ctrl_flight
              tb_fft_impulse tb_fft_tone tb_fft_fullscale tb_fft_dcmax tb_fft_random
              tb_dp_strong tb_dp_edge0 tb_dp_edge8 tb_dp_clip tb_dp_lpf tb_dp_big
              tb_chain}
    foreach t $tops { puts "===== $t =====" ; run_tb $t }
    catch {close_sim -force}
}

puts "Project created: $proj_dir/slipt_rx.xpr"
puts "Simulate one bench:  run_tb tb_ctrl_flight      all benches: run_all_tbs"
