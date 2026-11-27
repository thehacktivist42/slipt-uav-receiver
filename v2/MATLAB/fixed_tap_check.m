% FIXED_TAP_CHECK  Fixed photodiode tap versus adaptive split rho* on simulated flights.
% Uses the slow-channel model of params_v2.m (fitted smog model). Run from v2/MATLAB.
% Result 26 Nov 2026 (60 flights, seed 7, C_max 150-1500): unavoidable outage 3.7% of samples;
% tap 1%: energy 99.22% of adaptive, avoidable outage 51.96% of all samples (54% of feasible ones);
% tap 20%: energy 79.02%, avoidable outage 11.23% (11.7% of feasible ones).
clear; close all;
params_v2; Pid = min_id_power(P);
rand('seed', 7); randn('seed', 7);
N = 60; taps = [0.01 0.02 0.05 0.10 0.20];
Eopt = 0; Efix = zeros(size(taps)); nsamp = 0; nunav = 0; navoid = zeros(size(taps));
for k = 1:N
  F = simulate_flight(P);
  pr = F.Pr_opt(:); feas = F.feasible(:);
  o = evaluate_allocation(F.rho_star(:)', pr', P); Eopt = Eopt + sum(o.P_harv);
  nsamp = nsamp + numel(pr); nunav = nunav + sum(~feas);
  for j = 1:numel(taps)
    of = evaluate_allocation((1 - taps(j)) * ones(1, numel(pr)), pr', P);
    Efix(j) = Efix(j) + sum(of.P_harv);
    navoid(j) = navoid(j) + sum(feas & (taps(j) * pr < Pid));
  end
end
printf('%d flights, %d samples; unavoidable optical outage %.1f %% of samples\n', N, nsamp, 100*nunav/nsamp);
printf('adaptive rho*: energy 100 %%, avoidable outage 0 %%\n');
for j = 1:numel(taps)
  printf('fixed tap %4.0f %%: energy %6.2f %% of adaptive, avoidable outage %5.2f %% of samples\n', 100*taps(j), 100*Efix(j)/Eopt, 100*navoid(j)/nsamp);
end
