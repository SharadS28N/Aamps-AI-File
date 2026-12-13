#!/usr/bin/env python3
"""
Debian Linux Arduino IDE Launcher, ESP32/Arduino Serial Port Detector & Sketch Writer for Jarvis.
Uses Debian-native sysfs (/sys/class/tty), /dev/serial/by-id, udevadm, pyserial (optional),
and arduino-cli (optional), and saves sketches to ~/Arduino/<SketchName>/<SketchName>.ino.
"""

import glob
import json
import os
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple

# USB VID:PID & keyword mapping for common Arduino & ESP32 USB-to-UART bridges
_USB_CHIP_TABLE: List[Tuple[Tuple[str, ...], str, str]] = [
    (("303A", "ESPRESSIF", "USB JTAG", "ESP32"), "ESP32 (Native USB-JTAG/CDC)", "Espressif USB"),
    (("10C4", "CP210", "SILICON_LABS", "SILICON LABS"), "ESP32 / ESP8266", "CP210x USB-to-UART"),
    (("1A86", "CH340", "CH341", "CH9102", "WCH"), "ESP32 or Arduino Clone", "CH340/CH9102 USB-Serial"),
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


def _desktop_env() -> Dict[str, str]:
    """Return GUI environment variables so Arduino IDE launches cleanly from systemd/background services."""
    try:
        import hardware_control as hc
        return hc._desktop_env()
    except Exception:
        env = os.environ.copy()
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}" if hasattr(os, "getuid") else "/run/user/1000")
        env.setdefault("DISPLAY", ":0")
        return env


def find_arduino_ide_executable() -> Optional[List[str]]:
    """Locate the Arduino IDE command on Debian Linux (PATH, /opt, AppImage, Flatpak, Snap, APT)."""
    for cmd in ("arduino-ide", "arduino"):
        found = shutil.which(cmd)
        if found:
            return [found]

    home = os.path.expanduser("~")
    static_candidates = [
        "/opt/arduino-ide/arduino-ide",
        "/usr/local/bin/arduino-ide",
        "/usr/local/share/arduino-ide/arduino-ide",
        "/usr/bin/arduino",
        "/snap/bin/arduino",
        "/var/lib/flatpak/exports/bin/cc.arduino.IDE2",
        os.path.join(home, ".local", "share", "flatpak", "exports", "bin", "cc.arduino.IDE2"),
        os.path.join(home, ".local", "bin", "arduino-ide"),
    ]
    for path in static_candidates:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return [path]

    glob_candidates = [
        os.path.join(home, "Applications", "*arduino*.AppImage"),
        os.path.join(home, ".local", "bin", "*arduino*"),
        os.path.join(home, "arduino-ide*", "arduino-ide"),
        "/opt/arduino-ide*/arduino-ide",
    ]
    for pattern in glob_candidates:
        for match in sorted(glob.glob(pattern)):
            if os.path.isfile(match) and os.access(match, os.X_OK):
                return [match]

    if shutil.which("flatpak"):
        proc = subprocess.run(["flatpak", "info", "cc.arduino.IDE2"], capture_output=True, text=True, timeout=2)
        if proc.returncode == 0:
            return ["flatpak", "run", "cc.arduino.IDE2"]

    return None


