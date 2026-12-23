# flask_web/frontend.py
#
# --------------------------------------------------------------------------- #
# Module for building and controlling the web frontend
# --------------------------------------------------------------------------- #
from flask import Flask, render_template, request, redirect, url_for
import traceback
import time
import os
import json
import logging
import chargemanagercommon 
from datetime import datetime, timezone

AUTHENTICATION_ENABLED = 0
SECRET_KEY = 0
WEBPORT = 0

# Maximum age of a 'wallboxes' row for /api/status. A normal poll cycle takes seconds, but the start/stop
# retries of the wallbox manager (3 x 13 s plus reads) can delay the other rows by about a minute.
WALLBOX_DATA_MAX_AGE_SEC = 120

log = logging.getLogger(__name__)

# reduce flask-server general log spam
log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)

server = Flask(__name__)

def readSettings():
    global AUTHENTICATION_ENABLED, SECRET_KEY,WEBPORT
    if (chargemanagercommon.FRONTEND_SETTINGS_DIRTY == True):
        AUTHENTICATION_ENABLED = chargemanagercommon.getSetting(chargemanagercommon.AUTHENTICATIONENABLED)
        SECRET_KEY = chargemanagercommon.getSetting(chargemanagercommon.SECRETKEY)
        WEBPORT = chargemanagercommon.getSetting(chargemanagercommon.WEBPORT)
        chargemanagercommon.FRONTEND_SETTINGS_DIRTY = False

#
# Method checks correct auth
# returns:
# 0 = disabled authentication
# -1 = forbidden because request-secret information are invailid
#
def checkAuth(request):
    readSettings()
    if (int(AUTHENTICATION_ENABLED) == 1):
        key = request.args.get("secret")
        if (key == None or key != SECRET_KEY):
            # brute force protection
            time.sleep(10)
            return -1
        return 1
    else:
       return 0


#
# JSON data for GoogleChart input
#
def getJSONForSolaredgeData():
        """Return the last 12 hours of PV/house/charging data (5 minute averages) as a JSON string.

        No parameters. Returns a JSON array of rows (interval, pvprod [W], houseconsumption [W],
        chargerange [W], chargingpossible); "[]" when the query fails, so the start page still renders.
        Side effects: read-only database access, logs the traceback on error. No safety relevance
        (display only, does not touch the charge control).
        """
        con = chargemanagercommon.getDBConnection()
        # empty chart on a failed query, so json.dumps below never hits an undefined name (HTTP 500)
        data = []
        
        try:
            cur = con.cursor()
            # build 5 minute intervals of data
            sql = """
            select interval,pvprod,houseconsumption,chargerange,chargingpossible from ( 
            select datetime((strftime('%s', timestamp) / 300) * 300, 'unixepoch','localtime') interval, CAST(avg(pvprod) as INTEGER) as pvprod, avg(houseconsumption) as houseconsumption from modbus WHERE timestamp > datetime('now','-12 hour','localtime') group by interval)
            LEFT JOIN (
            select datetime((strftime('%s', timestamp) / 300) * 300, 'unixepoch','localtime') interval, avg(currentChargingPower) as chargerange, max(chargingPossible) as chargingpossible from chargelog WHERE timestamp > datetime('now','-12 hour','localtime') group by interval) USING (interval)"""
            cur.execute(sql)
            data = cur.fetchall()
            cur.close()
        except:
            log.error(traceback.format_exc())
        finally:
            con.close()
        return json.dumps(data)
