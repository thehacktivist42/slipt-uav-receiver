function [rho_star, feasible] = optimal_rho(Pr_opt, P)
% OPTIMAL_RHO  Exact optimum. Harvested power rises with rho and the rate
% falls with rho, so the best feasible split gives the photodiode exactly
% the power it needs for R_min:   rho* = 1 - P_id,min / Pr_opt.
% If Pr_opt < P_id,min nothing meets R_min: optical outage, rho* = 1.
P_id = min_id_power(P);
feasible = Pr_opt >= P_id;
rho_star = ones(size(Pr_opt));
rho_star(feasible) = 1 - P_id ./ Pr_opt(feasible);
end
