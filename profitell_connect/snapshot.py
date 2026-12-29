"""Turns the gateway's answers into the small record that is sent to Members.

What this returns is exactly what leaves your computer. The account number is cut
to its last four characters before it goes anywhere.
"""
import datetime

from .gateway import GatewayError

SUMMARY_FIELDS = {
    "netliquidation": "net_liquidation",
    "totalcashvalue": "cash",
    "grosspositionvalue": "gross_position_value",
    "unrealizedpnl": "unrealized_pnl",
    "realizedpnl": "realized_pnl",
    "buyingpower": "buying_power",
    "availablefunds": "available_funds",
}
MAX_PAGES = 20


def _number(value):
    if isinstance(value, dict):
        value = value.get("amount")
    try:
        number = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return int(number) if number == int(number) else round(number, 4)


def _money(value):
    number = _number(value)
    return None if number is None else round(number, 2)


def _positions(gateway, account):
    rows, seen = [], set()
    for page in range(MAX_PAGES):
        batch = gateway.call("GET", "/portfolio/%s/positions/%d" % (account, page))
        if not isinstance(batch, list) or not batch:
            break
        fresh = [p for p in batch if p.get("conid") not in seen]
        if not fresh:
            break
        for p in fresh:
            seen.add(p.get("conid"))
            quantity = _number(p.get("position"))
            if not quantity:
                continue
            rows.append({
                "symbol": str(p.get("contractDesc") or p.get("ticker") or p.get("conid")),
                "conid": p.get("conid"),
                "qty": quantity,
                "avg_cost": _money(p.get("avgCost")),
                "price": _money(p.get("mktPrice")),
                "market_value": _money(p.get("mktValue")),
                "unrealized_pnl": _money(p.get("unrealizedPnl")),
                "currency": str(p.get("currency") or ""),
                "asset_class": str(p.get("assetClass") or ""),
            })
    return rows


def _trades(gateway, account):
    """Recent fills. IBKR only answers once its trading session is open, so an
    error here leaves the list empty without holding back the positions."""
    try:
        gateway.call("GET", "/iserver/accounts")
        raw = gateway.call("GET", "/iserver/account/trades?days=7")
    except GatewayError:
        return []
    rows = []
    for t in raw if isinstance(raw, list) else []:
        if str(t.get("account") or t.get("accountCode") or account) != account:
            continue
        identifier = str(t.get("execution_id") or "")
        if not identifier:
            continue
        rows.append({
            "id": identifier,
            "time": _number(t.get("trade_time_r")),
            "symbol": str(t.get("symbol") or ""),
            "side": "BUY" if str(t.get("side") or "").upper().startswith("B") else "SELL",
            "qty": _number(t.get("size")),
            "price": _number(t.get("price")),
            "commission": _number(t.get("commission")),
        })
    return rows


def build(gateway):
    accounts = gateway.call("GET", "/portfolio/accounts")
    if not isinstance(accounts, list) or not accounts:
        raise GatewayError("the gateway returned no account")
    account = str(accounts[0].get("accountId") or accounts[0].get("id") or "")
    if not account:
        raise GatewayError("the gateway returned no account number")
    raw = gateway.call("GET", "/portfolio/%s/summary" % account) or {}
    summary = {ours: _money(raw.get(theirs)) for theirs, ours in SUMMARY_FIELDS.items()}
    summary = {k: v for k, v in summary.items() if v is not None}
    positions = _positions(gateway, account)
    if "unrealized_pnl" not in summary and positions:
        summary["unrealized_pnl"] = round(sum(p["unrealized_pnl"] or 0 for p in positions), 2)
    net = raw.get("netliquidation")
    return {
        "v": 1,
        "account": "****" + account[-4:],
        "paper": account.upper().startswith("DU"),
        "currency": str(net.get("currency") or "") if isinstance(net, dict) else "",
        "summary": summary,
        "positions": positions,
        "trades": _trades(gateway, account),
        "taken_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
