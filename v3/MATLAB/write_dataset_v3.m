function write_dataset_v3(P, out_file)
% WRITE_DATASET_V3  One row per decision instant n. Inputs use measurements
% up to n-1; the decision takes effect at n + horizon, so the target and the
% scoring quantities (rho_star, Pr_opt, feasible, P_star) are taken at n + H.
% Split by snapshot (70/15/15).
rng(P.seed);
perm = randperm(P.n_snaps);
n_tr = round(P.split(1) * P.n_snaps);  n_va = round(P.split(2) * P.n_snaps);
split_of = zeros(1, P.n_snaps);
split_of(perm(n_tr+1:n_tr+n_va)) = 1;  split_of(perm(n_tr+n_va+1:end)) = 2;
nz = @(x, r) min(max((x - r(1)) ./ (r(2) - r(1)), 0), 1);
L = P.lags;  H = P.horizon;  T = P.T_max;

cols = [{'flight','split','t','d','w','Pr_now'}, ...
        arrayfun(@(l) sprintf('p_l%d', l), L, 'UniformOutput', false), {'qx','qy'}, ...
        P.features, {'Pr_opt','rho_star','feasible','P_star','hp_future','I_future'}];
fid = fopen(out_file, 'w');
fprintf(fid, '%s\n', strjoin(cols, ','));
fmt = [repmat('%.10g,', 1, numel(cols) - 1) '%.10g\n'];
stats = zeros(P.n_snaps, 4);
for s = 1:P.n_snaps
    S = simulate_snapshot(P);
    N = numel(S.t);
    n = (max(L) + 1 : N - H)';                       % decision instants
    pl = zeros(numel(n), numel(L));
    for j = 1:numel(L), pl(:, j) = S.p_meas(n - L(j)); end
    qx = S.qx(n - 1);  qy = S.qy(n - 1);
    feat = [nz(pl(:, 1), P.norm.p_dBm), ...
            nz(pl(:, 1) - pl(:, 2:end), P.norm.dp_dB), ...
            nz(qx, P.norm.qpd), nz(qy, P.norm.qpd)];
    lat = round(T .* (1 - feat));
    Prf = S.Pr(n + H);
    [rs, ok] = optimal_rho(Prf, P);
    o = evaluate_allocation(rs, Prf, P);
    M = [s * ones(numel(n), 1), split_of(s) * ones(numel(n), 1), S.t(n), S.d(n), S.w(n), S.Pr(n), ...
         pl, qx, qy, lat, Prf, rs, ok, o.P_harv, S.hp(n + H), S.I(n + H)];
    fprintf(fid, fmt, M');
    fade = 10 * log10(S.hp .* S.I);
    stats(s, :) = [mean(ok), prctile(fade, 5), std(diff(10*log10(S.Pr(1:H:end)))), std(rs)];
end
fclose(fid);
fprintf(['%s: optical feasible %.1f %% | 5th-pct fast fade %.1f dB | std of %d-ms power change %.2f dB | ' ...
         'within-snapshot std of rho* %.3f\n'], out_file, 100 * mean(stats(:,1)), mean(stats(:,2)), ...
        H, mean(stats(:,3)), mean(stats(:,4)));
end
