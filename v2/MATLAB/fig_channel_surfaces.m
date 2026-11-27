% FIG_CHANNEL_SURFACES  Replaces Fig. 1: optical received power and rho* vs
% distance and PM2.5 (uniform along the path), at two humidities.
clear; close all; params_v2;
set(0, 'defaultfigurecolor', 'w'); set(0, 'defaultaxescolor', 'w');
set(0, 'defaultaxesxcolor', 'k'); set(0, 'defaultaxesycolor', 'k'); set(0, 'defaultaxeszcolor', 'k');
set(0, 'defaulttextcolor', 'k');
d  = linspace(200, 1500, 60);
pm = logspace(log10(50), log10(5000), 60);
RHs = [0.60 0.95];
figure('Position', [100 100 900 650]);
for k = 1:2
  Pr = zeros(numel(d), numel(pm));
  for i = 1:numel(d)
    for j = 1:numel(pm)
      pl = struct('xc', 1e9, 'yc', 0, 'sigma_p', 1, 'sigma_z', 1, 'Cbg', pm(j), 'Cmax', 0, 'wind', [0 0]);
      Pr(i, j) = slipt_gain([d(i); 0; 80], 0, pl, RHs(k), P) * P.P_opt_tx;
    end
  end
  [rs, ok] = optimal_rho(Pr, P);
  subplot(2, 2, k);
  surf(pm, d, 10*log10(Pr/1e-3), 'EdgeColor', 'none'); set(gca, 'XScale', 'log'); view(135, 30);
  xlabel('PM_{2.5} (\mug/m^3)'); ylabel('Distance (m)'); zlabel('P_{r,opt} (dBm)');
  title(sprintf('Received optical power, RH = %.2f', RHs(k))); colorbar;
  subplot(2, 2, k + 2);
  rs(~ok) = NaN;                                   % outage region left blank
  surf(pm, d, rs, 'EdgeColor', 'none'); set(gca, 'XScale', 'log'); view(2); axis tight;
  xlabel('PM_{2.5} (\mug/m^3)'); ylabel('Distance (m)'); zlabel('\rho^*');
  title(sprintf('Optimal split \\rho^* (blank = optical outage), RH = %.2f', RHs(k))); colorbar;
end
set(gcf, 'InvertHardcopy', 'off', 'Color', 'w', 'PaperUnits', 'inches', 'PaperSize', [9 7], 'PaperPosition', [0.3 0.3 9-0.5 7-0.5]);
print(gcf, '-dpdf', 'fig1_channel_surfaces.pdf');
disp('Saved fig1_channel_surfaces.pdf');
