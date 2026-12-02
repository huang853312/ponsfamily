#!/usr/bin/env python3
"""Read-only Elysium block and public-wallet monitor."""
from __future__ import annotations

import json
import logging
import os
import re
import signal
import sqlite3
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import requests

BASE_DIR = Path(__file__).resolve().parent
RPC_URL = os.getenv("RPC_URL", "https://rpc.elysium.kinetiq.xyz").strip()
EXPECTED_CHAIN_ID = int(os.getenv("EXPECTED_CHAIN_ID", "99901"))
POLL_SECONDS = max(1, float(os.getenv("POLL_SECONDS", "3")))
TIMEOUT = max(3, int(os.getenv("REQUEST_TIMEOUT_SECONDS", "10")))
DB_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "elysium.db")))
WALLETS_FILE = Path(os.getenv("WALLETS_FILE", str(BASE_DIR / "wallets.txt")))
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
ADDRESS_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("elysium-monitor")
session = requests.Session()
running = True


def stop_handler(_signum: int, _frame: Any) -> None:
    global running
    running = False


signal.signal(signal.SIGTERM, stop_handler)
signal.signal(signal.SIGINT, stop_handler)


class RpcError(RuntimeError):
    pass


def rpc(method: str, params: list[Any] | None = None) -> Any:
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = session.post(RPC_URL, json=payload, timeout=TIMEOUT)
            response.raise_for_status()
            data = response.json()
            if "error" in data:
                raise RpcError(str(data["error"]))
            if "result" not in data:
                raise RpcError(f"Malformed RPC response for {method}")
            return data["result"]
        except (requests.RequestException, ValueError, RpcError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1.0 * (attempt + 1))
    raise RpcError(f"{method} failed after retries: {last_error}")


def telegram(message: str) -> None:
    if not BOT_TOKEN or not CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    try:
        response = session.post(
            url,
            json={"chat_id": CHAT_ID, "text": message, "disable_web_page_preview": True},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        body = response.json()
        if not body.get("ok"):
            raise RuntimeError(str(body))
    except Exception:
        log.exception("Telegram notification failed")


def load_wallets() -> list[str]:
    if not WALLETS_FILE.exists():
        log.warning("Wallet file %s does not exist; wallet monitoring disabled", WALLETS_FILE)
        return []
    wallets: list[str] = []
    for raw in WALLETS_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if not ADDRESS_RE.fullmatch(line):
            log.warning("Ignoring invalid public address line: %s", line[:24])
            continue
        address = line.lower()
        if address not in wallets:
            wallets.append(address)
    return wallets


def init_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS blocks (
            number INTEGER PRIMARY KEY,
            block_hash TEXT NOT NULL,
            block_timestamp INTEGER,
            transaction_count INTEGER NOT NULL,
            observed_at INTEGER NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS wallet_balances (
            block_number INTEGER NOT NULL,
            address TEXT NOT NULL,
            balance_wei TEXT NOT NULL,
            observed_at INTEGER NOT NULL,
            PRIMARY KEY (block_number, address)
        )
    """)
    conn.commit()
    return conn


def main() -> int:
    if not RPC_URL.startswith(("http://", "https://")):
        log.error("RPC_URL must be an HTTP(S) URL")
        return 2

    chain_hex = rpc("eth_chainId")
    chain_id = int(chain_hex, 16)
    if chain_id != EXPECTED_CHAIN_ID:
        log.error("Wrong chain: RPC returned %s, expected %s", chain_id, EXPECTED_CHAIN_ID)
        return 2

    head_hex = rpc("eth_blockNumber")
    last_seen = int(head_hex, 16)
    wallets = load_wallets()
    conn = init_db()
    log.info("Connected to Elysium RPC; chain_id=%s head=%s wallets=%s", chain_id, last_seen, len(wallets))
    telegram(f"Elysium 只读监控已启动\nChain ID: {chain_id}\n当前区块: {last_seen}\n监控公开地址: {len(wallets)}")

    # Record a baseline so a fresh install does not flood alerts with historical blocks.
    while running:
        try:
            current = int(rpc("eth_blockNumber"), 16)
            if current > last_seen:
                for number in range(last_seen + 1, current + 1):
                    block = rpc("eth_getBlockByNumber", [hex(number), False])
                    if not block:
                        log.warning("Block %s not available yet", number)
                        break
                    block_hash = str(block.get("hash", ""))
                    timestamp = int(block.get("timestamp", "0x0"), 16)
                    tx_count = len(block.get("transactions", []))
                    observed = int(time.time())
                    conn.execute(
                        "INSERT OR IGNORE INTO blocks(number, block_hash, block_timestamp, transaction_count, observed_at) VALUES(?,?,?,?,?)",
                        (number, block_hash, timestamp, tx_count, observed),
                    )
                    for address in wallets:
                        balance_hex = rpc("eth_getBalance", [address, hex(number)])
                        balance_wei = str(int(balance_hex, 16))
                        conn.execute(
                            "INSERT OR REPLACE INTO wallet_balances(block_number,address,balance_wei,observed_at) VALUES(?,?,?,?)",
                            (number, address, balance_wei, observed),
                        )
                    conn.commit()
                    log.info("New block #%s txs=%s hash=%s", number, tx_count, block_hash)
                    telegram(f"Elysium 新区块 #{number}\n交易数: {tx_count}\nhttps://elysium.kinetiq.xyz/explorer/block/{number}")
                    last_seen = number
            time.sleep(POLL_SECONDS)
        except RpcError:
            log.exception("RPC polling error; will retry")
            time.sleep(min(15, POLL_SECONDS * 2))
        except sqlite3.Error:
            log.exception("Database error; will retry")
            time.sleep(5)
        except Exception:
            log.exception("Unexpected monitor error; will retry")
            time.sleep(5)

    conn.close()
    log.info("Monitor stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
