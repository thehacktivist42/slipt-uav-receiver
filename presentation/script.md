# Script: Final Presentation (about 14 minutes)

Speaking rate assumed: about 140 words per minute. Times are cumulative.

## Slide 1 — Title (0:00–0:20)
Good morning. I am Harivansh Mehta, and this is the final presentation of my project, carried out under Prof. Sainath Bitragunta. The project began as a spiking neuro-fuzzy controller for a hybrid SLIPT and SWIPT UAV. By the end it had become an FPGA-based, smog-aware SLIPT receiver with a power-splitting controller. This talk explains why it changed and what the results were.

## Slide 2 — Outline (0:20–0:35)
I will first recall where the project stood at the mid-semester evaluation, and list what changed. Then I will cover the smog channel model, the transceiver and its optimisation, the controller benchmark, and the FPGA receiver. I will finish with conclusions and future work.

## Slide 3 — Recap: mid-semester status (0:35–1:10)
At the mid-semester evaluation, the split ratio rho divided power between an optical harvester and an RF harvester. Visibility was computed from PM2.5 alone, with assumed constants and no humidity. The target rho came from a softmax of the two harvested powers. ANFIS and a spiking network were trained to follow that target, and the spiking network was quantised to 8 bits. Benchmarking, a fixed-point study and the RTL were all left as future work.

## Slide 4 — What changed (1:10–2:10)
This table summarises the changes. First, the RF path. At 5.8 GHz over 0.4 to 1.2 kilometres, the received RF power is only nanowatts, which is too little to harvest. So RF is now used only as a command link. The split rho now divides the received light between a PV cell, for power, and a photodiode, for data. Second, the smog model now includes humidity, is fitted to four winters of Delhi data, and is added up along the beam. Third, the softmax target was replaced by a proper optimisation: maximise harvested power subject to a minimum data rate. The transmitter now uses DCO-OFDM with an adjustable bias and modulation depth. Fourth, the controller became a 16-entry lookup table. The benchmark showed that the learned controllers did no better. Finally, the full receiver was written in RTL, checked bit by bit, and implemented in Vivado.

## Slide 5 — Problem and system (2:10–2:45)
A ground station powers a UAV with an 850 nanometre laser that also carries its data. In a Delhi winter, the extinction depends on both PM2.5 and humidity, because smoke particles take up water and grow. A link with fixed settings either wastes power in clean air or loses the data link in smog. In this system, the UAV's FPGA demodulates the data and estimates the received power. Every millisecond it sets the split rho and sends the bias and depth back over the RF link.

## Slide 6 — Smog extinction model (2:45–3:35)
The extinction at 550 nanometres is the dry mass extinction Q-ext, times a humidity growth term, times the PM2.5 concentration, plus Rayleigh scattering. The growth term, one minus RH to the power minus g, equals one in dry air and rises quickly as the air approaches saturation. Fitting to Delhi gives Q-ext of 12.2 square metres per gram and g of 0.25. The Kim model converts the extinction to the laser wavelength of 850 nanometres. The smoke is a Gaussian plume drifting with the wind. The beam crosses smoke on its way to the UAV, so the extinction is added up at 40 points along the path, not just taken at the UAV.

## Slide 7 — Validation (3:35–4:20)
For the fit, I used visibility, temperature and dew point from the Delhi airport weather reports, and hourly PM2.5 from the CPCB station at the same airport. Night hours, fog and rain were removed, leaving 3006 daytime hours. I trained on three winters and tested on the fourth. On the test winter, the median visibility error is 18.5 percent, with an R-squared of 0.70 for log visibility. The right-hand plot shows the remaining weakness: at high humidity the model overestimates visibility by 13 to 23 percent.

## Slide 8 — Received power and fast fading (4:20–5:00)
The received power is the transmit power times the optics efficiencies, the smog transmittance, the share of the beam caught by the aperture, the pointing loss and turbulence. The aperture and pointing terms use Farid's formula. Pointing jitter is modelled as a damped oscillation of 1 to 5 hertz. Turbulence is log-normal, but aperture averaging reduces it by a factor of 36 to 130, so pointing jitter is the main fast-fading term. Smog and geometry change every 20 milliseconds, and jitter every millisecond.

## Slide 9 — Humidity changes where the link fails (5:00–5:30)
These surfaces show the received power and the best split against range and PM2.5. At 60 percent humidity, a 1 kilometre link fails above about 450 micrograms per cubic metre. At 95 percent, it fails at 270. At every distance, humidity lowers the failure concentration by a factor of about 1.7.

## Slide 10 — DCO-OFDM transceiver (5:30–6:15)
The laser output is the bias plus the OFDM signal, clipped between zero and the peak power. By the Bussgang theorem, clipping scales the signal by K and adds clipping noise. The PV cell receives a fraction rho of the light and the photodiode the rest. The PV cell follows a logarithmic harvesting model. The photodiode SNR includes shot, thermal and clipping noise. Because the signal is real, it uses half the sample rate. The splitter is a liquid-crystal retarder with a polarising beam splitter. It switches in 0.69 milliseconds in one direction and 28 in the other.