def open_arduino_ide(sketch_path: str = "") -> str:
    """Launch Arduino IDE on Debian Linux, optionally opening a specific .ino sketch file."""
    cmd_base = find_arduino_ide_executable()
    target = os.path.abspath(sketch_path) if sketch_path and os.path.exists(sketch_path) else ""
    env = _desktop_env()

    if not cmd_base:
        if shutil.which("gtk-launch"):
            for desktop_id in ("arduino-ide", "arduino"):
                r = subprocess.run(["gtk-launch", desktop_id] + ([target] if target else []), env=env, capture_output=True, timeout=3)
                if r.returncode == 0:
                    return f"Opened Arduino IDE{f' with {os.path.basename(target)}' if target else ''}."
        return "Arduino IDE is not installed or could not be found on Debian PATH, /opt, AppImage, or Flatpak."

    try:
        cmd = cmd_base + ([target] if target else [])
        subprocess.Popen(
            cmd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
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
    """Enumerate Linux serial ports via pyserial if installed."""
    ports: List[Dict[str, Any]] = []
    try:
        import serial.tools.list_ports  # type: ignore

        for p in serial.tools.list_ports.comports():
            if not (p.device.startswith("/dev/ttyUSB") or p.device.startswith("/dev/ttyACM")):
                continue
            desc = p.description or ""
            hwid = p.hwid or ""
            board_guess, chip = _classify_port(desc, hwid)
            ports.append({
                "port": p.device,
                "description": desc,
                "hwid": hwid,
                "board_guess": board_guess,
                "chip": chip,
                "writable": os.access(p.device, os.R_OK | os.W_OK),
            })
    except Exception:
        pass
    return ports


def _read_sysfs_usb_metadata(tty_name: str) -> Tuple[str, str]:
    """Read USB VID/PID and product/manufacturer from /sys/class/tty and /dev/serial/by-id."""
    desc_parts: List[str] = []
    hwid_parts: List[str] = []

    for link in glob.glob("/dev/serial/by-id/*"):
        try:
            if os.path.basename(os.path.realpath(link)) == tty_name:
                desc_parts.append(os.path.basename(link))
        except Exception:
            pass

    cur = os.path.realpath(f"/sys/class/tty/{tty_name}/device")
    for _ in range(5):
        vid_file = os.path.join(cur, "idVendor")
        pid_file = os.path.join(cur, "idProduct")
        if os.path.isfile(vid_file) and os.path.isfile(pid_file):
            try:
                vid = open(vid_file, "r", encoding="utf-8").read().strip().upper()
                pid = open(pid_file, "r", encoding="utf-8").read().strip().upper()
                hwid_parts.append(f"VID_{vid}&PID_{pid}")
                for attr in ("manufacturer", "product"):
                    attr_path = os.path.join(cur, attr)
                    if os.path.isfile(attr_path):
                        val = open(attr_path, "r", encoding="utf-8", errors="ignore").read().strip()
                        if val:
                            desc_parts.append(val)
                break
            except Exception:
                pass
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent

    if not hwid_parts and shutil.which("udevadm"):
        try:
            proc = subprocess.run(
                ["udevadm", "info", "--query=property", f"--name=/dev/{tty_name}"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            for line in proc.stdout.splitlines():
                if line.startswith(("ID_VENDOR_ID=", "ID_MODEL_ID=", "ID_MODEL=", "ID_VENDOR=")):
                    hwid_parts.append(line)
        except Exception:
            pass

    return (" ".join(desc_parts) or tty_name), " ".join(hwid_parts)


def _detect_debian_native() -> List[Dict[str, Any]]:
    """Zero-dependency Debian Linux serial port discovery (/dev/ttyUSB* and /dev/ttyACM*)."""
    ports: List[Dict[str, Any]] = []
    for pat in ("/dev/ttyUSB*", "/dev/ttyACM*"):
        for dev in sorted(glob.glob(pat)):
            tty_name = os.path.basename(dev)
            desc, hwid = _read_sysfs_usb_metadata(tty_name)
            board_guess, chip = _classify_port(desc, hwid)
            ports.append({
                "port": dev,
                "description": desc,
                "hwid": hwid,
                "board_guess": board_guess,
                "chip": chip,
                "writable": os.access(dev, os.R_OK | os.W_OK),
            })
    return ports


def detect_arduino_esp32_ports() -> List[Dict[str, Any]]:
    """Detect connected Arduino and ESP32 serial ports (/dev/ttyUSB*, /dev/ttyACM*) on Debian Linux."""
    ports = _detect_via_pyserial()
    if not ports:
        ports = _detect_debian_native()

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
                "writable": os.access(addr, os.R_OK | os.W_OK) if os.path.exists(addr) else False,
            }

    def _port_priority(p: Dict[str, Any]) -> Tuple[int, str]:
        guess = p.get("board_guess") or ""
        return (0 if guess != "Generic Serial Device" else 1, p["port"])

    return sorted(by_port.values(), key=_port_priority)


def get_arduino_ports_summary() -> str:
    """Return a concise spoken/text summary of detected Debian Linux serial ports for Arduino & ESP32."""
    ports = detect_arduino_esp32_ports()
    if not ports:
        return (
            "No Arduino or ESP32 ports detected on /dev/ttyUSB* or /dev/ttyACM*. "
            "Check your USB data cable and ensure brltty is not claiming CH340."
        )
    parts = []
    perm_warning = False
    for p in ports:
        parts.append(f"{p['port']} ({p['board_guess']} via {p['chip']})")
        if p.get("writable") is False:
            perm_warning = True

    msg = f"Detected {len(parts)} port{'s' if len(parts) > 1 else ''}: " + "; ".join(parts) + "."
    if perm_warning:
        msg += " Note: add your user to the 'dialout' group (sudo usermod -aG dialout $USER) if upload permission is denied."
    return msg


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
    Detect Arduino/ESP32 serial ports (/dev/ttyUSB*, /dev/ttyACM*), save a .ino sketch
    to ~/Arduino/<SketchName>/<SketchName>.ino, and open it in Arduino IDE.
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

    sketchbook_dir = os.path.join(os.path.expanduser("~"), "Arduino")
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
