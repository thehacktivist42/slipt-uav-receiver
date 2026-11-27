function R = optical_rate(P_id, P)
% OPTICAL_RATE  Achievable optical data rate (bit/s) for optical power P_id (W)
% on the data photodiode. Shot noise + thermal noise of the load.
kB = 1.380649e-23;  qe = 1.602176634e-19;
i_ph  = P.resp .* P_id;
sig   = (P.mod_index .* i_ph).^2 / 2;
noise = 2 * qe .* i_ph .* P.B_opt + 4 * kB * P.T_kelvin * P.B_opt / P.R_load;
R = P.B_opt .* log2(1 + sig ./ noise);
end
