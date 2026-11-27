% LINK_BUDGET_REPORT  Prints a dB link budget for the paper (clear air vs smoke).
clear; clc; params_v2;
pl_clear = struct('xc', 1e9, 'yc', 0, 'sigma_p', 1, 'sigma_z', 1, 'Cbg', 150, 'Cmax', 0, 'wind', [0 0]);
fprintf('%8s %8s %6s | %9s %9s %9s %9s | %9s %9s\n', 'd (m)', 'PM', 'RH', 'geo(dB)', 'atm(dB)', 'Pr(dBm)', 'rho*', 'RF Pr', 'RF Mbps');
for d = [300 800 1200]
  for c = [150 1500 4000]
    for rh = [0.6 0.95]
      pl = pl_clear;  pl.Cbg = c;            % uniform PM along the path
      pos = [d; 0; 80];
      [g, dd] = slipt_gain(pos, 0, pl, rh, P);
      w = P.w0 + P.theta_div * dd / 2;  geo = erf(sqrt(pi) * sqrt(P.A_r / pi) / (sqrt(2) * w))^2;
      atm = g / (P.eta_t * P.eta_r * geo);
      Pr = g * P.P_opt_tx;
      [rs, ok] = optimal_rho(Pr, P);
      rf = rf_link(rf_gain(dd, 1, P), P);
      tag = ''; if ~ok, tag = ' (outage)'; end
      fprintf('%8.0f %8.0f %6.2f | %9.1f %9.1f %9.1f %9.3f | %9.1f %9.0f%s\n', dd, c, rh, ...
              10*log10(geo), 10*log10(atm), 10*log10(Pr/1e-3), rs, 10*log10(rf.Pr/1e-3), rf.R/1e6, tag);
    end
  end
end
fprintf('\nMinimum photodiode power for R_min = %.0f Mbps: %.2f dBm\n', P.R_min/1e6, 10*log10(min_id_power(P)/1e-3));
