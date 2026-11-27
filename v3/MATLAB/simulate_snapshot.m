function S = simulate_snapshot(P)
% SIMULATE_SNAPSHOT  P.snap_time seconds at 1 ms resolution, at a random
% position 0.4-1.2 km from the station, with a random smoke/humidity state.
% Slow part (geometry + smog) from the v2 model; fast part = pointing jitter
% x turbulence. Returns true received power and what the UAV can measure.
U = @(r) r(1) + (r(2) - r(1)) * rand;
N = round(P.snap_time / P.dt_fast);  t = (0:N-1)' * P.dt_fast;

% --- slow state (same distributions as the v2 flights)
r0 = U(P.r0_range);  phi = 2 * pi * rand;  alt = U(P.alt_range);
p_start = [r0 * cos(phi); r0 * sin(phi); alt];
hd = 2 * pi * rand;  v = U([P.v_min P.v_max]);
p_end = p_start + [v * P.snap_time * [cos(hd); sin(hd)]; 0];
pl.sigma_p = U(P.sigma_p_range);  pl.sigma_z = U(P.sigma_z_range);
pl.Cbg = U(P.Cbg_range);  pl.Cmax = U(P.Cmax_range);
frac = U([0.1 0.9]);  off = U([-1 1]) * pl.sigma_p;        % plume near the beam path
nrm = [-sin(phi); cos(phi)];
c = frac * p_start(1:2) + off * nrm;  pl.xc = c(1);  pl.yc = c(2);
if rand < 0.3, pl.Cmax = 0; end                            % some snapshots in clean air
wdir = 2 * pi * rand;  pl.wind = U(P.wind_range) * [cos(wdir) sin(wdir)];
rh = U(P.RH_range);
[g_a, d_a] = slipt_gain(p_start, 0, pl, rh, P);
[g_b, d_b] = slipt_gain(p_end, P.snap_time, pl, rh, P);
u  = t / t(end);
g0 = 10 .^ ((1 - u) * log10(g_a) + u * log10(g_b));       % slow gain, log-interpolated
d  = (1 - u) * d_a + u * d_b;
w  = P.w0 + P.theta_div * d / 2;                           % beam radius at the UAV

% --- fast part
f0 = U(P.jit_f0_range);  ze = U(P.jit_zeta_range);  sj = U(P.jit_sigma_range) * 1e-3;
ex = ar2_process(N, f0, ze, P.dt_fast, sj) .* d;          % metres at the UAV
ey = ar2_process(N, f0 * U([0.8 1.25]), ze, P.dt_fast, sj) .* d;
av = sqrt(pi) * sqrt(P.A_r / pi) ./ (sqrt(2) * w);          % Farid & Hranilovic 2007
weq2 = w.^2 .* sqrt(pi) .* erf(av) ./ (2 * av .* exp(-av.^2)); % equivalent beam width^2
hp = exp(-2 * (ex.^2 + ey.^2) ./ weq2);                       % on-axis A0 is already in g0
I  = turbulence_fading(N, mean(d), P);
Pr = P.P_opt_tx * g0 .* hp .* I;

% --- measurements (each available 1 ms later)
p_meas = 10 * log10(Pr / 1e-3) + P.pmeas_noise_dB * randn(N, 1);
qx = ex ./ w + P.qpd_noise * randn(N, 1);
qy = ey ./ w + P.qpd_noise * randn(N, 1);

S = struct('t', t, 'd', d, 'w', w, 'g0', g0, 'hp', hp, 'I', I, 'Pr', Pr, ...
           'p_meas', p_meas, 'qx', qx, 'qy', qy, 'f0', f0, 'sigma_mrad', sj * 1e3, ...
           'pm_max', pl.Cbg + pl.Cmax, 'rh', rh);
end
