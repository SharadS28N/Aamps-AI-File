import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hardware_control as hc
import jarvis_always_on as jao
import jarvis_mcp_server as mcp

print("=== 1. FAMILY DIRECTORY TEST ===")
print(hc.get_family_directory())

print("\n=== 2. SPECIFIC FAMILY QUERY (MOTHER) ===")
print(hc.get_family_directory("mother"))

print("\n=== 3. ENGLISH-ONLY QUICK INTENTS & COMMAND ROOM ===")
print("Hello:", hc.execute_quick_intent("hello"))
print("Welcome:", hc.execute_quick_intent("welcome everyone"))
print("Who is my family:", hc.execute_quick_intent("who are my family members"))

print("\n=== 4. ENGLISH NEURAL TTS VOICE SELECTION ===")
v_en = jao.select_tts_voice("Jarvis is fully operational and standing by.", "en")
print(f"Selected voice: {v_en}")
assert v_en == "en-US-BrianNeural"

print("\n=== 5. MCP TOOL REGISTRATION ===")
print(f"Total registered MCP tools: {len(mcp.TOOLS)}")

print("\n=== 6. LEAN SYSTEM CONTEXT SAMPLE ===")
ctx = hc.get_live_system_context()
assert "Language Discipline" in ctx and "strictly in clear" in ctx
print(ctx)
