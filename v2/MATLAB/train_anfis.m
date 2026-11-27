% TRAIN_ANFIS  ANFIS on the default dataset (see train_anfis_on.m for details).
clear; clc;
train_anfis_on(fullfile('..', 'data', 'dataset.csv'), fullfile('..', 'data', 'anfis_test_pred.csv'));
