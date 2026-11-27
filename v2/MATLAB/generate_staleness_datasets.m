% GENERATE_STALENESS_DATASETS  Same flights, gain estimate 20 / 200 / 500 ms old.
% Writes ../data/dataset_d1.csv, dataset_d10.csv, dataset_d25.csv, then trains
% and evaluates ANFIS on each (if the Fuzzy Logic Toolbox is installed).
% Afterwards run  python run_staleness.py  in the Python folder.
clear; clc;
delays = [1 10 25];                      % samples of 20 ms
for k = delays
    params_v2;
    P.gain_delay = k;
    write_dataset(P, fullfile('..', 'data', sprintf('dataset_d%d.csv', k)));
end
params_v2;                               % leave params.json at the defaults
if exist('anfis', 'file') == 2
    for k = delays
        train_anfis_on(fullfile('..', 'data', sprintf('dataset_d%d.csv', k)), ...
                       fullfile('..', 'data', sprintf('anfis_test_pred_d%d.csv', k)));
    end
else
    disp('Fuzzy Logic Toolbox not found: skipping ANFIS (the Python benchmark runs without it).');
end
