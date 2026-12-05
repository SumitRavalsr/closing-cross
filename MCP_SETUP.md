# Angel One MCP over HTTPS on the VPS

The production client needs the VPS URL and a device token. The existing VPS runs one read-only MCP server behind Caddy at `https://VPS_PUBLIC_IPV4/mcp`. Caddy obtains and renews a publicly trusted Let's Encrypt IP certificate. No domain is required. Admin SSH is used for VPS maintenance. Client apps connect directly over HTTPS.

## Install or migrate on the VPS

Run these steps once in an authenticated VPS admin session. The root-owned checkout is at `/root/closing-cross-git`. Allow inbound TCP 443 in the VPS provider firewall and check that another service is not using it. Port 80 is not required. The existing encrypted Angel One credential remains at `/etc/closing-cross/angel.json.cred`. If missing, create it with `bash deploy/provision-angel-credentials` in the VPS terminal.

```bash
cd /root/closing-cross-git
git pull --ff-only origin main
bash deploy/install-mcp-https VPS_PUBLIC_IPV4
python3 deploy/create-mcp-token desktop
```

Substitute the actual public IPv4 in the install command. The token command prints a fresh secret in your terminal once. Store it in a password manager and use a separate label per computer or client. The VPS stores only token hashes.

Before updating client settings, verify the public endpoint from a different computer. An HTTP `401` confirms TLS and the authentication challenge work. The first certificate can take a little time to appear.

```bash
curl -i https://VPS_PUBLIC_IPV4/mcp
```

If this fails, check the VPS logs.

```bash
journalctl -u closing-cross-mcp.service -n 50 --no-pager
docker compose -p closing-cross-prod -f compose.prod.yaml logs --tail 50 https
```

Caddy uses the Let's Encrypt `shortlived` profile and TLS-ALPN on port 443. Keep the Caddy data volume and public port 443 available for certificate renewal. Renewal requires no client changes. [Let's Encrypt IP certificates](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability/)

## Connect each client once

In Codex, save the device token in the user environment variable `ANGEL_MCP_TOKEN` and restart Codex so it sees the variable. On Windows you can set it through **Edit environment variables for your account**. Add the MCP entry to your user-level `~/.codex/config.toml`, replacing the previous entry that ran the SSH relay.

```toml
[mcp_servers.angel-one-private]
url = "https://VPS_PUBLIC_IPV4/mcp"
bearer_token_env_var = "ANGEL_MCP_TOKEN"
```

In Antigravity, replace the old SSH entry in the user MCP configuration with the following. Store the real token in your private client configuration. Keep it out of project files and Git.

```json
{
  "mcpServers": {
    "angel-one-private": {
      "serverUrl": "https://VPS_PUBLIC_IPV4/mcp",
      "headers": {
        "Authorization": "Bearer DEVICE_TOKEN"
      }
    }
  }
}
```

When editing an existing configuration, keep any other MCP entries. Reconnect from each client and call `server_status`. Expect `broker_access: read_only`. Then call a read such as `market_quote`. Existing SSH-relay client entries can be removed after HTTPS has been verified. Keep any separate VPS admin SSH settings.

## Manage devices

Issue a token with `python3 deploy/create-mcp-token DEVICE_LABEL` on the VPS. To revoke it, remove `/etc/closing-cross/mcp-tokens/DEVICE_LABEL.sha256` as root. Revocation takes effect on the next HTTP request without restarting. For rotation, create a token under a new label, switch the client to it, then revoke the old label.

Client tokens grant access to private broker data. Connected apps may send tool results to their model provider or retain them in chat history. Broker credentials stay in the encrypted VPS bundle and are mounted read-only in the MCP container. Edit optional SmartAPI headers in the root-owned `/etc/closing-cross/mcp.env`. For software updates, pull the code and rerun the install command with the same IP. Existing device tokens and the certificate volume are reused.

## Tool catalog

| Area | Tools and data |
| --- | --- |
| Instruments and quotes | `search_instruments`, `instrument_master` (filtered public instrument master), `market_quote` (LTP, OHLC, full quote), `last_traded_price`, `instrument_lists` (NSE/BSE intraday lists and cautionary scrips) |
| Historical and derivatives | `historical_data` (candles or historical OI), `option_greeks`, `derivatives_snapshot` (PCR, price/OI movers, OI buildup) |
| Account | `account_snapshot` (profile, funds, holdings, all holdings, positions, order book, trade book), `order_details`, `gtt_rules`, `gtt_rule_details`, `edis_transaction_status` |
| Calculators | `estimate_margin`, `estimate_charges` for hypothetical trades |
| WebSocket captures | `market_ticks` (LTP, quote, snap quote), `order_updates` (new account events) |
| Local only · Live trading | `place_order` (BUY or SELL), `modify_order`, `cancel_order`, `convert_position` |
| Local only · Live GTT | `create_gtt_rule`, `modify_gtt_rule`, `cancel_gtt_rule` |
| Local only · eDIS and session actions | `initiate_edis`, `generate_edis_tpin`, `logout_broker_session` |
| Connectivity | `server_status` checks the MCP connection without starting a broker session |

REST tools use SmartAPI request field names and return the broker's data in `data`. Refresh `tools/list` after upgrading and update callers using the earlier parameter names or page objects. Historical data and other REST lists return the full broker response for each request. GTT rules still take SmartAPI's own `status` array, `page` and `count`. [Angel One SmartAPI](https://smartapi.angelone.in/docs)

Example arguments for `historical_data`:

```json
{
  "exchange": "NSE",
  "symboltoken": "2885",
  "interval": "FIVE_MINUTE",
  "fromdate": "2026-09-01 09:15",
  "todate": "2026-11-30 15:30"
}
```

Use IST for `fromdate` and `todate`. Split date ranges only as needed to fit SmartAPI's interval-specific date windows. The candles are directly in `data`, instead of a nested page object. Quotes use `exchangeTokens`, searches use `searchscrip`, option Greeks use `name` and `expirydate`, and the margin calculator accepts each position's `qty`, `productType`, `tradeType` and optional `orderType`. [SmartAPI historical requests](https://smartapi.angelone.in/docs/MarketData)

`market_ticks` accepts SmartAPI's numeric subscription `mode` and `tokenList` entries with `exchangeType` and `tokens`. WebSocket tools use `seconds` and `limit` to determine when a capture ends. To convert raw market tick prices, divide currency prices by 10,000,000 and other prices by 100. [SmartAPI WebSocket contract](https://smartapi.angelone.in/docs/MarketData)

Order placement returns a broker acknowledgement. Use `account_snapshot` with `view=order_book` or `order_details` with the unique order ID to check status and fills. Modification and cancellation take the ordinary `orderid`. If an action errors, check its broker state before requesting it again. Broker entitlements and exchange rules apply.

The user completes any eDIS TPIN and OTP verification on the CDSL site. Publisher Login and HTTPS postbacks require a separate web integration. This service uses shared server-side login and on-demand WebSocket order updates. Continuous client subscriptions and funds transfer are outside the current MCP coverage. [Angel One SmartAPI](https://smartapi.angelone.in/docs)

