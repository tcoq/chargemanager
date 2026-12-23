# CHARGEMANAGER PROJECT 
## Introduction
Welcome to the chargemanager project, which implements a electric car charging manager via software that controls a NRGKICK, PULSAR PLUS or KEBA P30 charger to make optimal use of the charging power according to the available excess production of a Solaredge solar system without drawing energy from the grid. If not charing this software can also activate a TP-Link smart plug to control additional devices like a e-heating rod.

The advantages of this charging manager are as follows:

* Free photovoltaics-power tracked charging considering house consumption
* No extra hardware necessary (only a small linux server in local network)
* Web interface (German dashboard) with controls for 3 charging strategies (slow, fast and tracked) plus off
* Optional winter default: a newly plugged-in car starts in FAST mode within a configurable period, if the house battery is nearly empty
* Automatic stop when the vehicle is fully charged
* Automatic cloud detection (if weather is cloudy, charge-power is reduced in tracked mode to avoid receiving power from grid)
* Near realtime charging chart
* Near realtime Solaredge inverter data
* Possibility to choose between 1, 2 or 3 phase charging
* Auto detection for disabling phases via fuses
* Token authentification for public deployments with brute force protection available
* All values of the Solaredge inverter and the wallboxes are stored in a SQLite database and are available for other evaluations
* TP-Link smart plug support (HS110 / HS100) 
* Settings web form 
* Wallbox support: NRGKICK (HTTP), Pulsar Plus (MQTT) and KEBA P30 (Modbus TCP and UDP)
* Charge control can be switched off completely in the settings
* JSON status at `/api/status`

| Dashboard | Settings |
|:---:|:---:|
| <img src="chargemanager.png" alt="Dashboard" width="360"> | <img src="settings.png" alt="Settings page" width="360"> |

(Screenshots show demo data.)

## Requirements
The chargemanger was tested with Storedge SE10K-RWS and BYD LVS 8.0 (production year 2020) and NRGKICK + Connect (1st version, production year 2020, Connect is a extra bluetooth hardware), Wallbox Pulsar Plus, KEBA P30 and VW ID.3 ID.4 and ID.Buzz. Other Solaredge inverters may have differences in the modbus protocol, which are not covered here. Individual modbus adjustments must be made by yourself. To use the chargemanger you only need a small linux server like raspberry or jetson nano with network access to the Solaredge inverter and your wallbox.

For the KEBA P30 both Modbus TCP (port 502, reading) and the UDP interface (port 7090, control) have to be enabled on the box, see the KEBA manual.

## Installation

The project is packaged in a configured docker container. You only need to check out the project and bulid the container like this way:

1. Clone the project git clone:
  https://github.com/tcoq/chargemanager.git

2. Move to the root folder of the project (where the file `dockerfile` is located)
3. Create the image:
  "docker build -f dockerfile -t chargemanagerimage ."
4. Start the container 
  "docker run --network="host" --volume /your/path/to/chargemanager/data:/data chargemanagerimage" 
(please notice that docker container need to have access to the network of the host to connect to Solaredge and the wallbox)
5. If everything is ok, you should see the webinterface when you type this into your browser: http://192.xxx.xxx.xxx:5000 (if authentification is activated the secret.key is necessary like this http://192.xxx.xxx.xxx:5000?secret=YOURTOKEN)

Important: "Watch out to mount data directory correctly to make database and logs available form host (outside docker client)

Recommendation: 
Please ensure that the Docker container is automatically restarted after system boot.

## Settings

Please go after you run the application to and edit the default values to your environment:

http://192.xxx.xxx.xxx:5000/settings

Switches are shown as on/off toggles.

###### **WALLBOXES / Control enabled**
If switched off, the chargemanager neither reads nor controls any wallbox. A running charge is not stopped by switching it off.
###### **WALLBOXES / Max phases [n]**
Number of phases your car can charge with at most, used to calculate the right charge power (e.g. many small battery VW only allow 2 phases).
If your NRGKICK has deactivated phases (e.g. 1 of 3) the lower value is used instead.
###### **WALLBOXES / Fast by default from / to [DD.MM]**
Period (default 10.11 to 10.02, may span new year) in which a car that starts charging while the mode is "Aus" is charged in FAST instead of SLOW mode, but only if the house battery is below 20 %. Otherwise SLOW is used and the reason is written to the log. Leave both fields empty to disable.

Note: in FAST mode there is no house battery protection, so the battery may discharge into the car.

