import sys
import os
sys.path.insert(0, "/srv/company-storage/openjarvis/src/scripts")
import hardware_control as hc

print("--- NETWORK HEALTH ---")
print(hc.get_network_health())

print("\n--- ACTIVE APP CONTEXT ---")
print(hc.get_active_application_context())

print("\n--- EMAIL CHECK ---")
print(hc.check_emails(2))

print("\n--- CREATE EMAIL DRAFT ---")
draft_res = hc.create_email_draft("client@example.com", "Project Status Update", "Hi team,\nAll microservices are operational.\nBest,\nSharad")
print(draft_res)

print("\n--- FAST PATH QUICK INTENT ---")
print("Check network intent:", hc.execute_quick_intent("how is the network"))
print("Check email intent:", hc.execute_quick_intent("check my email"))
print("Draft email intent:", hc.execute_quick_intent("draft an email to bob regarding server migration"))

import jarvis_mcp_server as mcp
print("\n--- MCP TOOLS COUNT ---")
print("Registered tools:", len(mcp.TOOLS))
