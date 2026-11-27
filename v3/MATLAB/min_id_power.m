function P_id = min_id_power(P)
% MIN_ID_POWER  Smallest photodiode power that achieves R_min (closed form).
% SNR(P) = (m r P)^2/2 / (2 q r P B + N_th) = S   ->   a P^2 - b P - c = 0
kB = 1.380649e-23;  qe = 1.602176634e-19;
S    = 2^(P.R_min / P.B_opt) - 1;
N_th = 4 * kB * P.T_kelvin * P.B_opt / P.R_load;
a = (P.mod_index * P.resp)^2 / 2;
b = S * 2 * qe * P.resp * P.B_opt;
c = S * N_th;
P_id = (b + sqrt(b^2 + 4 * a * c)) / (2 * a);
end
