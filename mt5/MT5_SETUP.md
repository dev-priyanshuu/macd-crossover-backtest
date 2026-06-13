# MetaTrader 5 — setup, run instructions, and the macOS/Wine attempt

This folder contains the third implementation of the MACD-crossover strategy:

- **`MacdCrossover.mq5`** — the MQL5 Expert Advisor. MACD is computed by hand
  (streaming SMA-seeded EMAs, see `UpdateEMA`/`UpdateMacd`); the built-in `iMACD`
  is **not** used. Logic is identical to the vectorbt/Nautilus versions:
  always-in-market reversal, evaluate the cross on each closed bar, execute the
  market order at the next bar's open.
- **`run_mt5_sim.py`** — a faithful Python port of the EA's decision/execution
  model, run on the same EUR/USD H1 CSV with the shared `common/macd.py` and
  `common/metrics.py`. This exists because a native MT5 Strategy Tester report
  could not be produced on this machine (see "macOS attempt" below); it gives a
  third, directly comparable metric set. **It is not a screenshot from the MT5
  tester** — it is clearly labelled as a logic-equivalent simulation.

---

## The macOS / Wine attempt (what was tried and where it blocked)

This machine is **Apple Silicon (M4), macOS, arm64**. MetaTrader 5 — both the
terminal and the `MetaTrader5` Python package — is **Windows-only**, so a native
run requires an emulation layer. The attempt:

| Step | Result |
|---|---|
| Rosetta 2 (needed to run x86-64 Wine on Apple Silicon) | ✅ already installed (`pgrep oahd` succeeds) |
| Download the official MetaQuotes installer `mt5setup.exe` | ✅ downloaded (23.7 MB, verified `PE32+ executable (GUI) x86-64`) |
| Install Wine via `brew install --cask wine-stable` | ❌ **blocked** |
| Run `mt5setup.exe` + Strategy Tester | ⛔ not reachable (depends on the step above; also GUI-only) |

**Why the Wine install blocked (two independent blockers):**

1. **`sudo` with no interactive terminal.** `wine-stable` pulls in the
   `gstreamer-runtime` cask, which runs an Apple `.pkg` installer via `sudo`.
   This environment is non-interactive, so:
   ```
   sudo: a terminal is required to read the password ...
   Error: ... /usr/sbin/installer -pkg gstreamer-1.0-...pkg -target / exited with 1
   ```
2. **Gatekeeper deprecation.** Homebrew reports `wine-stable has been deprecated
   because it does not pass the macOS Gatekeeper check`. Even after a manual
   install it requires a GUI approval (System Settings → Privacy & Security →
   "Open Anyway").

**The deeper blocker:** even with Wine installed, `mt5setup.exe` is a GUI
installer and the Strategy Tester workflow (log into a demo server to download
history → open MetaEditor → compile → configure the tester → run → export the
report) is entirely **GUI-driven**. This session drives the machine over a CLI
only, with no way to interact with windows, so the native tester run is not
achievable here regardless of Wine. The take-home explicitly accepts documenting
this and completing the other two frameworks.

---

## How to produce the real MT5 report (on a machine with a GUI)

### Option A — Windows (simplest)
1. Install MetaTrader 5 from your broker or from MetaQuotes; open a demo account
   (e.g. *MetaQuotes-Demo*) so EUR/USD H1 history is available.
2. Copy `MacdCrossover.mq5` into `MQL5/Experts/` of the terminal's data folder
   (File → Open Data Folder).
3. Open it in **MetaEditor** and press **F7** to compile (expect 0 errors).
4. Open **View → Strategy Tester** and set:
   - Expert: `MacdCrossover`
   - Symbol: **EURUSD**, Timeframe: **H1**
   - Date range: **2023-01-01 → 2024-12-31**
   - Modelling: *Every tick based on real ticks* (or *1 minute OHLC*)
   - Initial deposit: **100000 USD**, Inputs: `InpLots=0.7`, `12/26/9`
5. **Start**, then on the **Backtest** tab right-click → **Report → Save as
   Report (HTML/XLSX)**, and screenshot the **Graph** tab. Drop both into
   `../results/`.

### Option B — macOS via Wine (if you can complete the GUI/sudo steps)
```bash
softwareupdate --install-rosetta --agree-to-license     # if not already done
brew install --cask --no-quarantine wine-stable          # answer the sudo prompt in a real Terminal;
                                                          # approve in Privacy & Security if Gatekeeper blocks
wine ~/Documents/me/test/mt5/mt5setup.exe                 # GUI installer -> click through
# then launch the terminal under Wine and follow Option A's steps 2-5.
```

### Option C — headless MT5 (for CI, once the terminal is installed under Wine)
MT5 can run the tester without manual clicks via a config `.ini`:
```bash
wine "C:/Program Files/MetaTrader 5/terminal64.exe" /config:tester.ini /portable
```
where `tester.ini` sets `[Tester]` keys (`Expert=MacdCrossover`, `Symbol=EURUSD`,
`Period=H1`, `FromDate=2023.01.01`, `ToDate=2024.12.31`, `Deposit=100000`,
`Report=results\\mt5_report`, `ShutdownTerminal=1`). The terminal still needs to
have been installed first — which is the step blocked above.

---

## Verifying the EA against the Python runs
`run_mt5_sim.py` (frictionless, next-bar-open) reproduces the EA's logic and
matches the vectorbt next-bar-open variant **to the cent** (+0.75%, Sharpe 0.116,
−3.88% DD, 968 trades). A real MT5 run will differ mainly by **broker spread**
(MT5 fills at bid/ask, not a single mid price) and by the tester's tick model —
the `run_mt5_sim.py` "0.5 pip spread" figure (−2.64%) brackets that effect.
