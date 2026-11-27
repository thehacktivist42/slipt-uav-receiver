function x = ar2_process(N, f0, zeta, dt, sigma)
% AR2_PROCESS  Zero-mean damped-oscillator noise (discretised 2nd-order system)
% with resonance f0 (Hz), damping zeta, sample time dt, scaled to std sigma.
w  = 2 * pi * f0;  r = exp(-zeta * w * dt);  wd = w * sqrt(1 - zeta^2);
a1 = 2 * r * cos(wd * dt);  a2 = -r^2;
burn = 2000;                                   % discard the start-up transient
e = randn(N + burn, 1);  x = zeros(N + burn, 1);
for k = 3:N + burn
    x(k) = a1 * x(k-1) + a2 * x(k-2) + e(k);
end
x = x(burn+1:end);
x = sigma * (x - mean(x)) / std(x);
end
