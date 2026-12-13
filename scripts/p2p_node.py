#!/usr/bin/env python3
"""
Softwarica Command Room — Student P2P Validator Node Client
Zero external dependencies (100% Python standard library).

Usage during Phase 1 Hands-On Lab:
  python3 p2p_node.py --hub http://<HOST_LAN_IP>:8088 --name "Student-Node-1"
"""

import argparse
import hashlib
import json
import os
import socket
import sys
import time
import urllib.request


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def sha256_hex(obj) -> str:
    raw = obj if isinstance(obj, str) else canonical_json(obj)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def request_headers() -> dict:
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("JARVIS_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def verify_block(block: dict, prev_block: dict | None = None) -> bool:
    saved_hash = block.get("block_hash")
    core = {k: v for k, v in block.items() if k != "block_hash"}
    if sha256_hex(core) != saved_hash:
        return False
    if prev_block and block.get("index") == prev_block.get("index", -1) + 1:
        if block.get("prev_hash") != prev_block.get("block_hash"):
            return False
    return True


def post_json(url: str, payload: dict, timeout: float = 4.0) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=request_headers(),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_json(url: str, timeout: float = 4.0) -> dict:
    req = urllib.request.Request(url, headers=request_headers())
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Softwarica Command Room P2P Validator Node")
    parser.add_argument("--hub", default="http://127.0.0.1:8088", help="Command Room Host URL (e.g. http://192.168.18.89:8088)")
    parser.add_argument("--name", default=f"{socket.gethostname()}-{os.getpid()}", help="Validator node name")
    args = parser.parse_args()

    hub = args.hub.rstrip("/")
    node_id = args.name.strip()

    print("=" * 60)
    print(f" SOFTWARICA COMMAND ROOM · P2P VALIDATOR NODE")
    print(f" Node ID : {node_id}")
    print(f" Hub URL : {hub}")
    print("=" * 60)

    reg = post_json(f"{hub}/api/p2p/join", {"node_id": node_id, "client_type": "laptop", "role": "STUDENT_VALIDATOR"})
    print(f"[JOINED] Registered as live peer | crypto={reg.get('crypto_mode')} | pubkey={str(reg.get('public_key', ''))[:16]}...")

    last_index = -1
    last_rejected = 0

    try:
        while True:
            try:
                post_json(f"{hub}/api/p2p/heartbeat", {"node_id": node_id})
                snap = get_json(f"{hub}/api/p2p/chain")
                blocks = list(reversed(snap.get("recent_blocks", [])))
                prev = None
                for blk in blocks:
                    idx = blk.get("index", 0)
                    valid = verify_block(blk, prev)
                    prev = blk
                    if idx > last_index:
                        tx = blk.get("tx", {})
                        status = "VALID" if valid else "TAMPERED"
                        print(f"[BLOCK #{idx:02d}] [{status}] cmd={tx.get('command')} | hash={blk.get('block_hash', '')[:16]}... | peers={len(blk.get('approvals', []))}")
                        last_index = idx

                rej_count = snap.get("rejected_count", 0)
                if rej_count > last_rejected:
                    for rej in snap.get("recent_rejections", [])[: rej_count - last_rejected]:
                        print(f"[INTRUSION REJECTED] cmd={rej.get('command')} issuer={rej.get('issuer')} reason={rej.get('reason')}")
                    last_rejected = rej_count
            except KeyboardInterrupt:
                raise
            except Exception as e:
                print(f"[SYNC WARN] Waiting for hub: {e}")
            time.sleep(2.0)
    except KeyboardInterrupt:
        print("\n[EXIT] P2P Validator Node stopped cleanly.")


if __name__ == "__main__":
    main()
