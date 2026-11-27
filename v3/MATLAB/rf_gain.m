function g_rf = rf_gain(d, h2, P)
% RF_GAIN  RF channel gain P_r,RF / P_t,RF (antennas, path loss, fading).
%   P_r = P_t Gt Gr (lambda/(4 pi d0))^2 (d0/d)^alpha |h|^2
lam  = P.c / P.f_rf;
g_rf = P.Gt * P.Gr * (lam / (4 * pi * P.d0))^2 .* (P.d0 ./ d) .^ P.alpha_pl .* h2;
end
