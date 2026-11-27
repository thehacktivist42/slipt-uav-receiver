function train_anfis_on(data_file, out_file)
% TRAIN_ANFIS_ON  Zero-order TSK ANFIS for the PV/photodiode split (Fuzzy Logic Toolbox).
% Same causal inputs as the SNN (before TTFS): log10 PM2.5, RH, distance,
% optical-gain estimate (dB), log10 PM2.5 hist_lag samples ago. Trained on TRAIN flights, early-stopped
% on VALIDATION flights, evaluated on TEST flights only.
%
% Like the SNN, it learns z = -log10(1 - rho*) (a near-linear function of the
% gain in dB), and a safety margin in z is chosen on VALIDATION flights with the
% same utility as benchmark.py (energy - 5 x avoidable outage). Without the
% margin a symmetric least-squares fit overshoots rho* about half the time,
% which starves the data photodiode (rate outage).
% Writes out_file: one rho per test row, in file order.
params_v2;
LAMBDA = 5;  Z_MAX = 3;
D = readmatrix(data_file, 'NumHeaderLines', 1);
C = struct('split', 2, 'd', 7, 'Pr', 12, 'pm_meas', 13, 'rh_meas', 14, 'gopt', 15, ...
           'rho', 20, 'feas', 21, 'Pstar', 22, 'pm_hist', 26);
X = [log10(max(D(:, C.pm_meas), 1)), D(:, C.rh_meas), D(:, C.d), D(:, C.gopt), ...
     log10(max(D(:, C.pm_hist), 1))];
z = -log10(min(max(1 - D(:, C.rho), 10^-Z_MAX), 1));            % z* target
tr = D(:, C.split) == 0;  va = D(:, C.split) == 1;  te = D(:, C.split) == 2;

rng(P.seed);
itr = find(tr);  itr = itr(randperm(numel(itr), min(40000, numel(itr))));   % subsample for speed
iva = find(va);  iva = iva(randperm(numel(iva), min(10000, numel(iva))));

opt = genfisOptions('GridPartition');
opt.NumMembershipFunctions = [2 2 2 2 2];               % 32 rules
opt.InputMembershipFunctionType = "gaussmf";
opt.OutputMembershipFunctionType = "constant";          % zero-order TSK
fis0 = genfis(X(itr, :), z(itr), opt);

aopt = anfisOptions('InitialFIS', fis0, 'EpochNumber', 60, ...
                    'ValidationData', [X(iva, :) z(iva)], ...
                    'DisplayANFISInformation', 0, 'DisplayErrorValues', 0, ...
                    'DisplayStepSize', 0, 'DisplayFinalResults', 1);
[~, trErr, ~, fisBest, vaErr] = anfis([X(itr, :) z(itr)], aopt);   % fisBest = min validation error

to_rho = @(zz) 1 - 10.^(-min(max(zz, 0), Z_MAX));

% ---- safety margin in z, chosen on ALL validation flights
zva = evalfis(fisBest, X(va, :));
Pr_va = D(va, C.Pr);  feas_va = D(va, C.feas) > 0.5;  Pstar_va = D(va, C.Pstar);
margins = 0:0.05:1.5;  U = zeros(size(margins));
for k = 1:numel(margins)
    o = evaluate_allocation(to_rho(zva - margins(k)), Pr_va, P);
    U(k) = sum(o.P_harv) / sum(Pstar_va) - LAMBDA * mean(~o.rate_ok & feas_va);
end
[~, kb] = max(U);  m = margins(kb);
o = evaluate_allocation(to_rho(zva - m), Pr_va, P);
fprintf('ANFIS margin %.2f (z units): validation energy %.2f %% of oracle, avoidable outage %.2f %%\n', ...
        m, 100 * sum(o.P_harv) / sum(Pstar_va), 100 * mean(~o.rate_ok & feas_va));

rho_te = to_rho(evalfis(fisBest, X(te, :)) - m);
fprintf('ANFIS test RMSE vs rho*: %.4f\n', sqrt(mean((rho_te - D(te, C.rho)).^2)));
writematrix(rho_te, out_file);

figure; plot(trErr, 'LineWidth', 1.5); hold on; plot(vaErr, 'LineWidth', 1.5); grid on;
legend('train RMSE', 'validation RMSE'); xlabel('Epoch'); ylabel('RMSE on z');
title('ANFIS training (zero-order TSK, 32 rules, target z = -log_{10}(1-\rho^*))');
[~, nm] = fileparts(out_file);
exportgraphics(gcf, ['fig_' nm '.pdf'], 'ContentType', 'vector');
end
