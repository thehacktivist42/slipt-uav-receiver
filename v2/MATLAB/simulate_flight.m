function F = simulate_flight(P)
% SIMULATE_FLIGHT  One randomised straight-line flight past the ground station
% through a drifting smoke plume (long-range SLIPT link). Returns true channel states, what the UAV's
% sensors measure (causal, noisy), and the optimal PV/photodiode split rho*.
U = @(r) r(1) + (r(2) - r(1)) * rand;

t = (0:P.dt:P.flight_time)';  N = numel(t);
v   = U([P.v_min P.v_max]);
alt = U(P.alt_range);
r0  = U(P.r0_range);
phi = 2 * pi * rand;
off = U(P.offset_range);
u   = -[cos(phi); sin(phi)];                 % heading towards the station
n   = [-sin(phi); cos(phi)];                 % lateral direction
start = r0 * [cos(phi); sin(phi)] + off * n;
xy  = start + u * (v * t');                  % 2 x N
pos = [xy; alt * ones(1, N)];                % 3 x N

% Plume placed somewhere along the path, drifting with the wind
s_p = U([0.3 0.7]) * v * P.flight_time;
pl.sigma_p = U(P.sigma_p_range);
c = start + u * s_p + n * (U([-1 1]) * pl.sigma_p);
pl.xc = c(1);  pl.yc = c(2);
pl.sigma_z = U(P.sigma_z_range);
pl.Cbg  = U(P.Cbg_range);
pl.Cmax = U(P.Cmax_range);
wdir = 2 * pi * rand;  pl.wind = U(P.wind_range) * [cos(wdir) sin(wdir)];
rh = U(P.RH_range);

% Rician fading, AR(1) correlated between samples
K = 10^(P.K_rician_dB / 10);  cf = P.fading_corr;
hs = zeros(N, 1);  hs(1) = (randn + 1i * randn) / sqrt(2);
for k = 2:N
    hs(k) = cf * hs(k-1) + sqrt(1 - cf^2) * (randn + 1i * randn) / sqrt(2);
end
h2 = abs(sqrt(K / (K + 1)) + sqrt(1 / (K + 1)) * hs).^2;   % E[|h|^2] = 1

% True channel along the flight
g_opt = zeros(N, 1);  d = zeros(N, 1);
for k = 1:N
    [g_opt(k), d(k)] = slipt_gain(pos(:, k), t(k), pl, rh, P);
end
g_rf   = rf_gain(d, h2, P);
Pr_opt = g_opt * P.P_opt_tx;          % received optical power (W)
pm_uav = plume_pm(pos(1,:)', pos(2,:)', pos(3,:)', t, pl);

% What the controller can measure at step k (causal):
%  local PM2.5 and RH now, PM2.5 P.hist_lag samples ago, GPS distance now, and
%  an optical channel-gain estimate that is P.gain_delay samples old
%  (pilot-based), all with sensor noise. Changing gain_delay or hist_lag does
%  not change any random draw, so the flights stay identical.
pm_meas = max(pm_uav .* (1 + P.pm_noise_rel * randn(N, 1)) + P.pm_noise_abs * randn(N, 1), 0);
rh_meas = min(max(rh + P.rh_noise_abs * randn(N, 1), 0), 1);
prev = max((1:N)' - P.gain_delay, 1);           % estimate is P.gain_delay samples old
gopt_db_meas = 10 * log10(g_opt(prev)) + P.gain_noise_dB * randn(N, 1);
pm_meas_hist = pm_meas(max((1:N)' - P.hist_lag, 1)); % same sensor, P.hist_lag samples ago

[rho_star, feasible] = optimal_rho(Pr_opt, P);
o = evaluate_allocation(rho_star, Pr_opt, P);
rf = rf_link(g_rf, P);

F = struct('t', t, 'pos', pos', 'd', d, 'pm_uav', pm_uav, 'rh', rh * ones(N, 1), ...
           'g_opt', g_opt, 'g_rf', g_rf, 'pm_meas', pm_meas, 'rh_meas', rh_meas, ...
           'Pr_opt', Pr_opt, 'gopt_db_meas', gopt_db_meas, 'pm_meas_hist', pm_meas_hist, ...
           'rho_star', rho_star, 'feasible', feasible, 'P_star', o.P_harv, 'R_star', o.R, ...
           'R_rf', rf.R, 'P_rf_harv', rf.P_harv, ...
           'plume', pl, 'v', v);
end
