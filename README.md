# ⚡ Scalping Trading Bot

> Production-quality, modular, scalable algorithmic trading bot for Indian Futures & Options.  
> Works with **TradingView alerts** and supports **Dhan** and **Zerodha** broker APIs.

---

## 🎯 Overview

This bot implements an **ultra-short scalping strategy** (30 seconds to 5 minutes holding time) with:

- **3 configurable profit targets** (e.g., 3, 4, 5 points)
- **Stop Loss** with optional trailing SL
- **Max holding time** enforcement
- **Multi-broker** support (Zerodha + Dhan, plus paper trading)
- **TradingView webhook** integration
- **Risk management** (daily loss/profit limits, drawdown, cooldowns)
- **Telegram alerts**
- **Interactive CLI** with manual controls

---

## 🏗 Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                     Signal Sources                           │
│  ┌──────────────┐  ┌──────────┐  ┌──────────────────────┐   │
│  │ TradingView  │  │   CLI    │  │  Manual Commands     │   │
│  │ Webhook      │  │  (BUY)   │  │  (BUY / SELL)       │   │
│  └──────┬───────┘  └────┬─────┘  └──────────┬───────────┘   │
│         │               │                    │               │
│         └───────────────┴────────────────────┘               │
│                         │                                    │
│                    ┌────▼─────┐                              │
│                    │  Signal  │                              │
│                    │  Queue   │                              │
│                    └────┬─────┘                              │
└─────────────────────────┼────────────────────────────────────┘
                          │
┌─────────────────────────▼────────────────────────────────────┐
│                     TRADING BOT                               │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────┐ │
│  │  State   │  │   Risk   │  │ Strategy │  │  Position    │ │
│  │ Machine  │  │ Manager  │  │  Engine  │  │  Monitor     │ │
│  └──────────┘  └──────────┘  └──────────┘  └──────────────┘ │
│         │            │              │              │          │
│         └────────────┴──────────────┴──────────────┘          │
│                              │                                 │
└──────────────────────────────┼─────────────────────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │    BROKER LAYER     │
                    │  ┌────────────────┐ │
                    │  │ Paper Broker   │ │
                    │  │ Zerodha Broker │ │
                    │  │ Dhan Broker    │ │
                    │  └────────────────┘ │
                    └─────────────────────┘
```

### Directory Structure

```
scalping-bot/
├── main.py                  # Entry point
├── requirements.txt         # Dependencies
├── .env.example             # Environment template
├── pytest.ini               # Test config
├── config/                  # Additional config files
├── logs/                    # Log output
├── tests/                   # Test suite
│   ├── test_models.py
│   ├── test_state_machine.py
│   ├── test_risk_manager.py
│   ├── test_paper_broker.py
│   └── test_strategy.py
└── src/
    ├── __init__.py
    ├── config.py            # Settings & validation
    ├── bot.py               # Main bot orchestrator
    ├── core/
    │   ├── models.py        # Domain models (Signal, Order, Position, Trade)
    │   ├── state_machine.py # Bot lifecycle state machine
    │   └── exceptions.py    # Custom exceptions
    ├── brokers/
    │   ├── base.py          # Abstract broker interface
    │   ├── factory.py       # Broker registry
    │   ├── paper.py         # Paper trading simulation
    │   ├── zerodha.py       # Zerodha Kite Connect
    │   └── dhan.py          # Dhan API
    ├── strategies/
    │   └── scalping.py      # Ultra-short scalping strategy
    ├── signals/
    │   └── webhook.py       # TradingView webhook receiver
    ├── risk/
    │   └── manager.py       # Risk controls & daily stats
    ├── cli/
    │   └── __init__.py      # Interactive CLI
    └── utils/
        ├── logging.py       # Structured logging setup
        └── telegram.py      # Telegram alerting
```

---

## 🚀 Quick Start

### 1. Install Dependencies

```bash
cd scalping-bot
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your broker credentials and trading parameters
```

Minimal `.env` for paper trading:

```env
BROKER=paper
TRADING_MODE=paper
```

### 3. Run the Bot

```bash
python main.py
```

You'll see the interactive CLI:

```
╔══════════════════════════════════════════════════════╗
║  ⚡ SCALPING TRADING BOT                             ║
║                                                      ║
║  Type START to begin trading.                        ║
║  Type HELP for all commands.                         ║
║  Type QUIT to exit.                                  ║
╚══════════════════════════════════════════════════════╝

bot> 
```

---

## 🎮 Commands

| Command | Description |
|---------|-------------|
| `START` | Start the bot — begin processing signals & opening trades |
| `STOP` | Stop new entries — manage existing positions until closed |
| `PAUSE` | Pause new entries only — continue managing open positions |
| `RESUME` | Resume accepting new signals |
| `EMERGENCY` | 🚨 Emergency stop — market-close ALL positions immediately |
| `BUY <SYMBOL>` | Send a manual BUY signal (e.g., `BUY NIFTY25APRFUT`) |
| `SELL <SYMBOL>` | Send a manual SELL signal |
| `EXIT <SYMBOL>` | Close the current position for a symbol |
| `EXITALL` | Close ALL open positions immediately |
| `STATUS` | Show full status: PnL, positions, risk stats, win rate |
| `HELP` | Show all commands |
| `QUIT` | Graceful shutdown |

---

## 📊 Trading Workflow

```
           ┌──────────┐
           │  START   │ ◄── You manually start the bot
           └────┬─────┘
                │
        ┌───────▼───────┐
        │   ACTIVE      │ ◄── Bot monitors market continuously
        │  (Scanning)   │
        └───────┬───────┘
                │
        ┌───────▼───────┐
        │ Wait for      │
        │ valid signal  │
        └───────┬───────┘
                │
        ┌───────▼───────┐
        │ Execute Entry  │ ◄── Place market order
        │ + SL/Targets  │
        └───────┬───────┘
                │
        ┌───────▼───────┐
        │ Monitor       │ ◄── Check LTP continuously
        │ Position      │     SL hit? Target hit? Timeout?
        └───────┬───────┘
                │
        ┌───────▼───────┐
        │ Book Profit   │ ◄── Close position
        │ or Cut Loss   │
        └───────┬───────┘
                │
                └──────► Loop back to scanning...
                
                        ┌──────────┐
                        │  STOP    │ ◄── You manually stop
                        └────┬─────┘
                             │
                     ┌───────▼───────┐
                     │  LIQUIDATING  │ ◄── No new entries
                     │  (Managing)   │     Manages existing
                     └───────┬───────┘
                             │
                     ┌───────▼───────┐
                     │   STOPPED     │ ◄── All positions closed
                     └───────────────┘
