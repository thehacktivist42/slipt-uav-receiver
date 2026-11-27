function q = kim_q(V_km)
% KIM_Q  Size-distribution exponent q(V) of the Kim model.
% Kim, McArthur & Korevaar, Proc. SPIE 4214 (2001). V in km.
q = zeros(size(V_km));
q(V_km > 50)                 = 1.6;
m = V_km > 6  & V_km <= 50;  q(m) = 1.3;
m = V_km > 1  & V_km <= 6;   q(m) = 0.16 * V_km(m) + 0.34;
m = V_km > 0.5 & V_km <= 1;  q(m) = V_km(m) - 0.5;
% V <= 0.5 km  ->  q = 0 (wavelength-independent, Mie regime)
end
