#!/usr/bin/env python3
"""
Arduino IDE Launcher, ESP32/Arduino COM Port Detector & Sketch Writer for Jarvis.
Supports Windows, Linux, and macOS with zero-dependency OS-native fallbacks.
"""

import glob
import json
import os
import platform
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple

IS_WINDOWS = platform.system() == "Windows"
IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"

# USB VID:PID & keyword mapping for common Arduino & ESP32 USB-to-UART bridges
_USB_CHIP_TABLE: List[Tuple[Tuple[str, ...], str, str]] = [
    (("303A", "ESPRESSIF", "USB JTAG"), "ESP32 (Native USB-JTAG/CDC)", "Espressif USB"),
    (("10C4", "CP210", "SILICON LABS"), "ESP32 / ESP8266", "CP210x USB-to-UART"),
    (("1A86", "CH340", "CH341", "CH9102", "WCH.CN"), "ESP32 or Arduino Clone", "CH340/CH9102 USB-Serial"),
    (("2341", "2A03", "ARDUINO"), "Official Arduino", "Arduino USB"),
    (("0403", "FTDI", "FT232"), "Arduino / ESP32", "FTDI FT232R USB-Serial"),
]


def _classify_port(description: str, hwid: str) -> Tuple[str, str]:
    """Classify a serial port into (board_guess, usb_chip) from description/HWID."""
    haystack = f"{description} {hwid}".upper()
    for tokens, board_guess, chip_name in _USB_CHIP_TABLE:
        if any(tok in haystack for tok in tokens):
            return board_guess, chip_name
    return "Generic Serial Device", "USB-Serial"


def find_arduino_ide_executable() -> Optional[str]:
    """Locate the Arduino IDE executable on Windows, macOS, or Linux."""
    for cmd in ("arduino-ide", "arduino"):
        found = shutil.which(cmd)
        if found:
            return found

    if IS_WINDOWS:
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        prog_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        candidates = [
            os.path.join(prog_files, "Arduino IDE", "Arduino IDE.exe"),
            os.path.join(local_app, "Programs", "Arduino IDE", "Arduino IDE.exe"),
            os.path.join(prog_x86, "Arduino IDE", "Arduino IDE.exe"),
            os.path.join(prog_x86, "Arduino", "arduino.exe"),
            os.path.join(prog_files, "Arduino", "arduino.exe"),
        ]
        for path in candidates:
            if path and os.path.isfile(path):
                return path
    elif IS_MACOS:
        for path in (
            "/Applications/Arduino IDE.app/Contents/MacOS/Arduino IDE",
            "/Applications/Arduino IDE.app",
            "/Applications/Arduino.app",
        ):
            if os.path.exists(path):
                return path
    else:
        home = os.path.expanduser("~")
        for path in (
            os.path.join(home, ".local", "bin", "arduino-ide"),
            os.path.join(home, "Applications", "arduino-ide.AppImage"),
            "/usr/local/bin/arduino-ide",
            "/usr/bin/arduino",
            "/snap/bin/arduino",
        ):
            if os.path.exists(path):
                return path
    return None


def open_arduino_ide(sketch_path: str = "") -> str:
    """Launch Arduino IDE, optionally opening a specific .ino sketch file."""
    exe = find_arduino_ide_executable()
    target = os.path.abspath(sketch_path) if sketch_path and os.path.exists(sketch_path) else ""

    if not exe:
        if IS_WINDOWS and target:
            os.startfile(target)  # type: ignore[attr-defined]
            return f"Opened {os.path.basename(target)} with the default Windows handler (Arduino IDE executable not found)."
        return "Arduino IDE is not installed or could not be found on this system."

    try:
        if IS_MACOS and exe.endswith(".app"):
            cmd = ["open", "-a", exe] + ([target] if target else [])
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif IS_WINDOWS:
            cmd = [exe] + ([target] if target else [])
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
        else:
            cmd = [exe] + ([target] if target else [])
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

        if target:
            return f"Opened Arduino IDE with sketch {os.path.basename(target)}."
        return "Opened Arduino IDE."
    except Exception as e:
        return f"Failed to launch Arduino IDE: {e}"


