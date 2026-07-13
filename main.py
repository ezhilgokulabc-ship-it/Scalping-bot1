#!/usr/bin/env python3
"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Main Entry Point
──────────────────────────────────────────────────────────────────────
Usage:
    python main.py                 # Interactive CLI mode
    python main.py status          # Single-command mode
    python main.py start           # Start bot (non-interactive)
──────────────────────────────────────────────────────────────────────
"""

import asyncio
import sys

from src.cli import main as cli_main

if __name__ == "__main__":
    asyncio.run(cli_main())