## Slide 11 — Optimisation to lookup table (6:15–7:05)
For each channel state, we maximise the harvested power over the bias, the depth and the split, subject to a minimum rate. A higher bias gives more power but more clipping. A larger rho gives the PV cell more light and the data less. For a fixed bias and depth, the rate constraint is a quadratic in the photodiode share, so the best split has a closed form. The key point is that the solution depends on the channel only through the gain h. So it can be solved offline and stored in a table indexed by the measured gain. With 2 watts peak, 20 megahertz and 50 megabits per second, sixteen equal bins reach 99.6 percent of the optimal energy.

## Slide 12 — Variable splitter vs fixed tap (7:05–7:35)
The table, shown dashed, follows the joint optimum closely. A cheaper design would send a fixed share of light to the photodiode. Since the SNR depends on u and h only through their product, a fixed tap u loses 10 log of one over u decibels of range: 20 dB for a 1 percent tap. So the split has to be adjustable.

## Slide 13 — Example flight (7:35–8:05)
This is one simulated flight. As the UAV enters the plume, the received power falls. Below the photodiode minimum the link is in outage, and all the light goes to the PV cell. Otherwise the best split gives the photodiode just enough light for the rate and harvests the rest. One 40-second flight takes about 21 milliseconds to simulate in MATLAB.

## Slide 14 — Benchmark, Scenario I (8:05–9:05)
To compare controllers, each one sees only past, noisy measurements and is scored on the true power. Energy is a percentage of the optimum on the same flight, and is counted only while the rate is met. So a controller cannot gain by giving up the data link. In Scenario I, with slow smog changes, the 16-entry table reaches 94.3 percent energy with about 2 percent outage. The Q-network and the spiking network reach only about 81 percent. ANFIS has almost no outages, but only because it sends more light to the photodiode and harvests 67.5 percent. This is the main reason the spiking and neuro-fuzzy controllers were not kept.

## Slide 15 — Scenarios II and III (9:05–9:55)
In Scenario II, the gain estimate is 200 or 500 milliseconds old. The table loses only 0.2 percent. The spiking network gains some energy, but its outage rises to 8 percent. In Scenario III, fast pointing jitter is added and each decision takes effect 10 milliseconds later, so the controller has to predict the channel. Prediction barely helps. The table and the predictors harvest about 90 to 93 percent but miss the rate about 9 percent of the time. The learned controllers cut outages only by giving up energy. No controller copes well with this delay.

## Slide 16 — FPGA receiver (9:55–10:50)
This is the receiver on the FPGA. It runs from one 100 megahertz clock, with a 16-bit ADC sample every five clocks. The top row is the data path. It removes the cyclic prefix and runs a 64-point FFT, my own radix-2 single-path delay feedback design, used unchanged. Then come the channel estimate, the equaliser and the 16-QAM slicer. Subcarriers 1 to 31 carry data, which gives 31 megabits per second. The bottom row is the controller path. It sums the photodiode samples over each millisecond, adds the PV current, and takes log2 of the received power with a leading-one detector and a small table. That index reads the 16-entry table, and an update policy with a hold-off issues the commands.

## Slide 17 — Verification (10:50–11:40)
Every block has a bit-exact fixed-point model in Python. Each block had to match its test vectors with zero mismatches before the blocks were joined. The RTL was simulated in Icarus Verilog: all 18 testbenches pass, and the full receiver matches the model over a 10 millisecond run. It was then synthesised and implemented in Vivado 2026.2. In closed loop on a test flight, the controller reached 95.8 percent of the optimal energy and changed the split eight times. On the right, the fixed-point BER matches the floating-point receiver from 8 to 22 dB. At the 14.9 dB design SNR the uncoded BER is about one percent, so forward error correction will be needed.

## Slide 18 — Implementation results (11:40–12:30)
On the Artix-7 XC7A35T, the design meets timing at 100 megahertz with 0.571 nanoseconds of slack, after the channel estimator was pipelined. That corresponds to about 106 megahertz. It uses 35 percent of the LUTs and 51 percent of the DSP slices. The FFT and the channel estimator take most of this. The controller path uses 539 LUTs, no DSP slices and about one milliwatt. Its decision is ready 90 nanoseconds after each one-millisecond window. Total on-chip power is about 0.27 watts.

## Slide 19 — Conclusions (12:30–13:20)
There are four conclusions. First, humidity matters: on Delhi data, the PM2.5 that breaks a sub-kilometre link drops by about 1.7 times from a dry to a humid day. Second, a learned controller is not needed: a 16-entry table harvested more energy than every learned controller tested. Third, the split must be variable, since a fixed tap costs range. Fourth, hardware is not the bottleneck. The controller is almost free and decides in 90 nanoseconds. The limit is the delay before a decision takes effect.

## Slide 20 — Limitations and future work (13:20–13:55)
For future work, the humidity growth should be fitted separately for biomass-burning periods. Pointing jitter needs better channel prediction or a faster command link. The receiver still assumes aligned frames and has no error correction. The power figures use default switching activity. Finally, a ground station and splitter are needed to test the whole loop on hardware.

## Slide 21 — References (13:55–14:00)
These are the main references used.

## Slide 22 — Thank you (14:00–14:10)
The code and RTL are on GitHub. Thank you for listening.
