% =========================================================================
% params_v2.m  --  SINGLE SOURCE OF TRUTH for every number in the project
% =========================================================================
% All quantities are SI (W, m, s, Hz) unless the name says otherwise.
% Every value is tagged:  [cite]  = take from the named source (verify!)
%                         [design] = our design choice (sweep it in the paper)
%                         [placeholder] = replace with a fit to a real datasheet
% Running this script creates the struct P and writes ../data/params.json,
% which the Python side reads, so MATLAB and Python can never disagree.
% =========================================================================

P = struct();

% ---------------- Decision variable ----------------------------------------
% rho = fraction of the RECEIVED optical power sent to the PV cell (energy);
% 1-rho goes to the data photodiode. Maximise harvested power subject to the
% optical data rate R_opt >= R_min. If no rho can meet R_min the optical link
% is in outage: rho* = 1 (harvest everything) and data falls back to RF.
P.rho_grid      = 0:0.001:1; % only used to cross-check the closed-form rho*

% ---------------- Geometry & timing --------------------------------------
P.station_height = 2.0;    % [design] height of ground transmitters (m)
P.dt            = 0.02;    % [design] sensor update period T_sample (s) = delta_d / v_max
P.delta_d       = 0.10;    % [design] spatial resolution (m)
P.v_min         = 3.0;     % [design] UAV speed range (m/s); v_max*dt = delta_d
P.v_max         = 5.0;
P.flight_time   = 40.0;    % [design] seconds per simulated flight
P.alt_range     = [50 120]; % [design] UAV altitude range (m)
P.r0_range      = [400 1200]; % [design] starting horizontal distance from station (m)
P.offset_range  = [-100 100]; % [design] lateral offset of the straight path (m)

% ---------------- Atmosphere: PM2.5 + humidity ---------------------------
% b_ext(550 nm) = Q_ext * f(RH) * PM2.5 + b_rayleigh
% Q_ext is the DRY mass extinction efficiency (m^2/g); b_ext uses 1e-3*Q_ext
% to convert m^2/g x ug/m^3 to km^-1. Q_ext and g_hygro are fitted to Delhi
% airport visibility + CPCB PM2.5 + METAR RH by ../../validation/fit_visibility.py
% (daytime hours, IGI Airport, winters 2022-23 .. 2025-26, 3006 h, robust fit on all
% four winters; 95% day-block bootstrap intervals in brackets). This is an EFFECTIVE
% visibility-based value: it also absorbs coarse particles and any bias of the
% observer-reported visibility. Held-out test (fit 2022-25, test 2025-26): R^2(ln V) = 0.70.
P.Q_ext         = 12.2;    % [fit]  m^2/g, dry   [11.7, 12.8]
P.g_hygro       = 0.25;    % [fit]  f(RH) = (1-RH)^(-g_hygro)   [0.20, 0.30]  (Kasten/Hanel form)
P.RH_cap        = 0.98;    % keep f(RH) finite
P.b_rayleigh    = 0.0115;  % [cite]   km^-1, air at 550 nm, 288.15 K, 1013.25 hPa
                           %          (Bodhaine et al. 1999 cross-section x Loschmidt number)
P.koschmieder   = 3.912;   % -ln(0.02)
P.n_path        = 40;      % points used to integrate extinction along the beam

% Plume (Gaussian in x-y, Gaussian in z, drifting with the wind)
P.Cbg_range     = [50 300];    % [cite-ish] Delhi winter background PM2.5 (ug/m^3)
P.Cmax_range    = [150 1500];  % [design] peak excess PM2.5 inside fresh smoke (ug/m^3);
                               % lowered 26 Nov 2026 so peaks straddle the fitted outage threshold
P.sigma_p_range = [50 150];    % [design] horizontal plume spread (m)
P.sigma_z_range = [50 150];    % [design] vertical plume spread (m)
P.wind_range    = [0 2];       % [design] plume drift speed (m/s)
P.RH_range      = [0.50 0.97]; % [design] relative humidity per flight

% ---------------- Optical (SLIPT) link -----------------------------------
P.P_opt_tx      = 1.0;     % [design] laser optical output power (W), fixed
P.lambda_opt    = 850;     % nm
P.eta_t         = 0.9;     % transmitter optics efficiency
P.eta_r         = 0.9;     % receiver optics efficiency
P.A_r           = 0.01;    % [design] PV receiver area (m^2)
P.w0            = 0.01;    % [design] beam radius at the aperture (m)
P.theta_div     = 0.002;   % [design] FULL divergence angle (rad); w(d) = w0 + theta*d/2
                           %          (needs active beam tracking on the UAV)
