% FIG_EXAMPLE_FLIGHT  Replaces Figs. 2-3: one flight through a plume.
clear; close all; params_v2;
set(0, 'defaultfigurecolor', 'w'); set(0, 'defaultaxescolor', 'w');
set(0, 'defaultaxesxcolor', 'k'); set(0, 'defaultaxesycolor', 'k'); set(0, 'defaultaxeszcolor', 'k');
set(0, 'defaulttextcolor', 'k');
rng(11);
best = []; bestScore = -1;
for trial = 1:40                      % pick a flight that actually crosses smoke
  F = simulate_flight(P);
  score = log10(max(F.pm_uav) / min(F.pm_uav)) + std(F.rho_star) + (1 - mean(F.feasible));
  if score > bestScore, best = F; bestScore = score; end
end
F = best;
figure('Position', [100 100 800 800]);
subplot(4,1,1); semilogy(F.t, F.pm_uav, 'k', 'LineWidth', 1.4); grid on;
ylabel('PM_{2.5} at UAV (\mug/m^3)'); title(sprintf('Example flight (RH = %.2f)', F.rh(1)));
subplot(4,1,2); plot(F.t, 10*log10(F.Pr_opt/1e-3), 'b', 'LineWidth', 1.4); hold on;
plot(F.t([1 end]), 10*log10(min_id_power(P)/1e-3) * [1 1], '--r'); grid on; ylabel('P_{r,opt} (dBm)');
legend('P_{r,opt}', 'P_{ID,min} for R_{min}', 'Location', 'southwest');
subplot(4,1,3); plot(F.t, F.rho_star, 'g', 'LineWidth', 1.6); grid on; ylim([0 1.05]);
ylabel('\rho^*'); hold on; area(F.t, 1.05 * ~F.feasible, 'FaceColor', [1 .8 .8], 'EdgeColor', 'none', 'FaceAlpha', .5);
legend('\rho^*', 'optical outage', 'Location', 'southwest');
subplot(4,1,4); plot(F.t, 1e3 * F.P_star, 'k', 'LineWidth', 1.4); grid on;
ylabel('P_{harv} (mW)'); xlabel('Time (s)');
set(gcf, 'InvertHardcopy', 'off', 'Color', 'w', 'PaperUnits', 'inches', 'PaperSize', [8 9], 'PaperPosition', [0.3 0.3 8-0.5 9-0.5]);
print(gcf, '-dpdf', 'fig2_example_flight.pdf');
disp('Saved fig2_example_flight.pdf');
