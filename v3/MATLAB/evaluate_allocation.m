function out = evaluate_allocation(rho, Pr_opt, P)
% EVALUATE_ALLOCATION  Received optical power Pr_opt split at the UAV:
% rho -> PV cell (energy),  1-rho -> data photodiode.  Broadcasts.
I_dc = P.pv_resp .* rho .* Pr_opt;                         % PV photocurrent (A)
out.P_harv = P.pv_F .* I_dc .* P.pv_Vt .* log1p(I_dc ./ P.pv_I0);   % paper eq. 7
out.R      = optical_rate((1 - rho) .* Pr_opt, P);
out.rate_ok = out.R >= P.R_min * (1 - 1e-9);
end