% Data on the optical link: AC component of the photocurrent
P.resp          = 0.5;     % [cite]   photodiode responsivity (A/W)
P.mod_index     = 0.5;     % [design] modulation index
P.B_opt         = 20e6;    % [design] optical data bandwidth (Hz)
P.R_load        = 50;      % [design] TIA / load resistance (ohm)
P.T_kelvin      = 300;
% PV harvester (paper eq. 7): P_EH = F * I_DC * V_t * ln(1 + I_DC/I_0), I_DC = pv_resp * P_pv
% F and I_0 as in Diamantoulakis & Karagiannidis, GLOBECOM 2017; V_t = k_B T / q.
P.pv_resp       = 0.5;     % [design] PV responsivity at 850 nm (A/W)
P.pv_F          = 0.75;    % [cite]   fill factor
P.pv_I0         = 1e-9;    % [cite]   dark saturation current (A)
P.pv_Vt         = 1.380649e-23 * P.T_kelvin / 1.602176634e-19;   % thermal voltage (V), 25.9 mV

% ---------------- RF (SWIPT) fallback link -------------------------------
P.P_rf_tx       = 0.4;     % [cite]   = EIRP_max / Gt  (36 dBm EIRP, 10 dBi antenna)
P.EIRP_max      = 4.0;     % [cite]   36 dBm: 5725-5875 MHz, G.S.R. 1048(E) (2018) + TEC 38020:2021
                           %          (30 dBm conducted for <= 6 dBi, reduced dB-for-dB above)
P.f_rf          = 5.8e9;   % Hz
P.c             = 3e8;
P.Gt            = 10;      % [design] 10 dBi ground antenna  ->  P_rf_tx <= EIRP_max/Gt
P.Gr            = 10;      % [design] 10 dBi UAV patch array
P.alpha_pl      = 2.0;     % [cite]   LoS air-to-ground path-loss exponent
P.d0            = 1.0;     % reference distance (m)
P.K_rician_dB   = 10;      % [cite]   Rician K-factor (Khuwaja et al. survey)
P.fading_corr   = 0.9;     % [design] AR(1) correlation of fading between 20 ms samples
P.theta_ID      = 0.5;     % [design] RF receiver power-split to info decoding
P.B_rf          = 20e6;    % Hz
P.NF_dB         = 5;       % receiver noise figure
% Rectenna: efficiency-vs-input-power logistic (datasheet style)
P.rect_eta_max  = 0.50;    % [placeholder] peak RF->DC efficiency
P.rect_P50_dBm  = -15;     % [placeholder] input power at half of peak efficiency
P.rect_w_dB     = 3;       % [placeholder] steepness of the efficiency roll-off

% ---------------- Requirements --------------------------------------------
P.R_min         = 150e6;   % [design] minimum OPTICAL downlink rate (bit/s)
P.R_min_rf      = 1e6;     % [design] rate the RF fallback must give for command & control

% ---------------- Sensors (what the controller can actually measure) ------
P.pm_noise_rel  = 0.10;    % [cite]   low-cost PM2.5 sensor: +-10 % ...
P.pm_noise_abs  = 5;       %          ... + 5 ug/m^3
P.rh_noise_abs  = 0.02;    % RH sensor noise
P.gain_noise_dB = 0.5;     % pilot-based channel-gain estimation error (dB)
P.gain_delay    = 1;       % [design] age of the gain estimate, in samples (1 = 20 ms).
                           %          Staleness experiment: 1, 10 (200 ms), 25 (500 ms)
P.hist_lag      = 10;      % [design] the controller also gets PM2.5 from this many samples
                           %          ago (200 ms), so it can see whether smoke is thickening

% ---------------- Fixed normalisation ranges for TTFS (hardware constants)
P.norm.pm_log10 = [1 4];        % 10 .. 10000 ug/m^3, log domain
P.norm.rh       = [0.3 1.0];
P.norm.dist     = [0 1500];     % m
P.norm.gopt_dB  = [-70 -15];    % optical channel gain estimate (dB)
% (the PM2.5 history input uses P.norm.pm_log10 as well)

% ---------------- TTFS / SNN timing ---------------------------------------
P.T_max         = 15;      % 4-bit counter: spike ticks 0..15 -> 16 levels
P.n_extra_ticks = 4;       % ticks after T_max so late spikes can propagate

% ---------------- Dataset ---------------------------------------------------
P.n_flights     = 150;     % [design] number of simulated flights
P.split         = [0.70 0.15 0.15]; % train / val / test, split BY FLIGHT
P.seed          = 2026;

% ---------------- Write JSON for Python -------------------------------------
here = fileparts(mfilename('fullpath'));
if isempty(here), here = pwd; end
data_dir = fullfile(here, '..', 'data');
if ~exist(data_dir, 'dir'), mkdir(data_dir); end
fid = fopen(fullfile(data_dir, 'params.json'), 'w');
fprintf(fid, '%s', jsonencode(P));
fclose(fid);
