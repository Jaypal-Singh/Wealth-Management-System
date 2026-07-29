import React, { useEffect, useRef, useState, useCallback } from "react";
import {
  Settings,
  Maximize2,
  Camera,
  Save,
  Search,
  ChevronDown,
  Crosshair,
  Undo2,
  Redo2,
  Info,
  Clock,
  ArrowLeft,
  RefreshCw,
} from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import TradingViewChart from "../../../../Components/Chart/TradingViewChart";
import BuyWindow from "../../../../Components/Buy&SellWindow/BuyWindow/BuyWindow";
import SellWindow from "../../../../Components/Buy&SellWindow/SellWindow/SellWindow";
import { useSocket } from "../../../../context/SocketContext";
import { parseTickData } from "../../../../utils/stockDataParser";

const BACKEND_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000';
const FNO_INDICES = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX"];

function ChartSection() {
  const navigate = useNavigate();
  const location = useLocation();
  const stock = location.state?.stock;
  const isMobileView = location.pathname.includes('/trade/chart');
  const { socket, isConnected } = useSocket();

  const [interval, setInterval] = React.useState('FIVE_MINUTE');
  const [showIntervalMenu, setShowIntervalMenu] = React.useState(false);

  const intervals = [
    { label: '1m', value: 'ONE_MINUTE' },
    { label: '5m', value: 'FIVE_MINUTE' },
    { label: '15m', value: 'FIFTEEN_MINUTE' },
    { label: '30m', value: 'THIRTY_MINUTE' },
    { label: '1h', value: 'ONE_HOUR' },
    { label: '1d', value: 'ONE_DAY' },
  ];

  const currentIntervalLabel = intervals.find(i => i.value === interval)?.label || '5m';

  const [hoveredCandle, setHoveredCandle] = React.useState(null);

  // --- Option chain & direct trading states ---
  const getIndexBaseName = (name) => {
    if (!name) return "";
    const n = name.toUpperCase();
    if (n.includes("BANKNIFTY") || n.includes("BANK NIFTY") || n.includes("NIFTY BANK")) return "BANKNIFTY";
    if (n.includes("FINNIFTY") || n.includes("FIN NIFTY") || n.includes("NIFTY FIN")) return "FINNIFTY";
    if (n.includes("MIDCPNIFTY") || n.includes("MID CAP NIFTY") || n.includes("NIFTY MID")) return "MIDCPNIFTY";
    if (n.includes("NIFTY")) return "NIFTY";
    if (n.includes("SENSEX")) return "SENSEX";
    return name;
  };

  const indexBaseName = React.useMemo(() => getIndexBaseName(stock?.name || stock?.symbol), [stock]);
  const isIndex = Boolean(stock && FNO_INDICES.includes(indexBaseName));
  const [expiries, setExpiries] = React.useState([]);
  const [selectedExpiry, setSelectedExpiry] = React.useState('');
  const [optionChain, setOptionChain] = React.useState([]);
  const [selectedStrike, setSelectedStrike] = React.useState('');
  const [optionType, setOptionType] = React.useState('CE'); // 'CE' or 'PE'
  const [optionLtp, setOptionLtp] = React.useState(0);
  const [optionChainLoading, setOptionChainLoading] = React.useState(false);
  const [selectedOptionContract, setSelectedOptionContract] = React.useState(null);
  const [autoTradeActive, setAutoTradeActive] = React.useState(false);

  // Sync auto-trader status on mount
  React.useEffect(() => {
    const userInfo = JSON.parse(localStorage.getItem('userInfo') || '{}');
    if (!userInfo?.token) return;
    fetch(`${BACKEND_URL}/api/strategy/auto-trade/status`, {
      headers: { 'Authorization': `Bearer ${userInfo.token}` }
    })
      .then(res => res.json())
      .then(json => {
        if (json.success) {
          setAutoTradeActive(json.auto_trade_enabled);
        }
      })
      .catch(err => console.error("Failed to fetch auto trade status:", err));
  }, []);

  const handleToggleAutoTrade = async () => {
    try {
      const userInfo = JSON.parse(localStorage.getItem('userInfo') || '{}');
      const token = userInfo?.token;
      if (!token) return;
      const res = await fetch(`${BACKEND_URL}/api/strategy/auto-trade/toggle`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ enabled: !autoTradeActive })
      });
      const data = await res.json();
      if (data.success) {
        setAutoTradeActive(data.auto_trade_enabled);
      }
    } catch (e) {
      console.error("Failed to toggle auto trade:", e);
    }
  };

  // Buy/Sell overlays
  const [showBuyWindow, setShowBuyWindow] = React.useState(false);
  const [showSellWindow, setShowSellWindow] = React.useState(false);
  const [selectedStockForOrder, setSelectedStockForOrder] = React.useState(null);

  // --- Live price data stored in a single ref (no re-render on every tick field update) ---
  const liveDataRef = React.useRef({
    ltp: stock?.ltp || stock?.price || 0,
    change: stock?.change || 0,
    changePercent: stock?.changePercent || 0,
    isUp: stock?.isUp ?? true,
    open: stock?.open || 0,
    high: stock?.high || 0,
    low: stock?.low || 0,
    close: stock?.close || 0,
  });

  // Single tick counter — only used to trigger a re-render when new tick arrives
  const [, forceUpdate] = React.useReducer(x => x + 1, 0);

  // Subscribe to live socket ticks for this stock
  React.useEffect(() => {
    if (!socket || !isConnected || !stock?.token) return;

    const handleTick = (tickData) => {
      try {
        const parsed = parseTickData(tickData);
        if (!parsed || parsed.token !== stock.token) return;

        const ltp = parsed.ltp;
        if (!ltp) return;

        const prevClose = liveDataRef.current.close || stock?.close || stock?.ltp || ltp;
        const chg = ltp - prevClose;
        const chgPct = prevClose > 0 ? (chg / prevClose) * 100 : 0;

        // Mutate ref directly — no re-render per field, just one below
        liveDataRef.current = {
          ltp,
          change: parseFloat(chg.toFixed(2)),
          changePercent: parseFloat(chgPct.toFixed(2)),
          isUp: chg >= 0,
          open: parsed.open || liveDataRef.current.open,
          high: parsed.high ? Math.max(liveDataRef.current.high, parsed.high) : liveDataRef.current.high,
          low: parsed.low
            ? (liveDataRef.current.low === 0 ? parsed.low : Math.min(liveDataRef.current.low, parsed.low))
            : liveDataRef.current.low,
          close: liveDataRef.current.close,
        };

        forceUpdate(); // Single re-render per tick
      } catch (e) {
        console.error('ChartSection tick error:', e);
      }
    };

    socket.on('tick_data', handleTick);
    return () => socket.off('tick_data', handleTick);
  }, [socket, isConnected, stock?.token]);

  // Reset ref when stock changes (navigation to different stock)
  React.useEffect(() => {
    if (stock) {
      liveDataRef.current = {
        ltp: stock.ltp || stock.price || 0,
        change: stock.change || 0,
        changePercent: stock.changePercent || 0,
        isUp: stock.isUp ?? true,
        open: stock.open || 0,
        high: stock.high || 0,
        low: stock.low || 0,
        close: stock.close || 0,
      };
      forceUpdate();
    }
  }, [stock?.token]);

  // Read from ref for display
  const live = liveDataRef.current;
  const displayOpen = hoveredCandle ? hoveredCandle.open : (live.open || live.ltp);
  const displayHigh = hoveredCandle ? hoveredCandle.high : (live.high || live.ltp);
  const displayLow = hoveredCandle ? hoveredCandle.low : (live.low || live.ltp);
  const displayClose = hoveredCandle ? hoveredCandle.close : live.ltp;
  const liveLtp = live.ltp;
  const liveChange = live.change;
  const liveChangePercent = live.changePercent;
  const liveIsUp = hoveredCandle ? (hoveredCandle.close >= hoveredCandle.open) : live.isUp;
  const textColor = liveIsUp ? "text-[#089981]" : "text-[#f23645]";

  // --- Fetch Option Expiries ---
  React.useEffect(() => {
    if (!isIndex || !indexBaseName) return;
    fetch(`${BACKEND_URL}/api/option-chain/custom/expiries/${indexBaseName}`)
      .then(res => res.json())
      .then(json => {
        if (json.success && json.data && json.data.length > 0) {
          setExpiries(json.data);
          setSelectedExpiry(json.data[0]);
        }
      })
      .catch(err => console.error("Failed to fetch custom expiries:", err));
  }, [isIndex, indexBaseName]);

  // --- Fetch Option Chain on Expiry Selection ---
  React.useEffect(() => {
    if (!isIndex || !indexBaseName || !selectedExpiry) return;
    setOptionChainLoading(true);
    fetch(`${BACKEND_URL}/api/option-chain/custom/chain`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${JSON.parse(localStorage.getItem('userInfo') || '{}')?.token}`
      },
      body: JSON.stringify({ name: indexBaseName, expirydate: selectedExpiry })
    })
      .then(res => res.json())
      .then(json => {
        if (json.success && json.data) {
          setOptionChain(json.data);
          // Set initial strike closest to spot price (ATM)
          const strikes = json.data.map(d => d.strikePrice);
          const spot = liveLtp || stock.price || 0;
          if (strikes.length > 0 && spot > 0) {
            const atm = strikes.reduce((prev, curr) => Math.abs(curr - spot) < Math.abs(prev - spot) ? curr : prev);
            setSelectedStrike(atm);
          } else if (strikes.length > 0) {
            setSelectedStrike(strikes[Math.floor(strikes.length / 2)]);
          }
        }
      })
      .catch(err => console.error("Failed to fetch option chain:", err))
      .finally(() => setOptionChainLoading(false));
  }, [isIndex, indexBaseName, selectedExpiry]);

  // --- Calculate Selected Option Contract ---
  React.useEffect(() => {
    if (!selectedStrike || !optionChain || optionChain.length === 0) return;
    const row = optionChain.find(r => r.strikePrice === Number(selectedStrike));
    if (row) {
      const contract = row[optionType];
      setSelectedOptionContract(contract);
      if (contract) {
        setOptionLtp(contract.price || contract.ltp || 0);
      }
    }
  }, [selectedStrike, optionType, optionChain]);

  // --- Subscribe to selected option live tick stream ---
  React.useEffect(() => {
    if (!socket || !isConnected || !selectedOptionContract?.token) return;

    socket.emit('subscribe_stocks', {
      tokens: [selectedOptionContract],
      mode: 1
    });

    const handleOptionTick = (tickData) => {
      try {
        const parsed = parseTickData(tickData);
        if (parsed && parsed.token === selectedOptionContract.token) {
          if (parsed.ltp) {
            setOptionLtp(parsed.ltp);
          }
        }
      } catch (e) {
        console.error("Option tick parse error:", e);
      }
    };

    socket.on('tick_data', handleOptionTick);
    return () => {
      socket.off('tick_data', handleOptionTick);
      if (socket && isConnected && selectedOptionContract) {
        socket.emit('unsubscribe_stocks', {
          tokens: [selectedOptionContract]
        });
      }
    };
  }, [socket, isConnected, selectedOptionContract?.token]);

  const handleCrosshairMove = React.useCallback((data) => {
    setHoveredCandle(prev => {
      if (!data && !prev) return prev;
      if (data && prev && data.time === prev.time) return prev;
      return data;
    });
  }, []);

  return (
    <div className="flex flex-col h-full bg-[var(--bg-main)] text-[var(--text-secondary)]">

      {/* Buy/Sell Windows */}
      {showBuyWindow && selectedStockForOrder && (
        <BuyWindow
          uid={selectedStockForOrder.token}
          stockName={selectedStockForOrder.name}
          stockSymbol={selectedStockForOrder.symbol}
          stockPrice={selectedStockForOrder.price || 0}
          stockChange={selectedStockForOrder.change || 0}
          stockChangePercent={selectedStockForOrder.percent || 0}
          exchange={selectedStockForOrder.exch_seg || selectedStockForOrder.exchange || 'NSE'}
          onClose={() => setShowBuyWindow(false)}
          onSwitchToSell={() => {
            setShowBuyWindow(false);
            setShowSellWindow(true);
          }}
        />
      )}
      {showSellWindow && selectedStockForOrder && (
        <SellWindow
          uid={selectedStockForOrder.token}
          stockName={selectedStockForOrder.name}
          stockSymbol={selectedStockForOrder.symbol}
          stockPrice={selectedStockForOrder.price || 0}
          stockChange={selectedStockForOrder.change || 0}
          stockChangePercent={selectedStockForOrder.percent || 0}
          exchange={selectedStockForOrder.exch_seg || selectedStockForOrder.exchange || 'NSE'}
          onClose={() => setShowSellWindow(false)}
          onSwitchToBuy={() => {
            setShowSellWindow(false);
            setShowBuyWindow(true);
          }}
        />
      )}

      {/* Mobile Header */}
      {isMobileView && (
        <div className="flex items-center justify-between p-4 border-b border-[var(--border-primary)] bg-[var(--bg-main)] shrink-0">
          <div className="flex items-center gap-3">
            <button onClick={() => navigate(-1)} className="text-[var(--text-secondary)]">
              <ArrowLeft size={24} />
            </button>
            <div>
              <h1 className="text-[var(--text-primary)] text-lg font-bold uppercase">{stock?.name || "CHART"}</h1>
              {stock && (
                <div className="text-[10px] font-bold flex items-center gap-1">
                  <span className="text-[var(--text-muted)]">{stock.exchange}</span>
                  <span className="text-[var(--text-secondary)]">•</span>
                  <span className="text-[var(--text-primary)]">₹{stock.price}</span>
                  <span className={stock.isUp ? 'text-[#089981]' : 'text-[#f23645]'}>{stock.percent}%</span>
                </div>
              )}
            </div>
          </div>
          {/* Mobile Interval Selector */}
          <div className="relative">
            <button
              onClick={() => setShowIntervalMenu(!showIntervalMenu)}
              className="flex items-center gap-1 text-xs font-bold px-2 py-1 bg-[var(--bg-card)] border border-[var(--border-primary)] rounded"
            >
              {currentIntervalLabel} <ChevronDown size={12} />
            </button>
            {showIntervalMenu && (
              <div className="absolute right-0 top-full mt-1 bg-[var(--bg-card)] border border-[var(--border-primary)] rounded shadow-xl z-50 py-1 min-w-[80px]">
                {intervals.map(opt => (
                  <div
                    key={opt.value}
                    className={`px-3 py-2 text-xs cursor-pointer hover:bg-[var(--bg-secondary)] ${interval === opt.value ? 'text-[var(--accent-primary)]' : 'text-[var(--text-secondary)]'}`}
                    onClick={() => {
                      setInterval(opt.value);
                      setShowIntervalMenu(false);
                    }}
                  >
                    {opt.label}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Upper Toolbar - Desktop Only */}
      {!isMobileView && (
        <div className="flex items-center justify-between p-1 border-b border-[var(--border-primary)] bg-[var(--bg-main)]">
          <div className="flex items-center gap-3 px-2">
            {/* Desktop Interval Selector */}
            <div className="relative">
              <div
                className="flex items-center gap-1 text-xs font-bold border-r border-[var(--border-primary)] pr-3 cursor-pointer hover:text-[var(--text-primary)]"
                onClick={() => setShowIntervalMenu(!showIntervalMenu)}
              >
                {currentIntervalLabel} <ChevronDown size={10} />
              </div>
              {showIntervalMenu && (
                <div className="absolute left-0 top-full mt-2 bg-[var(--bg-card)] border border-[var(--border-primary)] rounded shadow-xl z-50 py-1 min-w-[80px]">
                  {intervals.map(opt => (
                    <div
                      key={opt.value}
                      className={`px-4 py-2 text-xs cursor-pointer hover:bg-[var(--bg-secondary)] ${interval === opt.value ? 'text-[var(--accent-primary)]' : ''}`}
                      onClick={() => {
                        setInterval(opt.value);
                        setShowIntervalMenu(false);
                      }}
                    >
                      {opt.label}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="flex gap-4 items-center text-[var(--text-muted)]">
              <span className="flex items-center gap-1 text-[11px] hover:text-[var(--text-primary)] cursor-pointer">
                Indicators
              </span>
              <div className="h-4 w-[1px] bg-[var(--border-primary)]"></div>
              <div className="flex items-center gap-2">
                <span className="text-[10px]">Instant Orders</span>
                <div className="w-10 h-5 bg-[var(--bg-card)] border border-[var(--border-primary)] rounded-full relative">
                  <div className="absolute right-1 top-1 w-2.5 h-2.5 bg-[var(--accent-primary)] rounded-full"></div>
                </div>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-4 px-2">
            <div className="flex gap-3 text-[var(--text-muted)]">
              <Undo2 size={16} className="cursor-not-allowed" />
              <Redo2 size={16} className="cursor-not-allowed" />
            </div>
            <div className="flex items-center gap-2 text-[var(--accent-primary)] text-[10px] font-bold border border-[var(--border-primary)] px-2 py-1 rounded">
              SCALPER MODE <Maximize2 size={12} />
            </div>
            <div className="flex items-center gap-2 text-[var(--text-muted)]">
              <Save size={16} />
              <Settings size={16} />
              <Camera size={16} />
            </div>
          </div>
        </div>
      )}

      {!isMobileView && stock && (
        <div className="flex items-center p-2 text-[12px] border-b border-[var(--border-primary)] bg-[var(--bg-main)]">
          <span className="font-bold text-[var(--text-primary)] mr-2 uppercase">
            {stock.name} • {stock.exch_seg || stock.exchange}
          </span>
          <div className="flex gap-2">
            <span className="text-[var(--text-muted)]">
              O<span className={textColor}>{displayOpen}</span>
            </span>
            <span className="text-[var(--text-muted)]">
              H<span className={textColor}>{displayHigh}</span>
            </span>
            <span className="text-[var(--text-muted)]">
              L<span className={textColor}>{displayLow}</span>
            </span>
            <span className="text-[var(--text-muted)]">
              C<span className={textColor}>{displayClose}</span>
            </span>
            {!hoveredCandle && (
              <span className={`${liveIsUp ? "text-[#089981]" : "text-[#f23645]"} font-bold`}>
                {liveChange > 0 ? "+" : ""}{liveChange} ({liveChangePercent}%)
              </span>
            )}
          </div>
        </div>
      )}

      {/* Main Chart Area */}
      <div className="relative flex-1 bg-[var(--bg-main)] overflow-hidden flex">
        {/* Left Side: TradingView Chart */}
        <div className="flex-1 relative h-full flex flex-col min-w-0">
          {stock ? (
            <TradingViewChart
              key={`${stock.token || 'index'}_${interval}`}
              stock={stock}
              interval={interval}
              onCrosshairMove={handleCrosshairMove}
            />
          ) : (
            <div className="flex h-full items-center justify-center text-[var(--text-muted)]">
              Select a stock to view chart
            </div>
          )}

          {/* Standard Equity Buy/Sell Floating Buttons (Hidden for Indices) */}
          {!isIndex && stock && (
            <div className="absolute top-4 left-4 flex items-center z-10 shadow-lg pointer-events-none">
              <div
                onClick={() => {
                  setSelectedStockForOrder({
                    token: stock.token,
                    name: stock.name,
                    symbol: stock.symbol,
                    exch_seg: stock.exch_seg || stock.exchange,
                    price: liveLtp || stock.price,
                    ltp: liveLtp || stock.price
                  });
                  setShowBuyWindow(true);
                }}
                className="bg-[#089981] text-white px-3 py-1.5 rounded-l text-[11px] font-bold cursor-pointer hover:opacity-90 pointer-events-auto"
              >
                BUY @ {liveLtp || "0.00"}
              </div>
              <div className="bg-[var(--bg-secondary)] text-[var(--text-primary)] border-x border-[var(--border-primary)] px-2 py-1.5 text-[11px]">
                1
              </div>
              <div
                onClick={() => {
                  setSelectedStockForOrder({
                    token: stock.token,
                    name: stock.name,
                    symbol: stock.symbol,
                    exch_seg: stock.exch_seg || stock.exchange,
                    price: liveLtp || stock.price,
                    ltp: liveLtp || stock.price
                  });
                  setShowSellWindow(true);
                }}
                className="bg-[#f23645] text-white px-3 py-1.5 rounded-r text-[11px] font-bold cursor-pointer hover:opacity-90 pointer-events-auto"
              >
                SELL @ {liveLtp || "0.00"}
              </div>
            </div>
          )}
        </div>

        {/* Right Side: Quick Option Trading Panel (Indices only) */}
        {isIndex && stock && (
          <div className="w-80 border-l border-[var(--border-primary)] bg-[var(--bg-secondary)] p-4 flex flex-col gap-4 overflow-y-auto customscrollbar text-xs">
            <div className="flex items-center justify-between border-b border-[var(--border-primary)] pb-2">
              <span className="font-bold text-white uppercase tracking-wider flex items-center gap-1.5">
                ⚡ Option Quick-Trade
              </span>
              <span className="text-[10px] bg-[#2962ff]/20 text-[#2962ff] px-2 py-0.5 rounded font-black">
                {stock.name}
              </span>
            </div>

            {/* Spot Price Info */}
            <div className="bg-[var(--bg-main)] p-3 rounded-lg border border-[var(--border-primary)] flex justify-between items-center">
              <span className="text-[var(--text-muted)] font-semibold">Spot Index Price:</span>
              <span className={`font-mono font-black text-sm ${liveIsUp ? 'text-[#089981]' : 'text-[#f23645]'}`}>
                ₹{liveLtp?.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
              </span>
            </div>

            {/* Auto-Trader Mode Toggle */}
            <div className="bg-[var(--bg-main)] p-3 rounded-lg border border-[var(--border-primary)] flex justify-between items-center">
              <span className="text-[var(--text-primary)] font-bold flex items-center gap-1.5">
                🤖 Auto-Trader Mode
              </span>
              <button 
                onClick={handleToggleAutoTrade}
                className={`px-3 py-1 rounded text-[10px] font-black transition-colors ${autoTradeActive ? 'bg-[#089981] text-white shadow-lg shadow-[#089981]/25' : 'bg-[var(--border-primary)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'}`}
              >
                {autoTradeActive ? 'ACTIVE' : 'INACTIVE'}
              </button>
            </div>

            {/* Expiry Selector */}
            <div className="flex flex-col gap-1.5">
              <span className="text-[var(--text-muted)] font-bold">Expiry Date:</span>
              <select
                value={selectedExpiry}
                onChange={(e) => setSelectedExpiry(e.target.value)}
                className="w-full bg-[var(--bg-main)] border border-[var(--border-primary)] rounded px-3 py-2 text-[var(--text-primary)] focus:border-[#2962ff] outline-none cursor-pointer"
              >
                {expiries.map(ex => (
                  <option key={ex} value={ex}>
                    {ex}
                  </option>
                ))}
              </select>
            </div>

            {/* Option Type Selector */}
            <div className="flex flex-col gap-1.5">
              <span className="text-[var(--text-muted)] font-bold">Option Type:</span>
              <div className="grid grid-cols-2 gap-2 bg-[var(--bg-main)] p-1 rounded-lg border border-[var(--border-primary)]">
                <button
                  onClick={() => setOptionType('CE')}
                  className={`py-1.5 rounded-md font-bold text-center transition-all ${
                    optionType === 'CE'
                      ? 'bg-[#089981] text-white font-extrabold shadow-lg shadow-[#089981]/30'
                      : 'text-[var(--text-muted)] hover:text-white'
                  }`}
                >
                  CALL (CE)
                </button>
                <button
                  onClick={() => setOptionType('PE')}
                  className={`py-1.5 rounded-md font-bold text-center transition-all ${
                    optionType === 'PE'
                      ? 'bg-[#f23645] text-white font-extrabold shadow-lg shadow-[#f23645]/30'
                      : 'text-[var(--text-muted)] hover:text-white'
                  }`}
                >
                  PUT (PE)
                </button>
              </div>
            </div>

            {/* Strike Price Selector */}
            <div className="flex flex-col gap-1.5">
              <span className="text-[var(--text-muted)] font-bold">Strike Price:</span>
              <select
                value={selectedStrike}
                onChange={(e) => setSelectedStrike(e.target.value)}
                className="w-full bg-[var(--bg-main)] border border-[var(--border-primary)] rounded px-3 py-2 text-[var(--text-primary)] focus:border-[#2962ff] outline-none cursor-pointer font-mono"
              >
                {(() => {
                  const spotPriceVal = liveLtp || stock.price || 0;
                  const strikes = optionChain.map(r => r.strikePrice);
                  const atmStrike = strikes.reduce((prev, curr) => Math.abs(curr - spotPriceVal) < Math.abs(prev - spotPriceVal) ? curr : prev, null);
                  
                  return optionChain.map(row => {
                    const isATM = row.strikePrice === atmStrike;
                    const isITM = optionType === 'CE' ? (row.strikePrice < spotPriceVal) : (row.strikePrice > spotPriceVal);
                    const label = `${row.strikePrice} ${isATM ? '• (ATM)' : isITM ? '• (ITM)' : '• (OTM)'}`;
                    return (
                      <option key={row.strikePrice} value={row.strikePrice}>
                        {label}
                      </option>
                    );
                  });
                })()}
              </select>
            </div>

            {/* Active Contract details & Live LTP */}
            {selectedOptionContract ? (
              <div className="bg-[var(--bg-main)]/50 p-4 rounded-xl border border-[var(--border-primary)] flex flex-col gap-3">
                <div className="flex flex-col">
                  <span className="text-[10px] text-[var(--text-muted)] font-bold uppercase tracking-wider">Active Contract Symbol</span>
                  <span className="font-bold text-white text-xs truncate select-all mt-0.5">
                    {selectedOptionContract.symbol}
                  </span>
                </div>
                <div className="flex justify-between items-center bg-[var(--bg-main)] p-2.5 rounded-lg border border-[var(--border-primary)]/50">
                  <span className="text-[var(--text-muted)] font-semibold">Premium LTP:</span>
                  <span className={`font-mono font-black text-sm ${optionType === 'CE' ? 'text-[#089981]' : 'text-[#f23645]'}`}>
                    ₹{optionLtp ? optionLtp.toFixed(2) : '—'}
                  </span>
                </div>
                 {/* Direct Order Actions */}
                <div className="grid grid-cols-2 gap-3 mt-1.5">
                  <button
                    onClick={() => {
                      setSelectedStockForOrder({
                        token: selectedOptionContract.token,
                        name: selectedOptionContract.symbol,
                        symbol: selectedOptionContract.symbol,
                        exch_seg: selectedOptionContract.exch_seg || 'NFO',
                        lotsize: selectedOptionContract.lotsize || (stock.name === 'BANKNIFTY' ? 15 : 50),
                        price: optionLtp || 0,
                        ltp: optionLtp || 0,
                        change: 0,
                        percent: 0,
                        isUp: true
                      });
                      setShowBuyWindow(true);
                    }}
                    className="bg-[#089981] hover:bg-[#089981]/90 text-white font-black py-2.5 rounded-lg shadow-lg shadow-[#089981]/20 transition-all flex items-center justify-center gap-1 cursor-pointer"
                  >
                    🚀 BUY {optionType}
                  </button>
                  <button
                    onClick={() => {
                      setSelectedStockForOrder({
                        token: selectedOptionContract.token,
                        name: selectedOptionContract.symbol,
                        symbol: selectedOptionContract.symbol,
                        exch_seg: selectedOptionContract.exch_seg || 'NFO',
                        lotsize: selectedOptionContract.lotsize || (stock.name === 'BANKNIFTY' ? 15 : 50),
                        price: optionLtp || 0,
                        ltp: optionLtp || 0,
                        change: 0,
                        percent: 0,
                        isUp: true
                      });
                      setShowSellWindow(true);
                    }}
                    className="bg-[#f23645] hover:bg-[#f23645]/90 text-white font-black py-2.5 rounded-lg shadow-lg shadow-[#f23645]/20 transition-all flex items-center justify-center gap-1 cursor-pointer"
                  >
                    🔥 SELL {optionType}
                  </button>
                </div>
              </div>
            ) : (
              <div className="bg-[var(--bg-main)]/50 p-4 rounded-xl border border-[var(--border-primary)] text-center text-[var(--text-muted)] italic">
                {optionChainLoading ? 'Loading contracts...' : 'Select contract parameters to trade'}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Footer Info Bar */}
      {!isMobileView && (
        <div className="flex items-center justify-between p-1 bg-[var(--bg-main)] text-[var(--text-muted)] text-[10px] border-t border-[var(--border-primary)]">
          <div className="flex gap-4 px-2 items-center">
            <span className="text-[var(--text-primary)]">
              {new Date().toLocaleTimeString('en-GB', { hour12: false })} (UTC+5:30)
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

export default ChartSection;
