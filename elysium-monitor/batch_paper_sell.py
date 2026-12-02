#!/usr/bin/env python3
"""Manual batch SELL paper simulator. Never signs or broadcasts transactions."""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from decimal import Decimal, InvalidOperation, getcontext
from pathlib import Path

import requests

getcontext().prec = 40
BASE_DIR = Path(__file__).resolve().parent
ADDRESS_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")


def load_env(path: str) -> None:
    p = Path(path)
    if not p.is_file():
        return
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip("\"'")
        os.environ.setdefault(key, value)


def read_positions(path: Path) -> list[tuple[str, Decimal]]:
    if not path.is_file():
        raise SystemExit(f"Positions file missing: {path}")
    rows: list[tuple[str, Decimal]] = []
    seen: set[str] = set()
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not {"address", "token_balance"}.issubset(reader.fieldnames):
            raise SystemExit("CSV must contain columns: address,token_balance")
        for line_no, row in enumerate(reader, 2):
            address = (row.get("address") or "").strip()
            if not address or address.startswith("#"):
                continue
            if not ADDRESS_RE.fullmatch(address):
                raise SystemExit(f"Invalid public address at CSV line {line_no}")
            address = address.lower()
            if address in seen:
                raise SystemExit(f"Duplicate address at CSV line {line_no}")
            seen.add(address)
            try:
                balance = Decimal((row.get("token_balance") or "").strip())
            except InvalidOperation:
                raise SystemExit(f"Invalid token_balance at CSV line {line_no}")
            if not balance.is_finite() or balance < 0:
                raise SystemExit(f"token_balance must be finite and >= 0 at CSV line {line_no}")
            rows.append((address, balance))
    if not rows:
        raise SystemExit("No wallet positions found in CSV.")
    return rows


def simulate(rows: list[tuple[str, Decimal]], percent: Decimal,
             reserve_hype: Decimal, reserve_token: Decimal, fee: Decimal):
    if not (Decimal(0) < percent <= Decimal(100)):
        raise SystemExit("Sell percentage must be greater than 0 and at most 100.")
    if min(reserve_hype, reserve_token) <= 0 or not (Decimal(0) <= fee < Decimal(1)):
        raise SystemExit("Pool reserves must be positive and fee must be in [0,1).")
    results = []
    total_sold = Decimal(0)
    total_out = Decimal(0)
    x, y = reserve_hype, reserve_token
    for address, balance in rows:
        amount = balance * percent / Decimal(100)
        if amount == 0:
            results.append((address, balance, amount, Decimal(0)))
            continue
        net_token = amount * (Decimal(1) - fee)
        hype_out = x * net_token / (y + net_token)
        # Constant-product pool updated after each hypothetical wallet sale.
        x -= hype_out
        y += amount
        total_sold += amount
        total_out += hype_out
        results.append((address, balance, amount, hype_out))
    return results, total_sold, total_out, x, y


def send_telegram(message: str) -> None:
    token = (os.getenv("FLOW_TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
             or os.getenv("BOT_TOKEN") or "").strip()
    chat = (os.getenv("FLOW_TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID")
            or os.getenv("CHAT_ID") or "").strip()
    if not token or not chat:
        raise SystemExit("Telegram credentials not found in the supplied environment files.")
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat, "text": message, "disable_web_page_preview": True},
        timeout=15,
    )
    response.raise_for_status()
    if not response.json().get("ok"):
        raise RuntimeError("Telegram rejected the report")


def main() -> int:
    parser = argparse.ArgumentParser(description="Simulate a user-confirmed batch sell; no live transactions.")
    parser.add_argument("--positions", default=str(BASE_DIR / "wallet_positions.csv"))
    parser.add_argument("--percent", type=Decimal, default=Decimal("100"))
    parser.add_argument("--reserve-hype", type=Decimal, default=Decimal("10"))
    parser.add_argument("--reserve-token", type=Decimal, default=Decimal("100000000"))
    parser.add_argument("--fee", type=Decimal, default=Decimal("0.003"))
    parser.add_argument("--env-file", action="append", default=[])
    parser.add_argument("--telegram", action="store_true", help="send the simulation report to Telegram")
    args = parser.parse_args()
    for env_file in args.env_file:
        load_env(env_file)
    rows = read_positions(Path(args.positions))
    results, sold, out, final_x, final_y = simulate(
        rows, args.percent, args.reserve_hype, args.reserve_token, args.fee
    )
    lines = [
        "🧪 Elysium 手动批量卖出模拟（非真实交易）",
        f"钱包数量：{len(rows)}",
        f"模拟卖出比例：{args.percent}%",
        f"模拟卖出总量：{sold:,.8f} TOKEN",
        f"模拟获得：{out:,.10f} HYPE",
        "",
    ]
    for i, (address, balance, amount, proceeds) in enumerate(results, 1):
        lines.append(
            f"{i}. {address[:8]}…{address[-6:]} | 持仓 {balance:,.6f} | "
            f"卖出 {amount:,.6f} | 预计 {proceeds:,.8f} HYPE"
        )
    lines.extend([
        "",
        f"模拟池剩余：{final_x:,.8f} HYPE / {final_y:,.8f} TOKEN",
        "安全状态：未读取私钥；未签名；未发送任何链上交易。",
        "注意：按钱包顺序逐笔模拟，结果不等于真实报价；真实成交受池子、滑点、Gas 和交易顺序影响。",
    ])
    report = "\n".join(lines)
    print(report)
    if args.telegram:
        send_telegram(report)
        print("\nTelegram report sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
