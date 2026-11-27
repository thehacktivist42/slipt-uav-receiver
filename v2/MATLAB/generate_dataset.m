% GENERATE_DATASET  Many randomised flights -> ../data/dataset.csv
% (gain estimate P.gain_delay samples old; default 1 = 20 ms)
clear; clc;
params_v2;
write_dataset(P, fullfile('..', 'data', 'dataset.csv'));
