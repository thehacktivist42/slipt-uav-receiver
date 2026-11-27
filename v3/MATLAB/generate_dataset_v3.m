% GENERATE_DATASET_V3  Fast-fading snapshots -> ../data/dataset_v3.csv (~2 min)
clear; clc;
params_v3;
write_dataset_v3(P, fullfile('..', 'data', 'dataset_v3.csv'));
