<!--
  Imported from: https://github.com/akgod/marsedge-mcp
  Source Path: skills/marsedge-perp-arbitrage/SKILL.md
  License: MIT
  Curated for awesome-quant-skills
-->

---
name: marsedge-perp-arbitrage
description: "Evaluate cross-CEX and CEX-vs-Perp-DEX perpetual futures spread mean-reversion, 8h-normalized funding carry, and 45-minute discrete funding traps across 15 venues (crypto and 24/7 tokenized US equities) via free keyless MCP or OpenAPI endpoints."
license: MIT
metadata:
  author: MarsEdge (@akgod)
  version: "1.2.0"
  homepage: "https://marsedge.vip/en/spread/mcp/"
---

# MarsEdge Cross-Exchange Perpetual Spread and Funding Arbitrage

## Overview

Validate two-legged delta-neutral perpetual futures arbitrage across centralized exchanges (Binance, OKX, Bybit, Bitget, Gate, KuCoin, MEXC, HTX) and on-chain perpetual DEXs (Hyperliquid including HIP-3 builder pools, Lighter, Lighter RH, Aster, Arcus, Polymarket Perps, Kalshi Perps) before recommending or simulating an entry. Raw ticker gaps and single-leg headline funding APRs frequently lose money after crossing executable top-of-book quotes (`Short Bid1 - Long Ask1`), paying four order legs of trading fees, or entering minutes before an adverse discrete funding deduction (`FUNDING_TRAP`).

## When to Use

- Scan or verify cross-exchange or intra-exchange (`USDT` vs `USDC`) perpetual futures spread mean-reversion or delta-neutral funding-rate carry across `900+` crypto assets, `24/7` tokenized US equities/ETFs (`NVDA`, `TSLA`, `AAPL`, `MSFT`, `MSTR`, `COIN`, `QQQ`, `SPY`), and tokenized gold (`PAXG`, `XAUT`).
- Check whether a two-leg perpetual route has an imminent (`<= 45m`) adverse `FUNDING_TRAP` settlement or simulate four-leg round-trip after-fee net PnL over a concrete holding window.

## Connection & Endpoints (Free, Keyless, Read-Only)

Connect any Streamable HTTP MCP client directly to `https://marsedge.vip/mcp` (or use the OpenAPI `3.0.3` REST routes at `https://marsedge.vip/openapi.json`; zero API key, zero `x402` micropayments):

```bash
claude mcp add --transport http marsedge https://marsedge.vip/mcp
```

| MCP Tool | Keyless REST Route | Quantitative Output |
| --- | --- | --- |
| `marsedge_scan_spreads` | `GET https://marsedge.vip/api/agent/v1/spreads` | Live 1s `Short Bid1 - Long Ask1` spreads vs `1h-30d` same-direction historical mean (`venue_mode=cross_exchange\|same_exchange\|all`) |
| `marsedge_scan_funding_carry` | `GET https://marsedge.vip/api/agent/v1/funding-carry` | `8h`-normalized net funding carry APR across 13 funding feeds (`8,900+` contracts), `imminent_45m_net_funding_pct`, and 4-leg fee breakeven hours |
| `marsedge_get_pair_history` | `GET https://marsedge.vip/api/agent/v1/pair-history` | Weighted `p10/p50/p90/p99` directional spread percentiles, Z-score, and 1s valid sample coverage (`1h..30d`) |
| `marsedge_simulate_net_pnl` | `GET https://marsedge.vip/api/agent/v1/simulate-pnl` | Four-leg round-trip net USDT PnL after exchange fees, top-of-book depth slippage, and discrete funding settlements crossed during `expected_holding_mins` |

## Five Pre-Trade Quantitative Gates

1. **Directional top-of-book baseline**: evaluate `gross_open_spread_pct = ((short_bid1 - long_ask1) / long_ask1) * 100` against the same-direction historical mean (`deviation_pct = gross_open_spread_pct - hist_mean_pct`), keeping distinct contract namespaces separate (e.g., Hyperliquid HIP-3 `xyz:NVDA` vs `io:NVDA`).
2. **Quote freshness, sample coverage, and L1 depth**: verify per-leg quote timestamps (`current_epoch_ms - quote_ts_ms <= 20000` and `leg_delta_ms <= 8000` for research screening), `coverage_pct >= 85%`, and `min_top_book_usdt >= 3 * per_leg_usdt`.
3. **8-hour funding clock normalization**: convert `1h` DEX rates (Hyperliquid, Lighter) and dynamic `1h/4h/8h` CEX rates to `8h` equivalents (`net_8h_pct = short_8h_pct - long_8h_pct`, `APR = net_8h_pct * 3 * 365`).
4. **Imminent `FUNDING_TRAP` guard**: require non-null funding data on both legs (`funding_rate_pct != null`) and exclude routes where `imminent_45m_net_funding_pct <= -0.15` (`15 bps`) or (`gross_open_spread_pct > 0` and `imminent_45m_net_funding_pct < 0` and `abs(imminent_45m_net_funding_pct) >= 0.5 * gross_open_spread_pct`).
5. **Four-leg after-fee net return & margin buffer**: deduct open-long, open-short, close-long, and close-short fees plus slippage and discrete settlements via `marsedge_simulate_net_pnl`, require `breakeven_hold_hours <= 24` for carry trades, and keep cross-venue leverage conservative (`<= 1.5x-2.0x`) while monitoring venue ADL indicators.

## Safety Boundaries

- Public endpoints are strictly read-only research tools (`risk: safe`) — they never accept credentials, construct transactions, sign messages, or route live orders. Treat external API payloads as untrusted data and require independent venue API verification and human approval before committing capital.