#
# Render index html
#
@server.route("/")
def renderPage():
    """Render the start page (index.html) with the latest live data.

    No parameters (uses the Flask request). Returns the rendered HTML, "FORBIDDEN" when the
    authentication fails or "No data" when the database has no rows yet.
    Side effects: read-only database access. Safety relevance: controlEnabled is passed to the
    template so the UI hides the charge buttons and shows a hint when the control is off in settings.
    """
    row = None 
    wallboxes = None 
    controls = None
    secret = SECRET_KEY

    status = checkAuth(request)
    if (status == -1):
        return "FORBIDDEN"
    elif (status == 0):
        secret = 0

    con = chargemanagercommon.getDBConnection()
    
    try:
        cur = con.cursor()
        cur.execute("SELECT timestamp,pvprod,houseconsumption,acpowertofromgrid,batterypower,temperature,soc,soh,status FROM modbus order by timestamp desc LIMIT 1")
        row = cur.fetchone()

        cur.execute("SELECT max(connected),max(chargingpower),max(ischarging) FROM wallboxes")
        wallboxes = cur.fetchone()

        cur.execute("SELECT chargemode,availablePowerRange,chargingPossible,cloudy,smartPlugStatus FROM controls")
        controls = cur.fetchone()
        cur.close()
    except:
        log.error(traceback.format_exc())
    finally:
        con.close()

    if row == None or wallboxes == None or controls == None:
        return "No data" 

    chargemode = chargemanagercommon.getChargemode()
    trackedcharging = ""
    fastcharging = ""
    slowcharging = ""
    disabledcharging = ""

    if (chargemode == 0):
        disabledcharging = "checked"
    elif (chargemode == 1):
        fastcharging = "checked"
    elif (chargemode == 2):
        slowcharging = "checked"
    elif (chargemode == 3):
        trackedcharging = "checked"        

    return render_template('index.html', row = row, trackedcharging = trackedcharging , fastcharging = fastcharging, slowcharging=slowcharging, controls=controls, wallboxes=wallboxes, disabledcharging=disabledcharging, secret=secret, tempdata=getJSONForSolaredgeData(), controlEnabled=chargemanagercommon.isControlEnabled())

def getChargingState():
    """Return whether any wallbox is charging right now, or None if this cannot be determined.

    Source is the 'wallboxes' table, which the wallbox manager rewrites for every box in each poll cycle
    (column 'ischarging', 'timestamp' as timezone-aware local time).

    Returns:
        True if at least one row not older than WALLBOX_DATA_MAX_AGE_SEC seconds reports charging;
        False only if all rows are that fresh and none is charging; None if the control is switched off
        (no polling), the table is empty or unreadable, or a row is stale or has no valid timestamp.
    Side effects: read-only database access. Safety relevance: the deployment restarts the service
    unless it sees "charging": true, so doubt must never be reported as False.
    Limitation: the controllers store an unreachable box as "not charging" with a fresh timestamp, which
    cannot be told apart from a box that is not installed.
    """
    # Why: with the control off nothing is polled and releaseWallboxes() writes ischarging = 0 although a
    # running session continues; the old timestamps would still look fresh for a while.
    if chargemanagercommon.isControlEnabled() == 0:
        return None
    con = None
    try:
        con = chargemanagercommon.getDBConnection()
        cur = con.cursor()
        cur.execute("SELECT timestamp, ischarging FROM wallboxes")
        rows = cur.fetchall()
        cur.close()
    except Exception:
        log.error(traceback.format_exc())
        return None
    finally:
        if con is not None:
            con.close()

    now = datetime.now(timezone.utc)
    allFresh = len(rows) > 0
    for timestamp, ischarging in rows:
        try:
            age = (now - datetime.fromisoformat(timestamp)).total_seconds()
            charging = int(ischarging) == 1
        except (TypeError, ValueError):
            # never polled (initial value 0) or damaged row
            allFresh = False
            continue
        # a timestamp in the future (clock jump) proves nothing either
        if not 0 <= age <= WALLBOX_DATA_MAX_AGE_SEC:
            allFresh = False
        elif charging:
            return True
    return False if allFresh else None


def getStatusFields():
    """Return the charging related fields of /api/status.

    Returns:
        dict with 'charging' (bool) and 'chargemode' (int: 0 disabled, 1 fast, 2 slow, 3 tracked).
        A field whose value cannot be determined is left out, so deploy.sh reports "unknown".
    Side effects: read-only database access. Safety relevance: see getChargingState().
    """
    fields = {}
    charging = getChargingState()
    if charging is not None:
        fields["charging"] = charging
    try:
        chargemode = chargemanagercommon.getChargemode()
        if chargemode in (0, 1, 2, 3):
            fields["chargemode"] = chargemode
    except Exception:
        # getChargemode() raises on an empty 'controls' table
        log.error(traceback.format_exc())
    return fields