###### **PV TRACKING / Auto on**
If set to 1 (default) chargestratgy is automatically switched from "SLOW" to "TRACKED" if battery is charged enought and if it is not cloudy, 0 means disabled.
###### **PV TRACKING / On at SOC [%]**
Min SOC of house-battery when swtiching to "TRACKED".
###### **HOUSE BATTERY / PV TRACKING / Max consumption [W]**
Max allowed battery consumption during charing for compensation of short-term load peaks default is 2600 (best practice) Your can set it lower, but be careful to increase it to avoid charging from your house battery to much. 
###### **HOUSE BATTERY / PV TRACKING / Max charging [W]**
Max power input into the battery (depending on individual battery-hardware) 4950 is default for BYD LVS 8.0. If PV reaches more available power than battery can consume beyond this value, charging will start to avoid to feed free-energy into grid.
###### **TP-LINK SMART PLUG / IP**
IP of HS100 or HS110 smart plug.	
###### **TP-LINK SMART PLUG / Enabled**
Turn the smart plug support on or off.
###### **TP-LINK SMART PLUG / Always on [hh:mm]**
Interval where plug should turned always (independent from any thresholds) on. (set start and end to the same value if you want to disable)
###### **TP-LINK PV CONTROLLED / On at [W]**	
Available "free" PV power threshold on which smart plug should switch on [Watt] Max 3900 Watt), if set to 0 this threshold will be ignored.
###### **TP-LINK PV CONTROLLED / On at SOC [%]**	
Min SOC of house-battery when swtiching smart plug on. 
###### **TP-LINK PV CONTROLLED / On between [hh:mm]**
Interval where plug should turned (depending on thresholds of this section) on. (set start and end to the same value if you want to disable)
###### **TP-LINK PV CONTROLLED / Allow battery**
Turn it on if you want to allow house battery support if pv power is shortly gone in cloudy conditions. Battery power is only used if SOC > 94% and 55% of given "On at [W]" free pv power is left.

###### **SOLAREDGE / IP**	
Ip address of solaredge inverter.
###### **SOLAREDGE / Modbus port [n]**	
Solaredge modbus port (modbus is by default deactivated in Solaredge inverters, use Solaredge-SetApp for activation)
###### **SOLAREDGE / PV peak power [W]**
Specifiy the peak power of your PV modules in watt e.g. 9400 (this value is necessary for some calculations like cloud-detection)

###### **NRGKICK / Measurements URL**	
Data url of nrgkick in this format http://192.168.178.xx/api/measurements/04:91:62:76:XX:XX
###### **NRGKICK / Settings URL**	
Settings url of nrgkick in this format http://192.168.178.xx/api/settings/04:91:62:76:XX:XX
###### **NRGKICK / Password**
NRGKICK password (default 0000)

###### **PULSAR WALLBOX / MQTT IP**	
IP adress of your MQTT server
###### **PULSAR WALLBOX / TOPIC NAME**	
Name of your Pulsar Plus MQTT topic

###### **KEBA P30 WALLBOX / KEBA P30 IP**
IP address of the KEBA P30.

###### **WEB / UI port**	
Port on which UI should start
###### **WEB / Secret**	
Key for URL authentication example http://localhost:5000?secret=VSSDCX34FVAY50
###### **WEB / Secret enabled**
Specifies whether URL authentication is enabled.

(Note: Changes in "WEB" section requires a server reboot)

## Documentation
The dashboard offers four modes (button labels in German):

1. **Aus (off)**<br/>
  Charging is stopped. If no wallbox is reachable the button shows "Offline"; if the charge control is disabled in the settings, a hint is shown instead.
2. **Langsam (slow)**<br/>
  The car is charged immediately with low charge power (1380 W on 1 phase, 2760 W on 2 phases, 4140 W on 3 phases) until it is full, regardless of solar production. If "Auto on" is set, the mode switches to tracked when PV production is high and the house battery is charged enough.
3. **Schnell (fast)**<br/>
  The car is charged immediately with high charge power (3450 W on 1 phase, 6900 W on 2 phases, 10350 W on 3 phases) until it is full, regardless of solar production.
4. **PV-Überschuss (tracked)**<br/>
  Chargemanager follows the free available PV power (considering the current house consumption). Charging starts only if the minimum house battery SOC is reached and continues until the car is full or no free power is available (thresholds in settings).

If a car starts charging while the mode is "Aus", the chargemanager switches to "Langsam", or to "Schnell" in the winter period described above. The active mode is shown in green.

With a KEBA P30 a pause or stop locks the box; it is unlocked again as soon as the car is unplugged, so the next car charges automatically.

The charge manager is currently optimized for 2 phase (16A) charging on private PV installation with 8,5-10 KW peak. 3 phase charging (16A) is also possible but your PV should have minimum 12KW peak, otherwise minimum charging is to high to get most out of your PV. Please note that chargemanger always charges a little bit lower than maximum per phase in TRACKED and FAST mode to have more safety for your electric home-infrastructure. (overload, heat, etc.)

## Caution 
The use of this software is at your own risk. In my environment chargemanger charges my VW ID.4 many times without any problems, but in worst cases (like other combinations of e.g. cars) bugs can occur, so please be careful and take a look into the logfiles in /data folder and webinterface.

## Status API
`GET /api/status` returns JSON with `pvprod` [W], `soc` [%], `chargemode` (0 off, 1 fast, 2 slow, 3 tracked) and `charging` (true/false). `charging` is omitted if the state is not known.

## Security
There is token authentification feature implemented. Please go to settings to enable it and set your individual token. (e.g. http://192.xxx.xxx.xxx:5000?secret=YOURTOKEN)
