# Elysium Read-only Monitor

Independent read-only monitor for Elysium (Chain ID 99901). It polls the public JSON-RPC endpoint, records new blocks and configured public wallet balances in SQLite, and optionally sends Telegram alerts.

## Safety
- Read-only JSON-RPC calls only: `eth_chainId`, `eth_blockNumber`, `eth_getBlockByNumber`, and `eth_getBalance`.
- No private keys, seed phrases, signing, swaps, approvals, or transaction submission.
- Wallets in `wallets.txt` must be public addresses only.
- This service does not modify or depend on any other radar/bot service.

## VPS install (Ubuntu)
Run these commands on the VPS after reviewing this branch:

```bash
sudo apt-get update
sudo apt-get install -y git python3 python3-venv
sudo mkdir -p /opt/elysium-monitor
sudo chown "$USER":"$USER" /opt/elysium-monitor
git clone --branch feature/elysium-monitor https://github.com/huang853312/ponsfamily.git /tmp/ponsfamily-elysium
cp -a /tmp/ponsfamily-elysium/elysium-monitor/. /opt/elysium-monitor/
cd /opt/elysium-monitor
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
nano .env
nano wallets.txt
```

Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` if Telegram alerts are wanted. Put one public EVM address per line in `wallets.txt`. Keep `.env` private; never commit it.

Install the service:

```bash
sudo cp elysium-monitor.service /etc/systemd/system/elysium-monitor.service
sudo systemctl daemon-reload
sudo systemctl enable --now elysium-monitor.service
sudo systemctl status elysium-monitor.service --no-pager
sudo journalctl -u elysium-monitor.service -n 50 --no-pager
```

The service uses `/etc/elysium-monitor.env`; create it from the example and secure it:

```bash
sudo install -m 600 .env.example /etc/elysium-monitor.env
sudo nano /etc/elysium-monitor.env
```

Then restart: `sudo systemctl restart elysium-monitor.service`.

## Configuration
- `RPC_URL`: defaults to `https://rpc.elysium.kinetiq.xyz`
- `EXPECTED_CHAIN_ID`: defaults to `99901`
- `POLL_SECONDS`: defaults to `3`
- `DATABASE_PATH`: defaults to `./data/elysium.db`
- `WALLETS_FILE`: defaults to `./wallets.txt`
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`: optional

The first run records the current head as a baseline (no historical backfill). Subsequent new blocks are recorded and announced. Wallet balances are sampled when a new block is observed.

## Verify
Logs should show the RPC chain ID as 99901 and advancing block heights. SQLite is stored at `data/elysium.db`.


## Automated deployment
A dedicated GitHub Actions workflow deploys this directory to `/opt/elysium-monitor` when this feature branch is updated. It preserves `wallets.txt`, the SQLite data directory, the virtual environment, and `/etc/elysium-monitor.env`; it does not deploy or restart any other service.

Deployment verification: the workflow must report the dedicated `elysium-monitor.service` as active before deployment is considered successful.


## Manual batch-sell paper simulation (no live transactions)

```bash
# Fill wallet_positions.csv with public addresses and each wallet's current TOKEN balance.
# Example CSV columns: address,token_balance
.venv/bin/python batch_paper_sell.py --percent 50
```

The simulator processes each wallet sequentially against a virtual constant-product pool and prints each wallet's hypothetical TOKEN sold and HYPE proceeds. To send the report to the configured Telegram destination, add `--telegram` and one or more `--env-file` arguments pointing to existing protected environment files.

- This is a paper simulation only. It does not query token balances, request wallet signatures, use private keys, approve tokens, or broadcast transactions.
- The included `wallet_positions.csv` is only a template. Populate it with public addresses and independently verified token balances before running.
- Results are estimates under the supplied virtual reserves and fee; they are not executable quotes.
- Live multi-wallet trading is not enabled by this tool.