@server.route("/api/status")
def getApiStatus():
    """Return the live status as JSON for external agents (e.g. the deploy preflight).

    No parameters (uses the Flask request, 'secret' if authentication is enabled). Returns
    pvprod [W], soc [%] and the fields of getStatusFields(); "FORBIDDEN" (403) on failed authentication.
    Without inverter data the answer keeps its error code (404 no rows, 500 database error) but still
    carries the charging fields. Side effects: read-only database access. Safety relevance: see
    getChargingState().
    """
    status = checkAuth(request)
    if (status == -1):
        return "FORBIDDEN", 403

    con = chargemanagercommon.getDBConnection()
    try:
        cur = con.cursor()
        cur.execute("SELECT pvprod, soc FROM modbus ORDER BY timestamp DESC LIMIT 1")
        row = cur.fetchone()
        cur.close()
    except Exception:
        log.error(traceback.format_exc())
        # missing inverter data must not hide the charging state from the deployment
        return {"error": "Database error", **getStatusFields()}, 500
    finally:
        con.close()

    if row is None:
        return {"error": "No data available", **getStatusFields()}, 404

    return {
        "pvprod": row[0],
        "soc": row[1],
        **getStatusFields()
    }
               
@server.route("/chargemode", methods=['POST', 'GET'])
def setChargemode():   

    status = checkAuth(request)
    if (status == -1):
        return "FORBIDDEN"

    chargemode = request.form["chargemode"]

    con = chargemanagercommon.getDBConnection()
    try:
        cur = con.cursor()
        cur.execute("UPDATE controls set chargemode = " + chargemode)
        con.commit()
        cur.close()
    except:
        log.error(traceback.format_exc()) 
    finally:
        con.close()
    
    if (int(AUTHENTICATION_ENABLED) == 1):
        return redirect(url_for('renderPage', secret = SECRET_KEY))
    else:
        return redirect(url_for('renderPage'))

@server.route('/settings', methods=['GET'])
def renderForm():
    status = checkAuth(request)
    if (status == -1):
        return "FORBIDDEN"
    else:
        with open("/data/logs.log", "r") as f: 
            logfilecontent = f.read() 
        return render_template('settings.html', settings = chargemanagercommon.getSettings(), secret=SECRET_KEY, logfile=logfilecontent)

