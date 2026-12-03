# ==========================================
# EV Planner Pro + AI Assistant (single app.py)
# ==========================================
import os
import sys
import io
import math
import re
import json
import time

import pandas as pd
import requests
from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from openai import OpenAI

# ------------------------------------------
# 0. Paths / Templates
# ------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
os.makedirs(TEMPLATES_DIR, exist_ok=True)

print("✅ System Ready.")

# ------------------------------------------
# 0.1 OpenAI (local) client
# ------------------------------------------
client = OpenAI(
    base_url=os.environ.get("LLM_BASE_URL", "http://127.0.0.1:1337/v1"),  # local OpenAI-compatible server
    api_key=os.environ.get("LLM_API_KEY", "not-needed")
)
LOCAL_MODEL_ID = "Llama-3_1-8B-Instruct-IQ4_XS"

# ==========================================
# 1. EMBEDDED EV CSV (for planner)
# ==========================================
csv_content = """Make & model,Year,Battery Capacity (Net kWh),Consumption (kWh/100 km),Equivalent (km/kWh),Range (Est. Real/WLTP),Typical avg cruise (km/h),Max Charging Speed (DC kW),Charging Time (10-80% min)
Audi e-tron,2018,86.5 kWh,24.0 kWh/100km,4.17 km/kWh,~360 km,110,150 kW,~30 min
Audi e-tron,2020,86.5 kWh,23.5 kWh/100km,4.26 km/kWh,~368 km,110,150 kW,~30 min
Audi e-tron,2022,86.5 kWh,23.0 kWh/100km,4.35 km/kWh,~376 km,110,150 kW,~30 min
Audi e-tron,2024,106.0 kWh,22.0 kWh/100km,4.55 km/kWh,~481 km,110,170 kW,~31 min
BMW i3,2016,27.2 kWh,15.0 kWh/100km,6.67 km/kWh,~181 km,100,50 kW,~30 min
BMW i3,2018,37.9 kWh,15.5 kWh/100km,6.45 km/kWh,~244 km,100,50 kW,~40 min
Tesla Model 3,2018,75.0 kWh,14.8 kWh/100km,6.76 km/kWh,~506 km,110,120 kW,~40 min
Tesla Model 3,2020,75.0 kWh,14.5 kWh/100km,6.9 km/kWh,~517 km,110,170 kW,~30 min
Tesla Model 3,2024,75.0 kWh,14.0 kWh/100km,7.14 km/kWh,~535 km,110,250 kW,~27 min
Tesla Model S,2016,85.0 kWh,20.0 kWh/100km,5.0 km/kWh,~425 km,110,120 kW,~45 min
Tesla Model S,2020,100.0 kWh,18.5 kWh/100km,5.41 km/kWh,~540 km,110,200 kW,~30 min
Smart EQ,2018,17.6 kWh,16.0 kWh/100km,6.25 km/kWh,~119 km,100,22 kW,~40 min
"""


def clean_num(val):
    return float(re.sub(r'[^\d.]', '', str(val)))


try:
    df = pd.read_csv(io.StringIO(csv_content))
    CAR_DB = []
    for index, row in df.iterrows():
        CAR_DB.append({
            "id": index,
            "model": f"{row['Make & model']} ({row['Year']})",
            "range_km": clean_num(row['Range (Est. Real/WLTP)']),
            "battery_kwh": clean_num(row['Battery Capacity (Net kWh)']),
            "charging_kw": clean_num(row['Max Charging Speed (DC kW)']),
            "consumption": clean_num(row['Consumption (kWh/100 km)']),
            "cruise_kmh": clean_num(row['Typical avg cruise (km/h)']),
        })
    print(f"✅ Embedded EV DB loaded: {len(CAR_DB)} cars")
except Exception as e:
    print(f"❌ EV CSV Data Error: {e}")
    CAR_DB = []

# ==========================================
# 2. Excel DB for AI chat (Car list..xlsx)
# ==========================================
EXCEL_FILE = os.path.join(BASE_DIR, "Car list..xlsx")


def clean_number(value):
    if pd.isna(value):
        return 0
    if isinstance(value, (int, float)):
        return value
    s = str(value)
    nums = re.findall(r"[-+]?\d*\.\d+|\d+", s)
    return float(nums[0]) if nums else 0