def _detect_via_arduino_cli() -> Dict[str, Dict[str, Any]]:
    """Query `arduino-cli board list --format json` if available."""
    results: Dict[str, Dict[str, Any]] = {}
    cli = shutil.which("arduino-cli")
    if not cli:
        return results
    try:
        proc = subprocess.run([cli, "board", "list", "--format", "json"], capture_output=True, text=True, timeout=6)
        if proc.returncode != 0 or not proc.stdout.strip():
            return results
        data = json.loads(proc.stdout)
        ports_list = data if isinstance(data, list) else data.get("detected_ports", [])
        for entry in ports_list:
            port_info = entry.get("port", {})
            addr = port_info.get("address") or ""
            if not addr:
                continue
            boards = entry.get("matching_boards") or []
            board_name = boards[0].get("name", "") if boards else ""
            fqbn = boards[0].get("fqbn", "") if boards else ""
            results[addr] = {
                "port": addr,
                "protocol": port_info.get("protocol", "serial"),
                "board_name": board_name,
                "fqbn": fqbn,
            }
    except Exception:
        pass
    return results


def _detect_via_pyserial() -> List[Dict[str, Any]]:
    """Enumerate serial ports via pyserial if installed."""
    ports: List[Dict[str, Any]] = []
    try:
        import serial.tools.list_ports  # type: ignore

        for p in serial.tools.list_ports.comports():
            desc = p.description or ""
            hwid = p.hwid or ""
            board_guess, chip = _classify_port(desc, hwid)
            ports.append({
                "port": p.device,
                "description": desc,
                "hwid": hwid,
                "board_guess": board_guess,
                "chip": chip,
            })
    except Exception:
        pass
    return ports


