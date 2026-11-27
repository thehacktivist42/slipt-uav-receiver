function out = rf_link(g_rf, P)
% RF_LINK  RF fallback: data rate and (for honesty) the energy it could harvest.
kB = 1.380649e-23;
Pr  = g_rf .* P.P_rf_tx;
N   = kB * P.T_kelvin * P.B_rf * 10^(P.NF_dB / 10);
out.R = P.B_rf .* log2(1 + P.theta_ID .* Pr ./ N);
Pin = (1 - P.theta_ID) .* Pr;
Pin_dBm = 10 * log10(max(Pin, 1e-30) / 1e-3);
eta = P.rect_eta_max ./ (1 + exp(-(Pin_dBm - P.rect_P50_dBm) ./ P.rect_w_dB));
out.P_harv = eta .* Pin;
out.Pr = Pr;
end
