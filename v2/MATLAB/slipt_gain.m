function [g_opt, d] = slipt_gain(pos, t, pl, rh, P)
% SLIPT_GAIN  Optical channel gain P_r,opt / P_t,opt for a UAV at pos=[x y z].
% Extinction is integrated along the whole beam (station -> UAV), not taken
% only at the UAV, because the beam crosses the plume on its way up.
s   = [0; 0; P.station_height];
p   = pos(:);
d   = norm(p - s);
u   = linspace(0, 1, P.n_path);
pts = s + (p - s) * u;                              % 3 x n_path
pm  = plume_pm(pts(1,:), pts(2,:), pts(3,:), t, pl);
gam = optical_extinction(pm, rh, P);                % km^-1 along the path
tau = mean(gam) * (d / 1000);                       % optical depth
w   = P.w0 + P.theta_div * d / 2;                   % beam radius (m)
a   = sqrt(P.A_r / pi);                             % aperture radius (m)
v   = sqrt(pi) * a / (sqrt(2) * w);
geo = erf(v)^2;                                     % on-axis Gaussian-beam capture A0
                                                    % (Farid & Hranilovic 2007)
g_opt = P.eta_t * P.eta_r * geo * exp(-tau);
end
