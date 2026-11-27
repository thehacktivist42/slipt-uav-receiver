function pm = plume_pm(x, y, z, t, pl)
% PLUME_PM  PM2.5 (ug/m^3) at points (x,y,z) and time t for a drifting plume.
xc = pl.xc + pl.wind(1) * t;
yc = pl.yc + pl.wind(2) * t;
pm = pl.Cbg + pl.Cmax .* exp(-((x - xc).^2 + (y - yc).^2) ./ (2 * pl.sigma_p^2)) ...
                      .* exp(-(z.^2) ./ (2 * pl.sigma_z^2));
end