print(f"📂 Loading AI-chat car database from {os.path.basename(EXCEL_FILE)}...")
try:
    car_df = pd.read_excel(EXCEL_FILE)
    car_df.columns = car_df.columns.astype(str).str.strip()
    print(f"✅ AI-chat car DB loaded: {len(car_df)} rows.")
except Exception as e:
    print(f"⚠️ WARNING: Could not load Excel file. {e}")
    car_df = pd.DataFrame()


def find_car_in_text(user_text: str):
    """يحاول يلقط اسم سيارة من النص ويطابقها مع ملف الإكسل."""
    if car_df.empty:
        return None

    txt = user_text.lower()
    best = None
    longest = 0

    for _, row in car_df.iterrows():
        try:
            name = str(row.iloc[0]).strip()
        except Exception:
            continue
        if len(name) < 3 or name.isdigit():
            continue
        if name.lower() in txt and len(name) > longest:
            longest = len(name)
            best = row.to_dict()
    return best


# ==========================================
# 3. HTML FRONTEND (UI + Map + Chatbot)
# ==========================================
html_content = r"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>EV Planner Pro + Assistant</title>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.7.1/dist/leaflet.css" />
    <style>
        body {
            font-family: 'Segoe UI', system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
            margin: 0;
            height: 100vh;
            overflow: hidden;
            background: #000;
        }
        #map {
            position: fixed;
            inset: 0;
            z-index: 0;
        }
        .control-panel {
            position: absolute;
            top: 16px;
            left: 16px;
            width: 380px;
            max-height: calc(100vh - 32px);
            background: rgba(255, 255, 255, 0.92);
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border-radius: 16px;
            box-shadow: 0 12px 35px rgba(0, 0, 0, 0.25);
            padding: 18px 18px 14px;
            display: flex;
            flex-direction: column;
            z-index: 1000;
            overflow-y: auto;
        }
        .panel-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            margin-bottom: 10px;
        }
        .panel-title {
            display: flex;
            flex-direction: column;
            gap: 2px;
        }
        .panel-title h2 {
            color: #1a237e;
            margin: 0;
            font-size: 1.3rem;
            font-weight: 700;
        }
        .panel-title span {
            font-size: 0.78rem;
            color: #546e7a;
        }
        .status-badge {
            font-size: 0.7rem;
            background: #e1f5fe;
            color: #0288d1;
            padding: 4px 10px;
            border-radius: 999px;
            font-weight: 600;
            white-space: nowrap;
        }
        .field-group {
            margin-top: 10px;
        }
        label {
            font-weight: 600;
            font-size: 0.82rem;
            color: #455a64;
            display: block;
            margin-bottom: 4px;
        }
        select {
            width: 100%;
            padding: 9px 10px;
            margin-top: 2px;
            border: 1px solid #cfd8dc;
            border-radius: 10px;
            font-size: 0.85rem;
            outline: none;
            transition: 0.16s border-color, 0.16s box-shadow, 0.16s background;
            background: #fafbfc;
        }
        select:focus {
            border-color: #1976d2;
            box-shadow: 0 0 0 1px rgba(25, 118, 210, 0.3);
            background: #ffffff;
        }
        button.run-btn {
            width: 100%;
            padding: 11px;
            margin-top: 14px;
            background: linear-gradient(135deg, #1976d2, #0d47a1);
            color: white;
            border: none;
            border-radius: 999px;
            font-weight: 600;
            cursor: pointer;
            font-size: 0.92rem;
            letter-spacing: 0.02em;
            box-shadow: 0 8px 18px rgba(25, 118, 210, 0.35);
            transition: 0.18s transform, 0.18s box-shadow, 0.18s opacity;
        }
        button.run-btn:hover {
            transform: translateY(-1px);
            box-shadow: 0 10px 24px rgba(25, 118, 210, 0.45);
            opacity: 0.97;
        }
        button.run-btn:active {
            transform: translateY(0);
            box-shadow: 0 4px 10px rgba(25, 118, 210, 0.35);
        }
        .maintenance-box {
            margin-top: 14px;
            background: #fff8e1;
            padding: 10px 11px;
            border-radius: 12px;
            border: 1px solid #ffe082;
        }
        .m-title {
            font-weight: 700;
            color: #f57f17;
            font-size: 0.8rem;
            margin-bottom: 6px;
            display: flex;
            align-items: center;
            gap: 6px;
        }
        .checkbox-grid {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 4px 10px;
        }
        .station-check {
            display: flex;
            align-items: center;
            gap: 6px;
            font-size: 0.8rem;
            cursor: pointer;
            color: #546e7a;
        }
        .station-check input {
            width: auto;
            margin: 0;
        }
        .alert {
            margin-top: 10px;
            padding: 9px 10px;
            border-radius: 10px;
            font-size: 0.8rem;
            display: none;
            line-height: 1.5;
        }
        .alert-error {
            background: #ffebee;
            color: #c62828;
            border: 1px solid #ef9a9a;
        }
        .alert-success {
            background: #e8f5e9;
            color: #2e7d32;
            border: 1px solid #a5d6a7;
        }
        #timeBox {
            background: #e3f2fd;
            color: #0d47a1;
            border: 1px solid #90caf9;
        }
        .loading {
            display: none;
            text-align: center;
            margin-top: 8px;
            font-weight: 600;
            font-size: 0.8rem;
            color: #546e7a;
        }
        .car-icon {
            font-size: 40px;
            line-height: 40px;
            text-align: center;
            transform: translate(-50%, -50%);
        }
        .bottom-bar {
            position: absolute;
            left: 50%;
            bottom: 16px;
            transform: translateX(-50%);
            min-width: 260px;
            max-width: 420px;
            background: rgba(0, 0, 0, 0.72);
            color: #e3f2fd;
            border-radius: 999px;
            padding: 8px 16px;
            font-size: 0.8rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            z-index: 900;
        }
        .bottom-bar span.label {
            color: #90caf9;
        }
        .bottom-bar span.value {
            font-weight: 600;
        }

        /* CHATBOT PANEL */
        .chat-widget {
            position: absolute;
            right: 16px;
            bottom: 76px;
            width: 320px;
            max-height: 420px;
            background: rgba(255, 255, 255, 0.95);
            border-radius: 16px;
            box-shadow: 0 12px 30px rgba(0,0,0,0.35);
            display: none; /* يبدأ مغلق */
            flex-direction: column;
            overflow: hidden;
            z-index: 1100;
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
        }
        .chat-header {
            padding: 8px 10px;
            background: linear-gradient(135deg, #1976d2, #0d47a1);
            color: #fff;
            font-size: 0.9rem;
            font-weight: 600;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
        }
        .chat-header-left {
            display: flex;
            flex-direction: column;
            gap: 2px;
        }
        .chat-header-left span.sub {
            font-size: 0.75rem;
            opacity: 0.85;
        }
        .chat-close-btn {
            border: none;
            background: transparent;
            color: #e3f2fd;
            font-size: 1rem;
            cursor: pointer;
            padding: 0 4px;
        }
        .chat-body {
            flex: 1;
            padding: 8px 10px;
            overflow-y: auto;
            background: #f5f7fa;
        }
        .chat-msg {
            margin-bottom: 6px;
            display: flex;
        }
        .chat-msg.user {
            justify-content: flex-end;
        }
        .chat-msg.assistant {
            justify-content: flex-start;
        }
        .chat-bubble {
            max-width: 80%;
            padding: 6px 9px;
            border-radius: 12px;
            font-size: 0.8rem;
            line-height: 1.4;
            box-shadow: 0 1px 3px rgba(0,0,0,0.12);
            word-wrap: break-word;
            white-space: pre-wrap;
        }
        .chat-msg.user .chat-bubble {
            background: #1976d2;
            color: #fff;
            border-bottom-right-radius: 2px;
        }
        .chat-msg.assistant .chat-bubble {
            background: #ffffff;
            color: #263238;
            border-bottom-left-radius: 2px;
        }
        .chat-input {
            display: flex;
            gap: 4px;
            padding: 6px 8px 8px;
            border-top: 1px solid #e0e0e0;
            background: #fafafa;
        }
        .chat-input input {
            flex: 1;
            border-radius: 999px;
            border: 1px solid #cfd8dc;
            padding: 6px 10px;
            font-size: 0.8rem;
            outline: none;
        }
        .chat-input button {
            border-radius: 999px;
            border: none;
            padding: 6px 10px;
            font-size: 0.8rem;
            background: #1976d2;
            color: #fff;
            cursor: pointer;
            font-weight: 600;
        }
        .chat-input button:disabled {
            opacity: 0.6;
            cursor: default;
        }
        .chat-car-card {
            margin-top: 4px;
            padding: 4px 6px;
            background: #e3f2fd;
            border-radius: 8px;
            font-size: 0.75rem;
            color: #0d47a1;
        }

        /* زر دائرة لفتح الشات */
        .chat-toggle {
            position: absolute;
            right: 16px;
            bottom: 16px;
            width: 54px;
            height: 54px;
            border-radius: 50%;
            background: linear-gradient(135deg, #1976d2, #0d47a1);
            box-shadow: 0 10px 25px rgba(0,0,0,0.35);
            display: flex;
            align-items: center;
            justify-content: center;
            color: #fff;
            font-size: 1.6rem;
            cursor: pointer;
            z-index: 1150;
        }
        .chat-toggle span {
            transform: translateY(1px);
        }
    </style>
</head>
<body>

<div id="map"></div>

<div class="control-panel">
    <div class="panel-header">
        <div class="panel-title">
            <h2>EV Planner Pro</h2>
            <span>Route: Riyadh → Jeddah (fixed)</span>
        </div>
        <div class="status-badge">LIVE SIM</div>
    </div>

    <div class="field-group">
        <label>🚗 Vehicle Model</label>
        <select id="carSelect"></select>
    </div>

    <div class="maintenance-box">
        <div class="m-title">
            <span>🛠️ Station Maintenance</span>
        </div>
        <div class="checkbox-grid" id="mGrid"></div>
    </div>

    <button class="run-btn" onclick="runSimulation()">Optimize Route</button>
    <div id="loading" class="loading">Calculating...</div>

    <div id="statusBox" class="alert"></div>
    <div id="timeBox" class="alert"></div>
</div>

<div class="bottom-bar" id="bottomBar" style="display:none;">
    <span class="label">Last stop done:</span>
    <span class="value" id="nextEtaLabel">--</span>
    <span class="label">Total trip:</span>
    <span class="value" id="totalDriveLabel">--</span>
</div>

<!-- زر فتح الشات -->
<div class="chat-toggle" id="chatToggle" onclick="toggleChat(true)">
    <span>💬</span>
</div>

<!-- لوحة الشات -->
<div class="chat-widget" id="chatWidget">
    <div class="chat-header">
        <div class="chat-header-left">
            <div>EV Assistant</div>
            <span class="sub">اسأل عن الرحلة، الشحن، السيارة...</span>
        </div>
        <button class="chat-close-btn" onclick="toggleChat(false)">✕</button>
    </div>
    <div class="chat-body" id="chatBody">
        <div class="chat-msg assistant">
            <div class="chat-bubble">
                أهلاً 👋 أنا مساعد الرحلات الكهربائية.
                اكتب مثلاً:
                "أبي أروح من الرياض إلى جدة بسيارة Tesla Model 3 وبطاريتي 60٪"
            </div>
        </div>
    </div>
    <div class="chat-input">
        <input id="chatInput" type="text" placeholder="اكتب سؤالك..." 
               onkeydown="if(event.key==='Enter'){ sendChat(); }">
        <button id="chatSendBtn" onclick="sendChat()">Send</button>
    </div>
</div>

<script src="https://unpkg.com/leaflet@1.7.1/dist/leaflet.js"></script>
<script>
    let map = L.map('map').setView([24.1500, 43.0], 6);
    L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png').addTo(map);
    let layers = L.layerGroup().addTo(map);

    let cars = [];
    let maintenanceState = new Set();

    let carMarker = null;
    let carAnimInterval = null;
    let stationTimes = [];
    let driveMinutesGlobal = 0;
    let chargeMinutesGlobal = 0;

    const carIcon = L.divIcon({
        className: 'car-icon',
        html: '🚗',
        iconSize: [60, 60],
        iconAnchor: [30, 30]
    });

    const START = {lat: 24.1500, lon: 47.3100};
    const END   = {lat: 21.5433, lon: 39.1728};

    fetch('/api/cars').then(r => r.json()).then(data => {
        cars = data;
        let sel = document.getElementById('carSelect');
        data.forEach((c, i) => {
            let opt = document.createElement('option');
            opt.value = i;
            opt.text = c.model;
            sel.add(opt);
        });
        generateMaintenanceGrid();
    });

    function generateMaintenanceGrid() {
        let grid = document.getElementById('mGrid');
        grid.innerHTML = '';
        for (let i = 0; i < 10; i++) {
            let div = document.createElement('div');
            div.className = 'station-check';
            div.innerHTML = `<input type="checkbox" onchange="toggleStation(${i})" id="st_${i}"> Station ${i+1}`;
            grid.appendChild(div);
        }
    }

    function toggleStation(id) {
        if (maintenanceState.has(id)) maintenanceState.delete(id);
        else maintenanceState.add(id);
    }

    function runSimulation() {
        let idx = document.getElementById('carSelect').value;
        if (idx === "") return;

        document.getElementById('loading').style.display = 'block';
        document.getElementById('statusBox').style.display = 'none';
        document.getElementById('timeBox').style.display = 'none';
        document.getElementById('bottomBar').style.display = 'none';

        if (carAnimInterval) {
            clearInterval(carAnimInterval);
            carAnimInterval = null;
        }
        if (carMarker) {
            layers.removeLayer(carMarker);
            carMarker = null;
        }
        stationTimes = [];
        driveMinutesGlobal = 0;
        chargeMinutesGlobal = 0;

        fetch('/api/simulate', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                car_index: idx,
                start_lat: START.lat, start_lon: START.lon,
                end_lat: END.lat,     end_lon: END.lon,
                disabled_stations: Array.from(maintenanceState)
            })
        })
        .then(r => r.json())
        .then(data => {
            document.getElementById('loading').style.display = 'none';
            if (data.error) { alert(data.error); return; }

            layers.clearLayers();

            let pathColor = data.status === "IMPOSSIBLE" ? '#c62828' : '#2ecc71';
            let latlngs = data.path.map(p => [p[1], p[0]]);
            L.polyline(latlngs, {color: pathColor, weight: 5, opacity: 0.85}).addTo(layers);
            map.fitBounds(latlngs, {padding: [60, 60]});

            data.stations.forEach((s, i) => {
                let fill;
                let radius;

                if (s.status === 'DISABLED') {
                    fill = '#444'; radius = 6;
                } else if (s.status === 'REQUIRED') {
                    fill = '#2ecc71'; radius = 10;
                } else {
                    fill = '#bdc3c7'; radius = 6;
                }

                let popupTxt = `<b>Station ${i+1}</b><br>Status: ${s.status}`;
                if (s.charge_time_min) {
                    popupTxt += `<br>⏱️ Charge Time: <b>${Math.round(s.charge_time_min)} mins</b>`;
                    popupTxt += `<br>🔋 Energy: ${s.kwh_added.toFixed(1)} kWh`;
                    popupTxt += `<br>⚡ Cons: ${s.consumption} kWh/100km`;
                }

                L.circleMarker([s.lat, s.lon], {
                    color: '#fff', fillColor: fill, fillOpacity: 1, radius: radius, weight: 2
                }).addTo(layers).bindPopup(popupTxt);
            });

            let box = document.getElementById('statusBox');
            box.style.display = 'block';
            if (data.status === "IMPOSSIBLE") {
                box.className = "alert alert-error";
                box.innerHTML =
                    `❌ <b>IMPOSSIBLE ROUTE</b><br>Gap of <b>${Math.round(data.max_gap)} km</b>` +
                    ` exceeds car range of <b>${Math.round(data.car_range)} km</b>.<br>` +
                    `Please enable Station ${data.failed_at_station + 1}.`;
            } else {
                box.className = "alert alert-success";
                box.innerHTML =
                    `✅ <b>Route Possible</b><br>Stops: ${data.stops_count}` +
                    `<br>Total Charging Time only: <b>${Math.round(data.total_time)} mins</b>`;
            }

            startCarAnimation(latlngs, data.stations, data.total_dist_km, data.drive_speed_kmh);
        });
    }

    function formatMinutes(mins) {
        const total = Math.round(mins);
        const h = Math.floor(total / 60);
        const m = total % 60;
        if (h > 0) return h + "h " + m + "m";
        return m + "m";
    }

    function updateTimePanel(stations, stationTimes, totalMinutesSoFar) {
        let box = document.getElementById('timeBox');
        box.style.display = 'block';
        let html = "<b>⏱️ Time to finish each stop</b><br>";

        stations.forEach((s, idx) => {
            const st = stationTimes[idx];
            if (st != null) {
                html += `Station ${idx+1}: <b>${formatMinutes(st.total)}</b>`;
                if (st.charge > 0) {
                    html += ` (charge: ${formatMinutes(st.charge)})`;
                }
                if (s.status === 'REQUIRED') html += " [required]";
                html += "<br>";
            } else {
                html += `Station ${idx+1}: --<br>`;
            }
        });

        html += `<br><b>Driving only:</b> ${formatMinutes(driveMinutesGlobal)}<br>`;
        html += `<b>Charging only:</b> ${formatMinutes(chargeMinutesGlobal)}<br>`;
        html += `<b>Total trip:</b> ${formatMinutes(totalMinutesSoFar)}`;
        box.innerHTML = html;

        const bottomBar = document.getElementById('bottomBar');
        const nextEtaLabel = document.getElementById('nextEtaLabel');
        const totalDriveLabel = document.getElementById('totalDriveLabel');
        bottomBar.style.display = 'flex';

        let lastDone = null;
        for (let i = stationTimes.length - 1; i >= 0; i--) {
            if (stationTimes[i] != null) {
                lastDone = stationTimes[i].total;
                break;
            }
        }

        if (lastDone == null) {
            nextEtaLabel.textContent = '--';
        } else {
            nextEtaLabel.textContent = formatMinutes(lastDone);
        }
        totalDriveLabel.textContent = formatMinutes(totalMinutesSoFar);
    }

    function startCarAnimation(latlngs, stations, totalDistKm, speedKmh) {
        if (!latlngs || latlngs.length === 0) return;

        const intervalMs = 30;

        carMarker = L.marker(latlngs[0], {icon: carIcon}).addTo(layers);

        const steps = latlngs.length - 1;
        const distPerStep = totalDistKm / Math.max(steps, 1);
        const v = speedKmh > 0 ? speedKmh : 110;
        const minutesPerStep = (distPerStep / v) * 60;

        stationTimes = new Array(stations.length).fill(null);
        let i = 0;
        let driveMinutes = 0;
        let chargeMinutes = 0;
        driveMinutesGlobal = 0;
        chargeMinutesGlobal = 0;
        let pauseFrames = 0;

        carAnimInterval = setInterval(() => {
            if (pauseFrames > 0) {
                pauseFrames--;
                updateTimePanel(stations, stationTimes, driveMinutes + chargeMinutes);
                return;
            }

            i++;
            if (i >= latlngs.length) {
                clearInterval(carAnimInterval);
                carAnimInterval = null;
                driveMinutesGlobal = driveMinutes;
                chargeMinutesGlobal = chargeMinutes;
                updateTimePanel(stations, stationTimes, driveMinutes + chargeMinutes);
                return;
            }

            carMarker.setLatLng(latlngs[i]);

            driveMinutes += minutesPerStep;

            stations.forEach((s, idx) => {
                const pathIdx = (typeof s.path_idx === 'number') ? s.path_idx : 0;
                if (!s._visited && i >= pathIdx) {
                    s._visited = true;
                    carMarker.setLatLng([s.lat, s.lon]);

                    let stationCharge = s.charge_time_min ? s.charge_time_min : 0;

                    if (stationCharge > 0) {
                        chargeMinutes += stationCharge;

                        let pauseSeconds = stationCharge / 10.0;
                        if (pauseSeconds < 3) pauseSeconds = 3;
                        if (pauseSeconds > 10) pauseSeconds = 10;
                        pauseFrames += Math.round((pauseSeconds * 1000) / intervalMs);
                    }

                    stationTimes[idx] = {
                        total: driveMinutes + chargeMinutes,
                        drive: driveMinutes,
                        charge: stationCharge
                    };
                }
            });

            driveMinutesGlobal = driveMinutes;
            chargeMinutesGlobal = chargeMinutes;

            updateTimePanel(stations, stationTimes, driveMinutes + chargeMinutes);
        }, intervalMs);
    }

    // ======== CHATBOT =========
    const chatWidget = document.getElementById('chatWidget');
    const chatToggle = document.getElementById('chatToggle');
    const chatBody = document.getElementById('chatBody');
    const chatInput = document.getElementById('chatInput');
    const chatSendBtn = document.getElementById('chatSendBtn');

    function toggleChat(forceOpen) {
        const shouldOpen = (typeof forceOpen === 'boolean')
            ? forceOpen
            : (chatWidget.style.display === 'none' || chatWidget.style.display === '');
        if (shouldOpen) {
            chatWidget.style.display = 'flex';
            chatToggle.style.display = 'none';
            chatInput.focus();
        } else {
            chatWidget.style.display = 'none';
            chatToggle.style.display = 'flex';
        }
    }

    function addChatBubble(sender, text, carData) {
        const msgDiv = document.createElement('div');
        msgDiv.className = 'chat-msg ' + sender;

        const bubble = document.createElement('div');
        bubble.className = 'chat-bubble';
        bubble.textContent = text;

        msgDiv.appendChild(bubble);

        if (sender === 'assistant' && carData) {
            const card = document.createElement('div');
            card.className = 'chat-car-card';

            try {
                const keys = Object.keys(carData);
                const name = carData[keys[0]];

                const batt = carData['Battery Capacity (Net kWh)'] || carData['Battery Capacity'] || '';
                const cons = carData['Consumption (kWh/100 km)'] || '';
                const rng  = carData['Range (Est. Real/WLTP)'] || carData['Range'] || '';
                const cruise = carData['Typical avg cruise (km/h)'] || '';
                const chg = carData['Charging Time (10-80% min)'] || '';

                card.innerHTML =
                    `<b>${name}</b><br>` +
                    (batt ? `🔋 Battery: ${batt}<br>` : '') +
                    (cons ? `⚡ Cons: ${cons}<br>` : '') +
                    (rng  ? `🛣️ Range: ${rng}<br>` : '') +
                    (cruise ? `🚀 Cruise: ${cruise}<br>` : '') +
                    (chg ? `🔌 Charge 10–80%: ${chg}` : '');
            } catch (e) {
                card.textContent = 'Car data detected.';
            }

            bubble.appendChild(card);
        }

        chatBody.appendChild(msgDiv);
        chatBody.scrollTop = chatBody.scrollHeight;
    }

    function setChatLoading(isLoading) {
        chatSendBtn.disabled = isLoading;
        chatInput.disabled = isLoading;
        chatSendBtn.textContent = isLoading ? '...' : 'Send';
    }

    function sendChat() {
        const text = chatInput.value.trim();
        if (!text) return;

        addChatBubble('user', text);
        chatInput.value = '';
        setChatLoading(true);

        fetch('/api/chat_request', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({message: text})
        })
        .then(r => r.json())
        .then(data => {
            const reply = data.reply || 'No reply.';
            const carData = data.car_data || null;
            addChatBubble('assistant', reply, carData);
        })
        .catch(err => {
            console.error(err);
            addChatBubble('assistant', '⚠️ حصل خطأ في الاتصال بالسيرفر.');
        })
        .finally(() => {
            setChatLoading(false);
            chatInput.focus();
        });
    }
