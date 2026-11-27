function write_dataset(P, out_file)
% WRITE_DATASET  Simulate P.n_flights randomised flights and write them to CSV.
% Split is done BY FLIGHT (whole flights go to train/val/test).
% The RNG is reset from P.seed, so two calls that differ only in sensor
% timing (gain_delay, hist_lag) produce exactly the same flights.
rng(P.seed);
perm = randperm(P.n_flights);
n_tr = round(P.split(1) * P.n_flights);
n_va = round(P.split(2) * P.n_flights);
split_of = zeros(1, P.n_flights);
split_of(perm(n_tr+1:n_tr+n_va)) = 1;             % 1 = validation
split_of(perm(n_tr+n_va+1:end))  = 2;             % 2 = test (rest = 0, train)

% New columns go at the END so older scripts' column numbers stay valid
cols = {'flight','split','t','x','y','z','d','pm_uav','rh','g_opt','g_rf','Pr_opt', ...
        'pm_meas','rh_meas','gopt_db_meas', ...
        's_pm','s_rh','s_d','s_gopt','rho_star','feasible','P_star','R_star','R_rf','P_rf_harv', ...
        'pm_meas_hist','s_pmh'};
fid = fopen(out_file, 'w');
fprintf(fid, '%s\n', strjoin(cols, ','));
fmt = [repmat('%.10g,', 1, numel(cols) - 1) '%.10g\n'];

summary = zeros(P.n_flights, 5);
for f = 1:P.n_flights
    F = simulate_flight(P);
    S = encode_ttfs(F, P);
    N = numel(F.t);
    M = [f * ones(N,1), split_of(f) * ones(N,1), F.t, F.pos, F.d, F.pm_uav, F.rh, ...
         F.g_opt, F.g_rf, F.Pr_opt, F.pm_meas, F.rh_meas, F.gopt_db_meas, ...
         S(:, 1:4), F.rho_star, F.feasible, F.P_star, F.R_star, F.R_rf, F.P_rf_harv, ...
         F.pm_meas_hist, S(:, 5)];
    fprintf(fid, fmt, M');
    summary(f, :) = [mean(F.rho_star), std(F.rho_star), mean(F.feasible), trapz(F.t, F.P_star), ...
                     mean(F.R_rf >= P.R_min_rf)];
    if mod(f, 25) == 0, fprintf('  flight %d / %d\n', f, P.n_flights); end
end
fclose(fid);
fprintf(['%s: rho* mean %.3f (within-flight std %.3f) | optical feasible %.1f %% | ' ...
         'oracle energy %.2f mJ/flight | RF fallback ok %.1f %%\n'], out_file, ...
        mean(summary(:,1)), mean(summary(:,2)), 100 * mean(summary(:,3)), ...
        1000 * mean(summary(:,4)), 100 * mean(summary(:,5)));
end
