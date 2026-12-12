#!/bin/bash
sudo apt-get install -y unclutter
cd ~/clock-dashboard
pkill -f "python3 server.py"
pkill -f "node afk-bot.js"
pkill -f "unclutter"

cat << 'EOF' > server.py
import http.server, socketserver, subprocess, json
class H(http.server.SimpleHTTPRequestHandler):
    def do_GET(s):
        if s.path=="/api/music":
            s.send_response(200)
            s.send_header("Content-type","application/json")
            s.end_headers()
            try: t=subprocess.check_output(["playerctl","metadata","--format","⚛ {artist} - {title}"],timeout=1).decode().strip()
            except: t=""
            s.wfile.write(json.dumps({"track":t}).encode())
        else: super().do_GET()
socketserver.TCPServer.allow_reuse_address=True
socketserver.TCPServer(("",8080),H).server_forever()
EOF

cat << 'EOF' > index.html
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Night Clock</title><style>*{box-sizing:border-box;cursor:none!important}body{margin:0;background:#030303;color:#aaa;font-family:Arial;height:100vh;display:flex;align-items:center;justify-content:center;text-align:center;overflow:hidden}main{width:100%;padding:24px}.city{font-size:clamp(12px,2vw,18px);letter-spacing:.35em;color:#777}#time{font-size:clamp(64px,15vw,180px);font-weight:200;letter-spacing:-.06em;color:#dedede;margin:24px 0}#date{font-size:clamp(13px,2vw,20px);letter-spacing:.18em;color:#777}#weather{margin-top:42px;font-size:clamp(14px,2.5vw,24px);color:#999}#music{margin-top:24px;font-size:clamp(14px,2vw,20px);color:#dedede;letter-spacing:.05em;height:30px;transition:opacity .%s}#status{margin-top:50px;font-size:12px;letter-spacing:.16em;color:#444}</style></head><body><main><div class="city">KATHMANDU · NEPAL</div><div id="time">--:-- --</div><div id="date">LOADING DATE</div><div id="weather">Weather loading…</div><div id="music"></div><div id="status">NIGHT DISPLAY</div></main><script>const $=id=>document.getElementById(id);function tick(){const d=new Date();$("time").textContent=d.toLocaleTimeString("en-US",{timeZone:"Asia/Kathmandu",hour:"2-digit",minute:"2-digit"});$("date").textContent=d.toLocaleDateString("en-US",{timeZone:"Asia/Kathmandu",weekday:"long",month:"long",day:"numeric"}).toUpperCase()} async function w(){try{const r=await fetch("https://api.open-meteo.com/v1/forecast?latitude=27.7172&longitude=85.3240&current=temperature_2m,weather_code");const d=(await r.json()).current;const wc={0:'Clear sky',1:'Mostly clear',2:'tPartly cloudy',3:'Overcast',45:'Fog',48:'Fog',51:'Drizzle',53:'Drizzle',55:'Drizzle',61:'Rain',63:'Rain',65:'Heavy rain',71:'Snow',80:'Showers',95:'Thunderstorm'};$("weather").textContent=`${Math.round(d.temperature_2m)}°C · ${wc[d.weather_code]||'Current conditions'}`}catch(e){}} async function m(){try{const r=await fetch("/api/music");const d=await r.json();$("music").textContent=d.track;$("music").style.opacity=d.track?1:0}catch(e){}} tick();w();m();setInterval(tick,1000);setInterval(w,900000);setInterval(m,3000);</script></body></html>
EOF

export DISPLAY=:0
export XAUTHORITY=/home/aamps/.Xauthority

nohup unclutter -idle 0.1 -root >/dev/null 2>&1 &
nohup python3 server.py > server.log 2>&1 &
sleep 2
nohup firefox --kiosk "http://localhost:8080" >/dev/null 2>&1 &

cd ~/minecraft-bot
nohup node afk-bot.js > bot.log 2>&1 &
echo "All services have been started successfully."