</script>
</body>
</html>
"""

with open(os.path.join(TEMPLATES_DIR, "index.html"), "w", encoding="utf-8") as f:
    f.write(html_content)

# ==========================================
# 4. Flask BACKEND
# ==========================================
app = Flask(__name__, template_folder=TEMPLATES_DIR)
CORS(app)


def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/cars")
def api_cars():
    return jsonify(CAR_DB)


@app.route("/api/simulate", methods=["POST"])
def api_simulate():
    try:
        data = request.json
        car = CAR_DB[int(data["car_index"])]
        disabled_indices = set(data.get("disabled_stations", []))

        drive_speed_kmh = car.get("cruise_kmh", 100.0)

        url = (
            f"http://router.project-osrm.org/route/v1/driving/"
            f"{data['start_lon']},{data['start_lat']};"
            f"{data['end_lon']},{data['end_lat']}"
        )
        resp = requests.get(url, params={"overview": "full", "geometries": "geojson"}, timeout=20)

        if resp.status_code != 200:
            return jsonify({"error": "Map Service Offline"}), 503

        geo = resp.json()["routes"][0]["geometry"]["coordinates"]

        total_dist = 0.0
        dists = [0.0]
        for i in range(len(geo) - 1):
            d = haversine(geo[i][1], geo[i][0], geo[i + 1][1], geo[i + 1][0])
            total_dist += d
            dists.append(total_dist)

        step = total_dist / 11.0
        stations = []

        for i in range(1, 11):
            target_km = i * step
            idx = 0
            while idx < len(dists) - 1 and dists[idx + 1] < target_km:
                idx += 1
            ratio = (target_km - dists[idx]) / (dists[idx + 1] - dists[idx]) if (dists[idx + 1] - dists[idx]) > 0 else 0
            lon = geo[idx][0] + (geo[idx + 1][0] - geo[idx][0]) * ratio
            lat = geo[idx][1] + (geo[idx + 1][1] - geo[idx][1]) * ratio

            status = "AVAILABLE"
            if (i - 1) in disabled_indices:
                status = "DISABLED"

            stations.append(
                {
                    "lat": lat,
                    "lon": lon,
                    "km": target_km,
                    "status": status,
                    "id": i - 1,
                    "path_idx": idx,
                }
            )

        current_km = 0.0
        range_km = car["range_km"] * 0.90
        targets = stations + [{"lat": 0, "lon": 0, "km": total_dist, "status": "DESTINATION"}]

        last_stop_idx = -1
        total_charge_time = 0.0
        stops_count = 0

        sim_status = "POSSIBLE"
        max_gap_found = 0.0
        failed_station = -1

        while True:
            furthest_idx = -1

            for i in range(last_stop_idx + 1, len(targets)):
                dist_needed = targets[i]["km"] - current_km

                if dist_needed > range_km:
                    if furthest_idx == -1:
                        sim_status = "IMPOSSIBLE"
                        max_gap_found = dist_needed
                        failed_station = targets[i].get("id", 99)
                    break

                if targets[i]["status"] != "DISABLED":
                    furthest_idx = i

            if sim_status == "IMPOSSIBLE":
                break
            if furthest_idx == len(targets) - 1:
                break

            stop = targets[furthest_idx]
            stop["status"] = "REQUIRED"

            dist_covered = stop["km"] - current_km

            kwh_used = (dist_covered / 100.0) * car["consumption"]
            time_min = (kwh_used / car["charging_kw"]) * 60.0

            stop["charge_time_min"] = time_min
            stop["kwh_added"] = kwh_used
            stop["consumption"] = car["consumption"]
            total_charge_time += time_min
            stops_count += 1

            current_km = stop["km"]
            last_stop_idx = furthest_idx

        return jsonify(
            {
                "path": geo,
                "stations": stations,
                "status": sim_status,
                "max_gap": max_gap_found,
                "car_range": range_km,
                "failed_at_station": failed_station,
                "total_time": total_charge_time,
                "stops_count": stops_count,
                "drive_speed_kmh": drive_speed_kmh,
                "total_dist_km": total_dist,
            }
        )

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ==========================================
# 5. Chatbot Endpoint
# ==========================================
@app.route("/api/chat_request", methods=["POST"])
def api_chat_request():
    try:
        user_input = request.json.get("message", "").strip()
        if not user_input:
            return jsonify({"reply": "اكتب سؤالك أولاً."})

        found_car_row = find_car_in_text(user_input)
        car_data = None
        if found_car_row:
            car_data = found_car_row
            try:
                car_name = list(found_car_row.values())[0]
                print("\n" + "=" * 40)
                print(f"🚗 CAR DETECTED IN CHAT: {car_name}")
                print("=" * 40 + "\n")
            except Exception:
                pass

        system_prompt = """
You are an AI assistant specialized in electric vehicles and trip planning.
You speak Arabic and English.
Always answer in the same language the user used.
Be friendly, clear, and helpful like ChatGPT.

You can:
- Explain EV concepts (battery, kWh, range, fast charging, etc.).
- Help with planning trips between cities.
- Comment on the suitability of a car for a route if the user mentions the car and SOC.

Do NOT output JSON. Just natural text answer.
"""

        response = client.chat.completions.create(
            model=LOCAL_MODEL_ID,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_input},
            ],
            temperature=0.4,
            max_tokens=600,
        )

        reply_text = response.choices[0].message.content.strip()

        out = {"reply": reply_text}
        if car_data:
            out["car_data"] = car_data

        return jsonify(out)

    except Exception as e:
        print("Chat error:", e)
        return jsonify({"reply": "⚠️ حصل خطأ أثناء معالجة الرسالة."})


# ==========================================
# 6. RUN
# ==========================================
if __name__ == "__main__":
    print("🚀 EV Planner + AI Chat server running on http://127.0.0.1:5050")
    app.run(host="0.0.0.0", port=5050, debug=True)
