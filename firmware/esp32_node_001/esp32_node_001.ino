/*
 * JARVIS — ESP32 Node 001 Firmware (ESP32-D0WD-V3)
 *
 * Primary link: USB Serial NDJSON @ 115200 baud (CH340 / CP210x / Native USB).
 * Hardware safety notes (read BEFORE connecting peripherals):
 *  - Do NOT power large WS2812B/NeoPixel LED strips from the ESP32 3.3V pin or USB.
 *    Use a dedicated regulated 5V PSU with common GND and a 3.3V->5V logic level shifter
 *    plus a 330-470 ohm series resistor on the data line (verify resistor value with a multimeter!).
 *  - HC-SR04 ultrasonic Echo outputs 5V! Use a resistor voltage divider before ESP32 GPIO.
 *  - Set ENABLE_SENSORS / ENABLE_NEOPIXEL to 1 only after verifying physical wiring.
 */

#include <Arduino.h>

#define NODE_ID          "esp32-node-001"
#define FW_VERSION       "1.0.0"
#define SERIAL_BAUD      115200

// Built-in status LED (GPIO 2 on most ESP32 DevKit boards)
#define STATUS_LED_PIN   2

// Optional sensor & strip pins (confirm wiring before enabling)
#define ENABLE_NEOPIXEL  0
#define ENABLE_SENSORS   0
#define LED_DATA_PIN     13
#define DHT_PIN          4
#define PIR_PIN          27
#define TRIG_PIN         12
#define ECHO_PIN         14

// Current assistant state published by JARVIS Linux server
String currentState = "idle";
int targetR = 15, targetG = 61, targetB = 46;
int targetBrightness = 22;
unsigned long lastHeartbeat = 0;
unsigned long lastAnimTick = 0;
unsigned long lastSensorTick = 0;
String rxBuffer = "";

static void emitJson(const String &jsonLine) {
  Serial.println(jsonLine);
}

static void emitAck(const String &cmdId, bool ok, const String &detail) {
  String out = "{\"event\":\"ack\",\"cmd_id\":\"" + cmdId + "\",\"ok\":" + (ok ? "true" : "false") + ",\"detail\":\"" + detail + "\"}";
  emitJson(out);
}

static void emitInfo() {
  String out = String("{\"event\":\"info\",\"node_id\":\"") + NODE_ID +
               "\",\"chip\":\"" + ESP.getChipModel() +
               "\",\"rev\":" + String(ESP.getChipRevision()) +
               ",\"freq_mhz\":" + String(ESP.getCpuFreqMHz()) +
               ",\"firmware\":\"" + FW_VERSION + "\"}";
  emitJson(out);
}

static String extractStr(const String &src, const String &key) {
  String needle = "\"" + key + "\":\"";
  int idx = src.indexOf(needle);
  if (idx < 0) return "";
  int start = idx + needle.length();
  int end = src.indexOf("\"", start);
  if (end < 0) return "";
  return src.substring(start, end);
}

static void handleCommand(const String &line) {
  if (line.length() > 512) return;
  String cmd = extractStr(line, "cmd");
  String cmdId = extractStr(line, "cmd_id");

  if (cmd == "ping") {
    emitAck(cmdId, true, "pong");
  } else if (cmd == "get_info") {
    emitInfo();
    emitAck(cmdId, true, "info_sent");
  } else if (cmd == "set_state") {
    String st = extractStr(line, "state");
    if (st.length() > 0) currentState = st;
    emitAck(cmdId, true, "state:" + currentState);
  } else if (cmd == "welcome_scene") {
    currentState = "welcome";
    emitAck(cmdId, true, "welcome_active");
  } else if (cmd == "set_color") {
    currentState = "media";
    emitAck(cmdId, true, "color_updated");
  } else if (cmd == "set_palette") {
    currentState = "media";
    emitAck(cmdId, true, "palette_updated");
  } else if (cmd == "set_audio_levels") {
    emitAck(cmdId, true, "audio_ok");
  } else if (cmd == "get_sensors") {
    emitJson("{\"event\":\"sensors\",\"node_id\":\"" NODE_ID "\",\"temperature_c\":null,\"humidity_pct\":null,\"motion\":false,\"distance_cm\":null}");
    emitAck(cmdId, true, "sensors_read");
  } else {
    emitAck(cmdId, false, "unknown_cmd");
  }
}

static void updateStatusAnimation(unsigned long now) {
  if (now - lastAnimTick < 80) return;
  lastAnimTick = now;

  if (currentState == "off") {
    digitalWrite(STATUS_LED_PIN, LOW);
  } else if (currentState == "listening" || currentState == "welcome") {
    digitalWrite(STATUS_LED_PIN, ((now / 180) % 2) == 0 ? HIGH : LOW);
  } else if (currentState == "thinking" || currentState == "executing") {
    digitalWrite(STATUS_LED_PIN, ((now / 380) % 2) == 0 ? HIGH : LOW);
  } else if (currentState == "speaking") {
    digitalWrite(STATUS_LED_PIN, ((now / 120) % 2) == 0 ? HIGH : LOW);
  } else if (currentState == "error") {
    digitalWrite(STATUS_LED_PIN, ((now / 90) % 2) == 0 ? HIGH : LOW);
  } else {
    digitalWrite(STATUS_LED_PIN, ((now / 1600) % 4) == 0 ? HIGH : LOW);
  }
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  pinMode(STATUS_LED_PIN, OUTPUT);
  digitalWrite(STATUS_LED_PIN, LOW);
  delay(250);
  emitInfo();
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      rxBuffer.trim();
      if (rxBuffer.startsWith("{")) {
        handleCommand(rxBuffer);
      }
      rxBuffer = "";
    } else if (rxBuffer.length() < 512) {
      rxBuffer += c;
    }
  }

  unsigned long now = millis();
  updateStatusAnimation(now);

  if (now - lastHeartbeat >= 5000) {
    lastHeartbeat = now;
    emitJson(String("{\"event\":\"heartbeat\",\"node_id\":\"") + NODE_ID + "\",\"state\":\"" + currentState + "\",\"uptime_s\":" + String(now / 1000) + "}");
  }

#if ENABLE_SENSORS
  if (now - lastSensorTick >= 10000) {
    lastSensorTick = now;
    // Wire DHT11, PIR, and level-shifted HC-SR04 here once physical hardware is verified.
  }
#endif
}
