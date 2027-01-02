"""Read-only USDT verification. No wallet credentials."""
import hashlib
import os
import re
from decimal import Decimal

import httpx

TRANSFER = "ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
BSC_TOKEN = "55d398326f99059ff775485246999027b3197955"
TRON_TOKEN = "a614f803b6fd780986a42c78ec9c7f77e6ded13c"


def normalize(value):
    value = value.strip().lower().removeprefix("0x")
    return value if re.fullmatch("[0-9a-f]{64}", value) else None


def recipient(network, value):
    if network == "BEP20":
        if not re.fullmatch("0x[0-9a-fA-F]{40}", value):
            raise ValueError("Invalid BSC address")
        return value[2:].lower()
    if network != "TRC20" or len(value) != 34:
        raise ValueError("Invalid TRON address")
    n = 0
    for ch in value:
        n = n * 58 + "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz".index(ch)
    raw = n.to_bytes(25, "big")
    if raw[0] != 65 or hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()[:4] != raw[-4:]:
        raise ValueError("Invalid TRON checksum")
    return raw[1:-4].hex()


def inspect_logs(order, logs, timestamp):
    bsc = order["network"] == "BEP20"
    contract = BSC_TOKEN if bsc else TRON_TOKEN
    target = recipient(order["network"], order["wallet"]).zfill(64)
    amounts = []
    for log in logs:
        topics = [x.lower().removeprefix("0x") for x in log.get("topics", [])]
        if len(topics) != 3 or topics[0] != TRANSFER or topics[2] != target:
            continue
        if log["address"].lower().removeprefix("0x") != contract or log.get("removed"):
            continue
        amounts.append(Decimal(int(log["data"], 16)).scaleb(-18 if bsc else -6))
    if len(amounts) != 1:
        return "review", "Нет единственного перевода USDT на указанный адрес"
    detail = f"{amounts[0]:f} USDT · UTC {timestamp.isoformat()}"
    if amounts[0] != Decimal(str(order["price"])):
        return "review", "Сумма отличается: " + detail
    if not order["opened"] <= timestamp <= order["submitted"]:
        return "review", "Время вне заказа: " + detail
    return "verified", detail


async def check(order):
    from datetime import datetime, timezone
    tx = order["txid"]
    async with httpx.AsyncClient(timeout=8) as client:
        if order["network"] == "BTC":
            response = await client.get("https://blockstream.info/api/tx/" + tx)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            info = response.json()
            if info["txid"] != tx:
                return "review", "TXID не совпадает"
            if not info["status"]["confirmed"]:
                return None
            wallet = order["wallet"]
            if wallet.lower().startswith("bc1"):
                wallet = wallet.lower()
            sats = sum(out["value"] for out in info["vout"]
                       if out.get("scriptpubkey_address") == wallet)
            if sats <= 0:
                return "review", "BTC: перевод на указанный адрес не найден"
            timestamp = datetime.fromtimestamp(info["status"]["block_time"], timezone.utc)
            detail = f"{Decimal(sats).scaleb(-8):.8f} BTC · {timestamp:%Y-%m-%d %H:%M UTC}"
            if timestamp < order["opened"]:
                return "review", "Перевод до заказа: " + detail
            return "review", detail + " · Сверьте сумму и зачисление вручную"

        if order["network"] == "BEP20":
            async def rpc(method, *args):
                response = await client.post(os.environ["BSC_RPC_URL"], json={
                    "jsonrpc": "2.0", "id": 1, "method": method, "params": list(args)})
                response.raise_for_status()
                return response.json()["result"]

            if int(await rpc("eth_chainId"), 16) != 56:
                return "review", "RPC подключён к другой сети"
            receipt = await rpc("eth_getTransactionReceipt", "0x" + tx)
            if not receipt:
                return None
            if receipt["transactionHash"].lower() != "0x" + tx or int(receipt["status"], 16) != 1:
                return "review", "Ошибка транзакции BSC"
            last = await rpc("eth_getBlockByNumber", "finalized", False)
            if int(last["number"], 16) < int(receipt["blockNumber"], 16):
                return None
            block = await rpc("eth_getBlockByNumber", receipt["blockNumber"], False)
            if block["hash"] != receipt["blockHash"]:
                return None
            timestamp = datetime.fromtimestamp(int(block["timestamp"], 16), timezone.utc)
            return inspect_logs(order, receipt["logs"], timestamp)

        headers = {}
        if os.getenv("TRONGRID_API_KEY"):
            headers["TRON-PRO-API-KEY"] = os.environ["TRONGRID_API_KEY"]
        response = await client.post(
            "https://api.trongrid.io/walletsolidity/gettransactioninfobyid",
            headers=headers, json={"value": tx})
        response.raise_for_status()
        info = response.json()
        if not info.get("id"):
            return None
        if info["id"].lower() != tx or info["receipt"].get("result") != "SUCCESS":
            return "review", "Ошибка транзакции TRON"
        timestamp = datetime.fromtimestamp(info["blockTimeStamp"] / 1000, timezone.utc)
        return inspect_logs(order, info.get("log", []), timestamp)
