function [gamma_km, V_km] = optical_extinction(pm, rh, P)
% OPTICAL_EXTINCTION  Extinction coefficient at lambda_opt (km^-1).
%   b_ext(550) = 1e-3 * Q_ext * f(RH) * PM2.5 + b_rayleigh,  f(RH) = (1-RH)^(-g)
%   (Q_ext in m^2/g, PM2.5 in ug/m^3, b in km^-1)
%   V          = 3.912 / b_ext(550)                       (Koschmieder)
%   gamma      = (3.912 / V) * (lambda/550)^(-q(V))       (Kim model)
rh  = min(rh, P.RH_cap);
fRH = (1 - rh) .^ (-P.g_hygro);
b550 = 1e-3 * P.Q_ext .* fRH .* pm + P.b_rayleigh;     % km^-1
V_km = P.koschmieder ./ b550;
gamma_km = (P.koschmieder ./ V_km) .* (P.lambda_opt / 550) .^ (-kim_q(V_km));
end
