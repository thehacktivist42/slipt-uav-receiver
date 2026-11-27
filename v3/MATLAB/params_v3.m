% =========================================================================
% params_v3.m  --  v2 physics + FAST optical fading and a 10 ms decision delay
% =========================================================================
% Runs params_v2 (all slow physics: smog, humidity, geometry, rate model),
% then adds the v3 items and rewrites ../data/params.json.
%
% Why pointing jitter: a 11 cm receiver averages turbulence scintillation out
% (aperture-averaging factor 0.008-0.028 at 0.4-1.2 km, 1% fade <= 1.8 dB), while
% residual beam-pointing error from UAV hover/vibration and tracking lag moves
% the spot across a ~1 m beam at a few Hz and causes deep fades. Both are modelled.
% =========================================================================
params_v2;

% ---------------- Fast time base -------------------------------------------
P.dt_fast    = 1e-3;     % [design] controller update period (s)
P.snap_time  = 2.0;      % [design] length of one simulated snapshot (s)
P.n_snaps    = 150;      % [design] snapshots (each at a random position / smoke state)
P.horizon    = 10;       % [cite]   samples between decision and effect: liquid-crystal
                         %          variable beam splitters switch in ~10 ms -- VERIFY for your part
P.lags       = [1 2 4 8 16];   % ms of received-power history the controllers see

% ---------------- Pointing jitter (dominant fast fade) ----------------------
% Residual pointing error per axis = damped oscillator (AR(2)) in angle;
% displacement at the UAV = d * angle; loss = exp(-2 r^2 / w^2) for a Gaussian beam.
P.jit_f0_range    = [1 5];       % [cite]   dominant UAV hover/vibration band (Hz)
P.jit_zeta_range  = [0.1 0.4];   % [design] damping ratio
P.jit_sigma_range = [0.1 0.6];   % [design] residual pointing error, mrad (1 sigma per axis)

% ---------------- Turbulence (minor, aperture-averaged) ---------------------
P.Cn2_range    = [5e-15 5e-14];  % [cite] m^-2/3, near-ground to moderate
P.vperp_range  = [1 5];          % [design] transverse wind (m/s): coherence = sqrt(L/k)/v

% ---------------- Sensors ----------------------------------------------------
P.pmeas_noise_dB = 0.2;          % received-power measurement noise (dB)
P.qpd_noise      = 0.03;         % quadrant-photodiode spot offset noise (units of w)

% ---------------- Inputs (7) and fixed TTFS ranges ---------------------------
% s_p1: received power 1 ms ago (absolute); s_dp<k>: change over the last k ms;
% s_qx, s_qy: QPD spot offset 1 ms ago, in beam radii.
P.features     = {'s_p1', 's_dp2', 's_dp4', 's_dp8', 's_dp16', 's_qx', 's_qy'};
P.norm.p_dBm   = [-45 15];
P.norm.dp_dB   = [-8 8];
P.norm.qpd     = [-1.5 1.5];

here = fileparts(mfilename('fullpath'));  if isempty(here), here = pwd; end
fid = fopen(fullfile(here, '..', 'data', 'params.json'), 'w');
fprintf(fid, '%s', jsonencode(P));  fclose(fid);