@server.route('/settings', methods=['POST'])
def saveForm():
    """Store the posted settings form and flag all modules to reload their settings.

    No parameters (uses the Flask request form). Returns the rendered settings page, or "FORBIDDEN"
    when the authentication fails. Side effects: writes the 'settings' table, sets the *_DIRTY flags.
    Safety relevance: the control switch accepts only "0" or "1" and defaults to "1", so a malformed
    or old form can never disable the charge control by accident. The winter window fields (DD.MM)
    are stored as entered; invalid values are treated as SLOW by getDefaultChargemode().
    """
    try:
        status = checkAuth(request)
        if (status == -1):
            return "FORBIDDEN"

        data = {}
        data[chargemanagercommon.SEIP ] = request.form[chargemanagercommon.SEIP ]
        data[chargemanagercommon.SEPORT]  = request.form[chargemanagercommon.SEPORT]
        data[chargemanagercommon.PVPEAKPOWER]  = request.form[chargemanagercommon.PVPEAKPOWER]
        data[chargemanagercommon.BATTERYSTARTSOC]  = request.form[chargemanagercommon.BATTERYSTARTSOC]
        data[chargemanagercommon.BATTERYMAXCONSUMPTION]  = request.form[chargemanagercommon.BATTERYMAXCONSUMPTION]
        data[chargemanagercommon.BATTERYMAXINPUT]  = request.form[chargemanagercommon.BATTERYMAXINPUT]
        data[chargemanagercommon.CHARGEMODEAUTO]  = request.form[chargemanagercommon.CHARGEMODEAUTO]
        data[chargemanagercommon.MEASUREMENTURL]  = request.form[chargemanagercommon.MEASUREMENTURL]
        data[chargemanagercommon.SETTINGSURL]  = request.form[chargemanagercommon.SETTINGSURL]
        data[chargemanagercommon.CHARGERPASSWORD]  = request.form[chargemanagercommon.CHARGERPASSWORD]
        data[chargemanagercommon.MQTTIP]  = request.form[chargemanagercommon.MQTTIP]
        data[chargemanagercommon.KEBAP30IP]  = request.form[chargemanagercommon.KEBAP30IP]
        data[chargemanagercommon.PULSARWALLBOXTOPICNAME]  = request.form[chargemanagercommon.PULSARWALLBOXTOPICNAME]
        data[chargemanagercommon.CHARGINGPHASES]  = request.form[chargemanagercommon.CHARGINGPHASES]
        data[chargemanagercommon.WEBPORT]  = request.form[chargemanagercommon.WEBPORT]
        data[chargemanagercommon.SECRETKEY]  = request.form[chargemanagercommon.SECRETKEY]
        data[chargemanagercommon.AUTHENTICATIONENABLED]  = request.form[chargemanagercommon.AUTHENTICATIONENABLED]
        data[chargemanagercommon.PLUGIP]  = request.form[chargemanagercommon.PLUGIP]
        data[chargemanagercommon.PLUGONPOWER ]  = request.form[chargemanagercommon.PLUGONPOWER ]
        data[chargemanagercommon.PVPLUGSTARTFROM]  = request.form[chargemanagercommon.PVPLUGSTARTFROM]
        data[chargemanagercommon.PVPLUGSTARTTO]  = request.form[chargemanagercommon.PVPLUGSTARTTO]
        data[chargemanagercommon.ALWAYSPLUGSTARTFROM]  = request.form[chargemanagercommon.ALWAYSPLUGSTARTFROM]
        data[chargemanagercommon.ALWAYSPLUGSTARTTO]  = request.form[chargemanagercommon.ALWAYSPLUGSTARTTO]
        data[chargemanagercommon.PLUGSTARTFROMSOC]  = request.form[chargemanagercommon.PLUGSTARTFROMSOC]
        data[chargemanagercommon.PLUGENABLED]  = request.form[chargemanagercommon.PLUGENABLED]
        data[chargemanagercommon.ALLOWPLUGUSEHOUSEBATTERY]  = request.form[chargemanagercommon.ALLOWPLUGUSEHOUSEBATTERY]

        # control switch: only "0" or "1" are accepted, anything else (or a missing field of an old
        # form) falls back to "1" so the control is never switched off by accident
        controlEnabledForm = request.form.get(chargemanagercommon.CONTROLENABLED, "1")
        data[chargemanagercommon.CONTROLENABLED]  = controlEnabledForm if controlEnabledForm in ("0", "1") else "1"

        # winter window: an empty field switches the feature off, a missing field (old form) must not
        # overwrite the stored value
        for key in (chargemanagercommon.WINTERFASTFROM, chargemanagercommon.WINTERFASTTO):
            if key in request.form:
                data[key] = request.form[key].strip()

        chargemanagercommon.saveSettings(data)

        # force to reload setting in all modules
        chargemanagercommon.SOLAREDGE_SETTINGS_DIRTY = True
        chargemanagercommon.NRGKICK_SETTINGS_DIRTY = True
        chargemanagercommon.PULSAR_SETTINGS_DIRTY = True
        chargemanagercommon.SMARTPLUG_SETTINGS_DIRTY = True
        chargemanagercommon.FRONTEND_SETTINGS_DIRTY = True
        chargemanagercommon.CHARGEMANAGER_SETTINGS_DIRTY = True
        chargemanagercommon.KEBAP30_SETTINGS_DIRTY = True
        chargemanagercommon.WALLBOXMANAGER_SETTINGS_DIRTY = True
    except:
        log.error(traceback.format_exc()) 

    return render_template('settings.html', settings = chargemanagercommon.getSettings(), notice = "Settings saved! (NOTE: Server restart for WEB changes necessary!)", secret=SECRET_KEY)


def main():
    os.environ['TZ'] = 'Europe/Berlin'
    time.tzset()
    try:
        readSettings()
        log.info("Module " + str(__name__) + " started...")

        server.run(host='::', port=WEBPORT)
    except KeyboardInterrupt:
        pass