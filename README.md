# Electric-Vehicle-applications
A. Data sources (official-first)
Tesla EV consumption table (WLTP) from Tesla Support “Vehicle Power Consumption”
BYD ATTO 3 energy consumption (WLTP) from BYD EU page
Hyundai IONIQ 5 energy consumption (WLTP) from Hyundai AU spec sheet PDF
Petrol comparators:
Toyota Camry (EPA mpg) (example source)
Mercedes C-Class (EPA mpg) (example source)

B. Locations + default “high/benchmark” energy tariffs
US: use highest state average (Hawaii 39.74¢/kWh) as “high tariff”
Canada: example high TOU Ontario on-peak 20.3¢/kWh (Toronto Hydro)
London (UK): Ofgem cap unit rate 27.69p/kWh (Jan–Mar 2026)
Lagos (Nigeria): Eko Disco service band A = ₦209.50/kWh

C. Fuel prices (defaults)
US regular gas average $2.81/gal (AAA, Jan 2026)
Canada gas CAD 1.54/L (weekly update)
UK petrol £1.32/L
Nigeria petrol ~₦850/L (recent reporting)
D. Cost model (customer perspective)
EV energy cost per 100km = kWh/100km * electricity_rate * (charging_loss_factor)
default charging loss factor: 1.10 (10% losses)
Petrol cost per 100km = L/100km * fuel_price_per_L
converts from mpg using: L/100km = 235.215 / mpg
E. Outputs
Table: cost per 100km, monthly cost, annual cost, annual savings vs petrol
“Break-even” style view: how savings change if you drive more/less and if tariffs rise.

If you want the results to be very accurate for you, tell me later:
Your average km/year (default 15,000 km)
Home vs public charging % (default 80% home, 20% public—public usually costs more)
Which exact petrol vehicle trims (Camry hybrid vs gas, C300 vs C43, etc.)