def _detect_windows_native() -> List[Dict[str, Any]]:
    """Zero-dependency Windows COM port discovery via CIM/WMI + registry fallback."""
    ports: List[Dict[str, Any]] = []
    seen = set()
    ps_cmd = (
        "Get-CimInstance Win32_PnPEntity | "
        "Where-Object { $_.Name -match '\\(COM\\d+\\)' } | "
        "Select-Object Name, DeviceID, Manufacturer | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=6,
        )
        raw = proc.stdout.strip()
        if raw:
            parsed = json.loads(raw)
            items = parsed if isinstance(parsed, list) else [parsed]
            for item in items:
                name = str(item.get("Name") or "")
                m = re.search(r"\((COM\d+)\)", name, re.IGNORECASE)
                if not m:
                    continue
                com_port = m.group(1).upper()
                if com_port in seen:
                    continue
                seen.add(com_port)
                dev_id = str(item.get("DeviceID") or "")
                mfg = str(item.get("Manufacturer") or "")
                board_guess, chip = _classify_port(f"{name} {mfg}", dev_id)
                ports.append({
                    "port": com_port,
                    "description": name,
                    "hwid": dev_id,
                    "board_guess": board_guess,
                    "chip": chip,
                })
    except Exception:
        pass

    if not ports:
        try:
            proc = subprocess.run(
                ["reg", "query", r"HKLM\HARDWARE\DEVICEMAP\SERIALCOMM"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            for line in proc.stdout.splitlines():
                m = re.search(r"\b(COM\d+)\b", line, re.IGNORECASE)
                if m:
                    com_port = m.group(1).upper()
                    if com_port not in seen:
                        seen.add(com_port)
                        ports.append({
                            "port": com_port,
                            "description": line.strip(),
                            "hwid": "",
                            "board_guess": "Serial Port",
                            "chip": "Unknown",
                        })
        except Exception:
            pass

    return ports


def _detect_unix_native() -> List[Dict[str, Any]]:
    """Zero-dependency Linux/macOS serial port discovery."""
    patterns = (
        ["/dev/cu.usb*", "/dev/cu.SLAB*", "/dev/cu.wchusbserial*"]
        if IS_MACOS
        else ["/dev/ttyUSB*", "/dev/ttyACM*"]
    )
    ports: List[Dict[str, Any]] = []
    for pat in patterns:
        for dev in sorted(glob.glob(pat)):
            desc = os.path.basename(dev)
            hwid = ""
            if IS_LINUX:
                uevent = f"/sys/class/tty/{desc}/device/uevent"
                if os.path.isfile(uevent):
                    try:
                        with open(uevent, "r", encoding="utf-8", errors="ignore") as f:
                            hwid = f.read().replace("\n", " ")
                    except Exception:
                        pass
            board_guess, chip = _classify_port(desc, hwid)
            ports.append({
                "port": dev,
                "description": desc,
                "hwid": hwid[:120],
                "board_guess": board_guess,
                "chip": chip,
            })
    return ports


def detect_arduino_esp32_ports() -> List[Dict[str, Any]]:
    """Detect connected Arduino and ESP32 serial/COM ports with board & chip classification."""
    ports = _detect_via_pyserial()
    if not ports:
        ports = _detect_windows_native() if IS_WINDOWS else _detect_unix_native()

    cli_map = _detect_via_arduino_cli()
    by_port: Dict[str, Dict[str, Any]] = {p["port"]: p for p in ports}

    for addr, cli_info in cli_map.items():
        if addr in by_port:
            if cli_info.get("board_name"):
                by_port[addr]["board_guess"] = cli_info["board_name"]
            if cli_info.get("fqbn"):
                by_port[addr]["fqbn"] = cli_info["fqbn"]
        else:
            board_name = cli_info.get("board_name") or "Arduino/ESP32"
            by_port[addr] = {
                "port": addr,
                "description": board_name,
                "hwid": "",
                "board_guess": board_name,
                "chip": cli_info.get("protocol", "serial"),
                "fqbn": cli_info.get("fqbn", ""),
            }

    def _port_priority(p: Dict[str, Any]) -> Tuple[int, str]:
        hwid = (p.get("hwid") or "").upper()
        guess = p.get("board_guess") or ""
        if "BTHENUM" in hwid or "BLUETOOTH" in (p.get("description") or "").upper():
            return (2, p["port"])
        if guess != "Generic Serial Device":
            return (0, p["port"])
        return (1, p["port"])

    return sorted(by_port.values(), key=_port_priority)


def get_arduino_ports_summary() -> str:
    """Return a concise spoken/text summary of detected Arduino & ESP32 COM ports."""
    ports = detect_arduino_esp32_ports()
    if not ports:
        return (
            "No Arduino or ESP32 COM ports detected. "
            "Make sure the board is plugged in with a USB data cable and CP210x/CH340 drivers are installed."
        )
    parts = [f"{p['port']} ({p['board_guess']} via {p['chip']})" for p in ports]
    if len(parts) == 1:
        return f"Detected 1 port: {parts[0]}."
    return f"Detected {len(parts)} ports: " + "; ".join(parts) + "."


def _strip_code_fences(text: str) -> str:
    m = re.search(r"```(?:cpp|c\+\+|ino|arduino|c)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else text.strip()


def _fallback_template(task: str, board: str, port_hint: str) -> str:
    """Offline starter sketch generator when no LLM API key is configured."""
    t = task.lower()
    is_esp32 = "esp32" in board.lower() or "esp32" in t
    board_label = "ESP32" if is_esp32 else "Arduino"
    port_comment = f" // Detected Port: {port_hint}" if port_hint else ""

    if "wifi" in t and "scan" in t and is_esp32:
        return (
            f"// {board_label} Wi-Fi Scanner{port_comment}\n"
            "#include <WiFi.h>\n\n"
            "void setup() {\n"
            "  Serial.begin(115200);\n"
            "  WiFi.mode(WIFI_STA);\n"
            "  WiFi.disconnect();\n"
            "  delay(100);\n"
            "  Serial.println(\"ESP32 Wi-Fi Scanner Ready\");\n"
            "}\n\n"
            "void loop() {\n"
            "  int n = WiFi.scanNetworks();\n"
            "  Serial.printf(\"Found %d networks:\\n\", n);\n"
            "  for (int i = 0; i < n; i++) {\n"
            "    Serial.printf(\"%d: %s (%d dBm)\\n\", i + 1, WiFi.SSID(i).c_str(), WiFi.RSSI(i));\n"
            "  }\n"
            "  delay(5000);\n"
            "}\n"
        )

    baud = "115200" if is_esp32 else "9600"
    led_pin = "2" if is_esp32 else "LED_BUILTIN"
    return (
        f"// {board_label} Sketch: {task.strip() or 'Blink & Serial Monitor'}{port_comment}\n"
        f"const int LED_PIN = {led_pin};\n\n"
        "void setup() {\n"
        f"  Serial.begin({baud});\n"
        "  pinMode(LED_PIN, OUTPUT);\n"
        f"  Serial.println(\"{board_label} initialized.\");\n"
        "}\n\n"
        "void loop() {\n"
        "  digitalWrite(LED_PIN, HIGH);\n"
        f"  Serial.println(\"{board_label} LED ON\");\n"
        "  delay(1000);\n"
        "  digitalWrite(LED_PIN, LOW);\n"
        f"  Serial.println(\"{board_label} LED OFF\");\n"
        "  delay(1000);\n"
        "}\n"
    )


def generate_arduino_sketch_code(task: str, board: str = "auto", port_hint: str = "") -> str:
    """Generate ready-to-compile Arduino/ESP32 .ino code from a natural language request or raw code."""
    cleaned_input = _strip_code_fences(task or "")
    if "void setup(" in cleaned_input and "void loop(" in cleaned_input:
        return cleaned_input + "\n"

    target_board = board if board and board != "auto" else ("ESP32" if "esp32" in (task or "").lower() else "Arduino")
    prompt = (
        f"Write a complete, ready-to-compile {target_board} Arduino (.ino) sketch for the following request:\n"
        f"Request: {task}\n"
        f"Target Board: {target_board}\n"
        + (f"Detected Serial Port: {port_hint}\n" if port_hint else "")
        + "Output ONLY valid Arduino C++ (.ino) code with brief helpful comments. No markdown explanations."
    )

    try:
        import hardware_control as hc

        res = hc.query_gemini_direct(
            [{"role": "user", "content": prompt}],
            max_tokens=1024,
            temperature=0.2,
            timeout=12.0,
        )
        if res:
            code = _strip_code_fences(res)
            if "void setup" in code and "void loop" in code:
                return code + "\n"
    except Exception:
        pass

    return _fallback_template(task, target_board, port_hint)


def _sanitize_sketch_name(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_]+", "_", (name or "").strip()).strip("_")
    if not clean or clean[0].isdigit():
        clean = f"Jarvis_{clean or 'Sketch'}"
    return clean[:48]


def write_arduino_sketch(
    prompt_or_code: str,
    board: str = "auto",
    sketch_name: str = "",
    open_in_ide: bool = True,
) -> Dict[str, Any]:
    """
    Detect Arduino/ESP32 COM ports, generate/save a .ino sketch in the Arduino sketchbook,
    and optionally open it directly in Arduino IDE.
    """
    ports = detect_arduino_esp32_ports()
    selected_port = ports[0]["port"] if ports else ""
    inferred_board = board
    if not inferred_board or inferred_board == "auto":
        lower_req = (prompt_or_code or "").lower()
        if "esp32" in lower_req:
            inferred_board = "ESP32"
        elif "arduino" in lower_req:
            inferred_board = "Arduino"
        elif ports:
            inferred_board = ports[0]["board_guess"]
        else:
            inferred_board = "ESP32 / Arduino"

    if not sketch_name:
        words = re.findall(r"[A-Za-z0-9]+", prompt_or_code or "")[:4]
        sketch_name = _sanitize_sketch_name("_".join(words) if words else "Jarvis_Sketch")
    else:
        sketch_name = _sanitize_sketch_name(sketch_name)

    sketchbook_dir = os.path.join(os.path.expanduser("~"), "Documents", "Arduino")
    sketch_dir = os.path.join(sketchbook_dir, sketch_name)
    os.makedirs(sketch_dir, exist_ok=True)
    sketch_path = os.path.join(sketch_dir, f"{sketch_name}.ino")

    code = generate_arduino_sketch_code(prompt_or_code, board=inferred_board, port_hint=selected_port)
    with open(sketch_path, "w", encoding="utf-8") as f:
        f.write(code)

    ide_status = open_arduino_ide(sketch_path) if open_in_ide else "Saved without opening IDE."
    return {
        "status": "ok",
        "sketch_name": sketch_name,
        "sketch_path": sketch_path,
        "board": inferred_board,
        "detected_ports": ports,
        "selected_port": selected_port,
        "ide_status": ide_status,
        "code": code,
    }
