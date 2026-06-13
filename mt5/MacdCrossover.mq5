//+------------------------------------------------------------------+
//|                                               MacdCrossover.mq5   |
//|   MACD-crossover reversal Expert Advisor.                         |
//|                                                                   |
//|   The MACD is computed BY HAND (streaming SMA-seeded EMAs) -       |
//|   the built-in iMACD indicator is deliberately NOT used, to match |
//|   the vectorbt and Nautilus implementations exactly.              |
//|                                                                   |
//|   Strategy (always-in-market reversal):                           |
//|     * MACD crosses ABOVE signal  -> be long  InpLots              |
//|     * MACD crosses BELOW signal  -> be short InpLots              |
//|                                                                   |
//|   The cross is evaluated on each just-CLOSED bar; the resulting    |
//|   market order therefore executes at the OPEN of the new bar      |
//|   (next-bar-open execution, no look-ahead).                       |
//+------------------------------------------------------------------+
#property copyright "Take-home: MACD crossover"
#property version   "1.00"
#property strict

#include <Trade/Trade.mqh>

//--- inputs (defaults match the Python runs: 0.7 lot = 70,000 EUR) ---
input int    InpFast   = 12;     // fast EMA period
input int    InpSlow   = 26;     // slow EMA period
input int    InpSignal = 9;      // signal EMA period
input double InpLots   = 0.7;    // position size in lots

CTrade trade;

//--- streaming MACD state (mirrors common/macd.py MacdStreamer) -------
double   g_fastEMA = 0.0, g_slowEMA = 0.0, g_sigEMA = 0.0;
double   g_fastSum = 0.0, g_slowSum = 0.0, g_sigSum = 0.0;  // SMA-seed sums
int      g_fastCnt = 0,   g_slowCnt = 0,   g_sigCnt = 0;
bool     g_fastSeed = false, g_slowSeed = false, g_sigSeed = false;

bool     g_macdReady = false;
bool     g_sigReady  = false;
double   g_prevDiff  = 0.0;
bool     g_havePrev  = false;

datetime g_lastBarTime = 0;

//+------------------------------------------------------------------+
//| Update one SMA-seeded EMA with a new price.                       |
//| Returns true once the EMA is seeded (value valid in `ema`).       |
//+------------------------------------------------------------------+
bool UpdateEMA(const double price, const int period,
               double &ema, double &sum, int &cnt, bool &seeded)
{
   if(!seeded)
   {
      sum += price;
      cnt++;
      if(cnt == period)
      {
         ema    = sum / period;   // seed = SMA of first `period` values
         seeded = true;
         return true;
      }
      return false;
   }
   const double alpha = 2.0 / (period + 1.0);
   ema = alpha * price + (1.0 - alpha) * ema;
   return true;
}

//+------------------------------------------------------------------+
//| Feed one closed-bar price into the MACD streamer; set cross flags.|
//+------------------------------------------------------------------+
void UpdateMacd(const double close, bool &bullish, bool &bearish)
{
   bullish = false;
   bearish = false;

   const bool f = UpdateEMA(close, InpFast, g_fastEMA, g_fastSum, g_fastCnt, g_fastSeed);
   const bool s = UpdateEMA(close, InpSlow, g_slowEMA, g_slowSum, g_slowCnt, g_slowSeed);
   if(!f || !s)
      return;

   const double macd = g_fastEMA - g_slowEMA;
   g_macdReady = true;

   const bool sg = UpdateEMA(macd, InpSignal, g_sigEMA, g_sigSum, g_sigCnt, g_sigSeed);
   if(!sg)
      return;
   g_sigReady = true;

   const double diff = macd - g_sigEMA;
   if(g_havePrev)
   {
      if(diff > 0.0 && g_prevDiff <= 0.0) bullish = true;
      else if(diff < 0.0 && g_prevDiff >= 0.0) bearish = true;
   }
   g_prevDiff = diff;
   g_havePrev = true;
}

//+------------------------------------------------------------------+
//| Reverse / open to a long position of InpLots.                     |
//+------------------------------------------------------------------+
void GoLong()
{
   if(PositionSelect(_Symbol))
   {
      if((ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY)
         return;                         // already long
      trade.PositionClose(_Symbol);      // close the short first
   }
   trade.Buy(InpLots, _Symbol);
}

//+------------------------------------------------------------------+
//| Reverse / open to a short position of InpLots.                    |
//+------------------------------------------------------------------+
void GoShort()
{
   if(PositionSelect(_Symbol))
   {
      if((ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_SELL)
         return;                         // already short
      trade.PositionClose(_Symbol);      // close the long first
   }
   trade.Sell(InpLots, _Symbol);
}

//+------------------------------------------------------------------+
int OnInit()
{
   trade.SetExpertMagicNumber(20240613);
   trade.SetTypeFillingBySymbol(_Symbol);
   g_lastBarTime = 0;
   return(INIT_SUCCEEDED);
}

//+------------------------------------------------------------------+
//| Process exactly once per newly-closed bar.                        |
//+------------------------------------------------------------------+
void OnTick()
{
   const datetime t = iTime(_Symbol, PERIOD_CURRENT, 0);
   if(t == g_lastBarTime)
      return;                            // same bar, nothing to do
   g_lastBarTime = t;

   // The bar at index 1 has just closed; evaluate the cross on its close.
   const double close = iClose(_Symbol, PERIOD_CURRENT, 1);

   bool bullish, bearish;
   UpdateMacd(close, bullish, bearish);
   if(!g_sigReady)
      return;

   // Act at the new bar's open (current market) -> next-bar-open execution.
   if(bullish)
      GoLong();
   else if(bearish)
      GoShort();
}
//+------------------------------------------------------------------+
