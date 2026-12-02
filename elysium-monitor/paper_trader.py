#!/usr/bin/env python3
"""Offline Elysium AMM paper-trade demo; sends a Telegram report, never signs or broadcasts."""
from __future__ import annotations
import argparse
import os
import time
from pathlib import Path
import requests

def load_env_file(path: str) -> None:
    p = Path(path)
    if not p.is_file():
        return
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)

def notify(message: str) -> None:
    token = (os.getenv("FLOW_TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("BOT_TOKEN") or "").strip()
    chat = (os.getenv("FLOW_TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID") or os.getenv("CHAT_ID") or "").strip()
    if not token or not chat:
        raise SystemExit("Telegram credentials not found in the existing environment files; no message sent.")
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat, "text": message, "disable_web_page_preview": True},
        timeout=15,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("ok"):
        raise RuntimeError("Telegram API rejected the message")

def run_demo() -> str:
    # Constant-product x*y=k pool, fee 0.30%; all quantities are virtual.
    fee = 0.003
    x_hype = 10.0
    y_token = 100_000_000.0
    start_price = y_token and x_hype / y_token
    buy_hype = 1.0
    net_hype = buy_hype * (1 - fee)
    bought = y_token * net_hype / (x_hype + net_hype)
    x_hype += buy_hype
    y_token -= bought
    price_after_buy = x_hype / y_token
    sell_token = 1_000_000.0
    net_token = sell_token * (1 - fee)
    hype_out = x_hype * net_token / (y_token + net_token)
    x_hype -= hype_out
    y_token += sell_token
    final_price = x_hype / y_token
    return (
        "🧪 Elysium 模拟交易通知（离线演练）\n"
        "Chain ID: 99901\n"
        "模式：虚拟 AMM；0.30% 模拟手续费\n"
        "真实交易：未发送；未使用私钥\n\n"
        "【模拟开盘】\n"
        "模拟总供应量：1,000,000,000 TOKEN\n"
        "虚拟初始池：10 HYPE + 100,000,000 TOKEN\n"
        f"初始价格：{start_price:.12g} HYPE/TOKEN\n\n"
        "【外部钱包模拟买入】\n"
        f"投入：{buy_hype:.4f} HYPE\n"
        f"获得：{bought:,.4f} TOKEN\n"
        f"买入后价格：{price_after_buy:.12g} HYPE/TOKEN\n\n"
        "【模拟普通卖出】\n"
        f"卖出：{sell_token:,.0f} TOKEN\n"
        f"获得：{hype_out:.8f} HYPE\n"
        f"结束价格：{final_price:.12g} HYPE/TOKEN\n\n"
        "说明：这是一次离线演练通知，不代表链上已创建代币或真实流动性。"
    )

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", action="append", default=[])
    args = parser.parse_args()
    for path in args.env_file:
        load_env_file(path)
    message = run_demo()
    notify(message)
    print("Telegram paper-trade demo notification sent successfully.")

if __name__ == "__main__":
    main()
