function I = turbulence_fading(N, d, P)
% TURBULENCE_FADING  Unit-mean log-normal irradiance with aperture averaging.
% Rytov variance (plane wave) -> point scintillation index (Andrews & Phillips)
% -> times aperture-averaging factor A -> log-normal with time correlation
% exp(-dt/tau_c), tau_c = sqrt(L/k) / v_perp.
U   = @(r) r(1) + (r(2) - r(1)) * rand;
k   = 2 * pi / (P.lambda_opt * 1e-9);
Cn2 = exp(U(log(P.Cn2_range)));               % log-uniform
s2R = 1.23 * Cn2 * k^(7/6) * d^(11/6);
sIp = exp(0.49 * s2R / (1 + 1.11 * s2R^1.2)^(7/6) + 0.51 * s2R / (1 + 0.69 * s2R^1.2)^(5/6)) - 1;
D   = 2 * sqrt(P.A_r / pi);
A   = (1 + 1.062 * k * D^2 / (4 * d))^(-7/6);
s2  = log(1 + A * sIp);                        % variance of ln I
tau = sqrt(d / k) / U(P.vperp_range);
c   = exp(-P.dt_fast / tau);
z = zeros(N, 1);  z(1) = randn;
for n = 2:N, z(n) = c * z(n-1) + sqrt(1 - c^2) * randn; end
I = exp(sqrt(s2) * z - s2 / 2);
end