```

---

## 🔗 TradingView Webhook Integration

### Setup

1. Enable webhook in `.env`:
```env
WEBHOOK_ENABLED=true
WEBHOOK_HOST=0.0.0.0
WEBHOOK_PORT=8080
WEBHOOK_SECRET_TOKEN=your-secret-token
```

2. Configure TradingView alert:
   - **Webhook URL**: `http://your-server:8080/webhook/tradingview`
   - **Message format** (JSON):
   ```json
   {
     "symbol": "{{ticker}}",
     "action": "{{strategy.order.action}}",
     "price": {{close}},
     "strategy": "scalping",
     "exchange": "NFO",
     "secret": "your-secret-token"
   }
   ```

3. Alert fires → bot receives signal → executes if ACTIVE

### Health Check

```bash
curl http://localhost:8080/health
# {"status":"ok","bot_state":"STOPPED"}
```

---

## ⚙ Configuration Reference

### Strategy Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `PROFIT_TARGETS` | `3,4,5` | Comma-separated profit targets in points |
| `STOP_LOSS_POINTS` | `3` | Stop loss distance in points |
| `TRAILING_STOP_LOSS` | `0` | Trailing SL in points (0 = disabled) |
| `MAX_HOLDING_TIME_SECONDS` | `300` | Max trade duration (5 min) |
| `QUANTITY_MULTIPLIER` | `1` | Lot size multiplier |

### Risk Controls

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MAX_CONCURRENT_POSITIONS` | `3` | Max simultaneous open trades |
| `MAX_LOSS_PER_TRADE` | `₹2,000` | Absolute loss limit per trade |
| `MAX_DAILY_LOSS` | `₹10,000` | Hard daily loss limit |
| `MAX_DAILY_PROFIT` | `₹25,000` | Daily profit target |
| `RISK_PER_TRADE_PCT` | `1%` | % of capital risked per trade |
| `MAX_DRAWDOWN_PCT` | `10%` | Emergency stop drawdown threshold |
| `TRADE_COOLDOWN_SECONDS` | `30` | Minimum seconds between trades |

---

## 🔬 Testing

```bash
# Run all tests
pytest

# Run specific test file
pytest tests/test_risk_manager.py -v

# Run with coverage
pytest --cov=src --cov-report=term-missing
```

---

## 🏦 Broker Setup

### Zerodha (Kite Connect)

1. Get API credentials from [Kite Connect](https://kite.trade/)
2. Set in `.env`:
```env
BROKER=zerodha
ZERODHA_API_KEY=your_api_key
ZERODHA_API_SECRET=your_api_secret
ZERODHA_ACCESS_TOKEN=your_access_token
```

### Dhan

1. Get API credentials from [Dhan API](https://api.dhan.co/)
2. Set in `.env`:
```env
BROKER=dhan
DHAN_CLIENT_ID=your_client_id
DHAN_ACCESS_TOKEN=your_access_token
```

### Paper Trading

```env
BROKER=paper
TRADING_MODE=paper
```
No real money — perfect for testing and strategy validation.

---

## 📱 Telegram Alerts

```env
TELEGRAM_ENABLED=true
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
```

Receives real-time alerts:
- 🟢 **ENTRY** — with price, SL, targets
- 🔴 **EXIT** — with PnL and exit reason
- ⚠️ **ALERTS** — state changes, risk emergencies

---

## 🛡 Risk Management Philosophy

The bot uses a layered risk approach:

1. **Pre-Trade Gate**: Every signal must pass all risk checks before execution
2. **Per-Trade**: Stop loss always placed; max holding time enforced
3. **Daily Limits**: Hard daily loss/profit caps stop trading automatically
4. **Drawdown Protection**: Emergency stop if equity drawdown exceeds threshold
5. **Cooldown**: Prevents overtrading after a loss
6. **Concurrent Limits**: Caps maximum simultaneous positions

---

## 🔧 Extending the Bot

### Add a New Broker

1. Subclass `BaseBroker` in `src/brokers/`
2. Implement all abstract methods
3. Register in `src/brokers/factory.py`:
```python
register_broker("mybroker", MyBroker)
```

### Add a New Strategy

1. Create a new class in `src/strategies/`
2. Implement signal processing, entry, and exit logic
3. Wire into the bot in `src/bot.py`

---

## ⚠ Disclaimer

**This software is for educational and research purposes only.**

- Algorithmic trading carries substantial financial risk
- Past performance does not guarantee future results
- Always test thoroughly in paper trading mode before live deployment
- The authors assume no liability for financial losses
- Ensure compliance with all applicable regulations in your jurisdiction
- This is NOT financial advice

---

## 📄 License

Proprietary — All rights reserved.
