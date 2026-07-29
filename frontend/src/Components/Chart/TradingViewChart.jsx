import React, { useEffect, useRef, useState, useCallback } from 'react';
import { createChart, ColorType, CandlestickSeries, HistogramSeries, LineSeries, createSeriesMarkers, CrosshairMode } from 'lightweight-charts';
import { useSocket } from '../../context/SocketContext';
import axios from 'axios';
import { parseTickData } from '../../utils/stockDataParser';
import { useTheme } from '../../context/ThemeContext';

const BACKEND_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000';

// -------------------------------------------------------------------------
// Technical Indicators Helper Functions (Pure JS implementation)
// -------------------------------------------------------------------------

const calculateEMA = (data, period) => {
    if (data.length < period) return [];
    const k = 2 / (period + 1);
    const ema = [];
    
    // SMA for the initial value
    let sum = 0;
    for (let i = 0; i < period; i++) {
        sum += data[i].close;
    }
    let prevEma = sum / period;
    
    for (let i = 0; i < data.length; i++) {
        if (i < period - 1) {
            ema.push({ time: data[i].time, value: null });
        } else if (i === period - 1) {
            ema.push({ time: data[i].time, value: prevEma });
        } else {
            const nextEma = data[i].close * k + prevEma * (1 - k);
            ema.push({ time: data[i].time, value: nextEma });
            prevEma = nextEma;
        }
    }
    return ema;
};

const calculateRSI = (data, period = 14) => {
    if (data.length <= period) return [];
    const rsi = [];
    
    let avgGain = 0;
    let avgLoss = 0;
    
    // First RSI initialization
    for (let i = 1; i <= period; i++) {
        const diff = data[i].close - data[i - 1].close;
        if (diff > 0) {
            avgGain += diff;
        } else {
            avgLoss -= diff;
        }
    }
    
    avgGain /= period;
    avgLoss /= period;
    
    let rs = avgLoss === 0 ? 100 : avgGain / avgLoss;
    let firstRsi = avgLoss === 0 ? 100 : 100 - 100 / (1 + rs);
    
    for (let i = 0; i < data.length; i++) {
        if (i < period) {
            rsi.push({ time: data[i].time, value: null });
        } else if (i === period) {
            rsi.push({ time: data[i].time, value: firstRsi });
        } else {
            const diff = data[i].close - data[i - 1].close;
            const gain = diff > 0 ? diff : 0;
            const loss = diff < 0 ? -diff : 0;
            
            avgGain = (avgGain * (period - 1) + gain) / period;
            avgLoss = (avgLoss * (period - 1) + loss) / period;
            
            rs = avgLoss === 0 ? 100 : avgGain / avgLoss;
            const nextRsi = avgLoss === 0 ? 100 : 100 - 100 / (1 + rs);
            rsi.push({ time: data[i].time, value: nextRsi });
        }
    }
    return rsi;
};

const calculateVWAP = (data) => {
    const vwap = [];
    let currentDate = null;
    let cumPV = 0;
    let cumVol = 0;
    
    for (let i = 0; i < data.length; i++) {
        const d = data[i];
        const date = new Date(d.time * 1000).toDateString();
        
        if (currentDate !== date) {
            currentDate = date;
            cumPV = 0;
            cumVol = 0;
        }
        
        const high = d.high;
        const low = d.low;
        const close = d.close;
        const volume = d.volume || 1;
        
        const tp = (high + low + close) / 3;
        cumPV += tp * volume;
        cumVol += volume;
        
        const value = cumVol === 0 ? close : cumPV / cumVol;
        vwap.push({ time: d.time, value });
    }
    return vwap;
};

const calculateATR = (data, period = 14) => {
    const atr = [];
    if (data.length <= period) {
        return data.map(d => ({ time: d.time, value: 0 }));
    }

    const tr = [0];
    for (let i = 1; i < data.length; i++) {
        const h = data[i].high;
        const l = data[i].low;
        const prevClose = data[i - 1].close;
        const trueRange = Math.max(h - l, Math.abs(h - prevClose), Math.abs(l - prevClose));
        tr.push(trueRange);
    }

    let sum = 0;
    for (let i = 1; i <= period; i++) {
        sum += tr[i];
    }
    let currentAtr = sum / period;

    for (let i = 0; i < data.length; i++) {
        if (i < period) {
            atr.push({ time: data[i].time, value: 0 });
        } else if (i === period) {
            atr.push({ time: data[i].time, value: currentAtr });
        } else {
            currentAtr = (currentAtr * (period - 1) + tr[i]) / period;
            atr.push({ time: data[i].time, value: currentAtr });
        }
    }
    return atr;
};

const generateMarkers = (data, ema9, ema21, vwap, rsi) => {
    const markers = [];
    let activeSignalType = null; // 'BUY' or 'SELL'
    let lastSignalIndex = -999;
    
    for (let i = 1; i < data.length; i++) {
        const e9_curr = ema9[i]?.value;
        const e21_curr = ema21[i]?.value;
        const vw_curr = vwap[i]?.value;
        const rs_curr = rsi[i]?.value;
        const close_curr = data[i].close;
        const close_prev = data[i - 1].close;
        
        const e9_prev = ema9[i - 1]?.value;
        const e21_prev = ema21[i - 1]?.value;
        const vw_prev = vwap[i - 1]?.value;
        const rs_prev = rsi[i - 1]?.value;
        
        if (
            e9_curr === null || e21_curr === null || vw_curr === null || rs_curr === null || 
            e9_curr === undefined || e21_curr === undefined || vw_curr === undefined || rs_curr === undefined ||
            e9_prev === null || e21_prev === null || vw_prev === null || rs_prev === null ||
            e9_prev === undefined || e21_prev === undefined || vw_prev === undefined || rs_prev === undefined
        ) {
            continue;
        }
        
        // Define crossover events
        const emaBullishCross = e9_curr > e21_curr && e9_prev <= e21_prev;
        const emaBearishCross = e9_curr < e21_curr && e9_prev >= e21_prev;
        
        const vwapBullishCross = close_curr > vw_curr && close_prev <= vw_prev;
        const vwapBearishCross = close_curr < vw_curr && close_prev >= vw_prev;
        
        const rsiBullishCross = rs_curr > 50 && rs_prev <= 50;
        const rsiBearishCross = rs_curr < 50 && rs_prev >= 50;
        
        // General state checks
        const isEmaBullish = e9_curr > e21_curr;
        const isVwapBullish = close_curr > vw_curr;
        const isRsiBullish = rs_curr > 50;
        
        const isRsiNotOverbought = rs_curr < 68; // Avoid buying at the absolute peak
        const isRsiNotOversold = rs_curr > 32;   // Avoid selling at the absolute bottom
        
        // BUY Triggers
        const buyTrigger = (
            (emaBullishCross && isVwapBullish && isRsiBullish) ||
            (vwapBullishCross && isEmaBullish && isRsiBullish) ||
            (rsiBullishCross && isEmaBullish && isVwapBullish)
        ) && isRsiNotOverbought;
        
        // SELL Triggers
        const sellTrigger = (
            (emaBearishCross && !isVwapBullish && !isRsiBullish) ||
            (vwapBearishCross && !isEmaBullish && !isRsiBullish) ||
            (rsiBearishCross && !isEmaBullish && !isVwapBullish)
        ) && isRsiNotOversold;
        
        if (buyTrigger && activeSignalType !== 'BUY' && (i - lastSignalIndex >= 5)) {
            markers.push({
                time: data[i].time,
                position: 'belowBar',
                color: '#089981',
                shape: 'arrowUp',
                text: 'BUY',
                type: 'BUY'
            });
            activeSignalType = 'BUY';
            lastSignalIndex = i;
        } else if (sellTrigger && activeSignalType !== 'SELL' && (i - lastSignalIndex >= 5)) {
            markers.push({
                time: data[i].time,
                position: 'aboveBar',
                color: '#f23645',
                shape: 'arrowDown',
                text: 'SELL',
                type: 'SELL'
            });
            activeSignalType = 'SELL';
            lastSignalIndex = i;
        }
    }
    return markers;
};

const TradingViewChart = ({ stock, interval = 'ONE_MINUTE', onCrosshairMove }) => {
    const chartContainerRef = useRef(null);
    const rsiContainerRef = useRef(null);
    const chartRef = useRef(null);
    const rsiChartRef = useRef(null);
    const seriesRef = useRef(null);
    const volumeSeriesRef = useRef(null);
    const ema9SeriesRef = useRef(null);
    const ema21SeriesRef = useRef(null);
    const vwapSeriesRef = useRef(null);
    const rsiSeriesRef = useRef(null);
    const markersRef = useRef([]);
    const markersManagerRef = useRef(null);
    const slLineRef = useRef(null);
    const tpLinesRef = useRef([]);
    const activeLineSignalTimeRef = useRef(null);
    const atrRef = useRef([]);

    const { socket, isConnected } = useSocket();
    const { theme } = useTheme();
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState(null);
    const [noDataMsg, setNoDataMsg] = useState(null);
    const [hoveredSignal, setHoveredSignal] = useState(null);

    const candleDataRef = useRef([]);
    const isChartReadyRef = useRef(false);

    const getBarTime = useCallback((timestamp, intervalStr) => {
        const date = new Date(timestamp);
        const minutes = date.getMinutes();
        let intervalMinutes = 5;

        switch (intervalStr) {
            case 'ONE_MINUTE': intervalMinutes = 1; break;
            case 'FIVE_MINUTE': intervalMinutes = 5; break;
            case 'FIFTEEN_MINUTE': intervalMinutes = 15; break;
            case 'THIRTY_MINUTE': intervalMinutes = 30; break;
            case 'ONE_HOUR': intervalMinutes = 60; break;
            case 'ONE_DAY': return new Date(date.setHours(0, 0, 0, 0)).getTime() / 1000;
            default: intervalMinutes = 5;
        }

        const roundedMinutes = Math.floor(minutes / intervalMinutes) * intervalMinutes;
        date.setMinutes(roundedMinutes, 0, 0);
        return date.getTime() / 1000;
    }, []);

    useEffect(() => {
        if (!chartContainerRef.current || !rsiContainerRef.current) return;

        // Cleanup previous charts
        if (chartRef.current) {
            chartRef.current.remove();
            chartRef.current = null;
        }
        if (rsiChartRef.current) {
            rsiChartRef.current.remove();
            rsiChartRef.current = null;
        }

        const container = chartContainerRef.current;
        const rsiContainer = rsiContainerRef.current;

        let width = container.clientWidth;
        let mainHeight = container.clientHeight || 350;
        let rsiHeight = rsiContainer.clientHeight || 130;

        if (width === 0) width = container.parentElement?.clientWidth || 600;

        try {
            const isDark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);

            const chartOptions = {
                layout: {
                    background: { type: ColorType.Solid, color: isDark ? '#0b0e14' : '#f8fafc' },
                    textColor: isDark ? '#d1d4dc' : '#0f172a',
                },
                grid: {
                    vertLines: { color: isDark ? 'rgba(42, 46, 57, 0.2)' : 'rgba(226, 232, 240, 0.3)' },
                    horzLines: { color: isDark ? 'rgba(42, 46, 57, 0.2)' : 'rgba(226, 232, 240, 0.3)' },
                },
                width: width,
                height: mainHeight,
                timeScale: {
                    timeVisible: true,
                    secondsVisible: false,
                },
                crosshair: {
                    mode: CrosshairMode.Normal,
                },
            };

            const chart = createChart(container, chartOptions);

            const rsiChartOptions = {
                layout: {
                    background: { type: ColorType.Solid, color: isDark ? '#0b0e14' : '#f8fafc' },
                    textColor: isDark ? '#d1d4dc' : '#0f172a',
                },
                grid: {
                    vertLines: { color: isDark ? 'rgba(42, 46, 57, 0.15)' : 'rgba(226, 232, 240, 0.2)' },
                    horzLines: { color: isDark ? 'rgba(42, 46, 57, 0.15)' : 'rgba(226, 232, 240, 0.2)' },
                },
                width: width,
                height: rsiHeight,
                timeScale: {
                    visible: false,
                },
                crosshair: {
                    mode: CrosshairMode.Normal,
                },
            };

            const rsiChart = createChart(rsiContainer, rsiChartOptions);

            // Add main series
            const candlestickSeries = chart.addSeries(CandlestickSeries, {
                upColor: '#089981',
                downColor: '#f23645',
                borderVisible: false,
                wickUpColor: '#089981',
                wickDownColor: '#f23645',
            });

            const volumeSeries = chart.addSeries(HistogramSeries, {
                color: '#26a69a',
                priceFormat: { type: 'volume' },
                priceScaleId: 'volume',
            });

            // Add technical indicators series
            const ema9Series = chart.addSeries(LineSeries, {
                color: '#2962ff',
                lineWidth: 1.5,
                title: 'EMA 9',
                lastValueVisible: false,
                priceLineVisible: false,
            });

            const ema21Series = chart.addSeries(LineSeries, {
                color: '#ff6d00',
                lineWidth: 1.5,
                title: 'EMA 21',
                lastValueVisible: false,
                priceLineVisible: false,
            });

            const vwapSeries = chart.addSeries(LineSeries, {
                color: '#e040fb',
                lineWidth: 1.5,
                title: 'VWAP',
                lastValueVisible: false,
                priceLineVisible: false,
            });

            const rsiSeries = rsiChart.addSeries(LineSeries, {
                color: '#ffd700',
                lineWidth: 1.5,
                title: 'RSI 14',
                lastValueVisible: false,
                priceLineVisible: false,
            });

            // Set up RSI thresholds
            rsiSeries.createPriceLine({
                price: 70,
                color: 'rgba(242, 54, 69, 0.4)',
                lineWidth: 1,
                lineStyle: 1,
                axisLabelVisible: true,
                title: 'Overbought',
            });

            rsiSeries.createPriceLine({
                price: 30,
                color: 'rgba(8, 153, 129, 0.4)',
                lineWidth: 1,
                lineStyle: 1,
                axisLabelVisible: true,
                title: 'Oversold',
            });

            try {
                chart.priceScale('volume').applyOptions({
                    scaleMargins: { top: 0.8, bottom: 0 },
                });
            } catch (e) {
                console.warn("Volume scale config error", e);
            }

            // Sync scrolling
            let isSyncing = false;
            chart.timeScale().subscribeVisibleLogicalRangeChange(range => {
                if (isSyncing || !range) return;
                isSyncing = true;
                rsiChart.timeScale().setVisibleLogicalRange(range);
                isSyncing = false;
            });
            rsiChart.timeScale().subscribeVisibleLogicalRangeChange(range => {
                if (isSyncing || !range) return;
                isSyncing = true;
                chart.timeScale().setVisibleLogicalRange(range);
                isSyncing = false;
            });

            // Sync crosshair movement
            chart.subscribeCrosshairMove(param => {
                try {
                    if (param.time) {
                        rsiChart.setCrosshairPosition({ time: param.time });
                    } else {
                        rsiChart.clearCrosshairPosition();
                    }

                    // Check for BUY/SELL hover signal
                    if (param.time) {
                        const signal = markersRef.current.find(m => m.time === param.time);
                        if (signal) {
                            const candle = candleDataRef.current.find(c => c.time === param.time);
                            if (candle) {
                                const entry = candle.close;
                                
                                // Look up ATR for this candle's timestamp
                                const atrValObj = atrRef.current.find(a => a.time === param.time);
                                const atrValue = atrValObj ? atrValObj.value : (entry * 0.001); // fallback
                                
                                // Dynamic 5-phase predicted target range
                                const predictedRange = atrValue * 4.0;
                                const phasePcts = [0.20, 0.40, 0.60, 0.80, 1.00];
                                const tps = phasePcts.map((pct, idx) => {
                                    const price = signal.type === 'BUY' ? entry + (predictedRange * pct) : entry - (predictedRange * pct);
                                    return {
                                        phase: idx + 1,
                                        price: price,
                                        pct: Math.round(pct * 100),
                                        hit: false
                                    };
                                });
                                
                                // Initial SL
                                const initialSL = signal.type === 'BUY' ? entry - (atrValue * 2.0) : entry + (atrValue * 2.0);
                                let currentSL = initialSL;
                                let currentPhase = 0;
                                let tradeStatus = 'active';
                                let exitPrice = null;
                                let exitReason = 'Active';
                                
                                // Loop forward from signal index to trace trade progression
                                const hoveredIndex = candleDataRef.current.findIndex(c => c.time === param.time);
                                if (hoveredIndex !== -1) {
                                    let j = hoveredIndex + 1;
                                    while (j < candleDataRef.current.length && tradeStatus === 'active') {
                                        const high = candleDataRef.current[j].high;
                                        const low = candleDataRef.current[j].low;
                                        
                                        if (signal.type === 'BUY') {
                                            // Check phase targets hit
                                            for (let k = currentPhase; k < 5; k++) {
                                                if (high >= tps[k].price) {
                                                    tps[k].hit = true;
                                                    currentPhase = k + 1;
                                                    // Trail SL
                                                    if (currentPhase === 1) {
                                                        currentSL = entry; // Breakeven
                                                    } else {
                                                        currentSL = tps[currentPhase - 2].price - (atrValue * 0.5);
                                                    }
                                                }
                                            }
                                            // Check SL hit
                                            if (low <= currentSL) {
                                                tradeStatus = 'stopped';
                                                exitPrice = currentSL;
                                                if (currentSL === entry) {
                                                    exitReason = 'Stopped at Breakeven';
                                                } else {
                                                    exitReason = currentSL > entry ? 'Stopped in Profit' : 'Stopped in Loss';
                                                }
                                            } else if (currentPhase === 5) {
                                                tradeStatus = 'target_reached';
                                                exitPrice = tps[4].price;
                                                exitReason = 'Target 5 Reached';
                                            }
                                        } else {
                                            // SELL
                                            for (let k = currentPhase; k < 5; k++) {
                                                if (low <= tps[k].price) {
                                                    tps[k].hit = true;
                                                    currentPhase = k + 1;
                                                    // Trail SL
                                                    if (currentPhase === 1) {
                                                        currentSL = entry; // Breakeven
                                                    } else {
                                                        currentSL = tps[currentPhase - 2].price + (atrValue * 0.5);
                                                    }
                                                }
                                            }
                                            // Check SL hit
                                            if (high >= currentSL) {
                                                tradeStatus = 'stopped';
                                                exitPrice = currentSL;
                                                if (currentSL === entry) {
                                                    exitReason = 'Stopped at Breakeven';
                                                } else {
                                                    exitReason = currentSL < entry ? 'Stopped in Profit' : 'Stopped in Loss';
                                                }
                                            } else if (currentPhase === 5) {
                                                tradeStatus = 'target_reached';
                                                exitPrice = tps[4].price;
                                                exitReason = 'Target 5 Reached';
                                            }
                                        }
                                        j++;
                                    }
                                }

                                setHoveredSignal({
                                    type: signal.type,
                                    time: param.time,
                                    entry: entry,
                                    sl: currentSL,
                                    initialSL: initialSL,
                                    tps: tps,
                                    currentPhase: currentPhase,
                                    status: tradeStatus,
                                    exitPrice: exitPrice,
                                    exitReason: exitReason,
                                    x: param.point.x,
                                    y: param.point.y,
                                    atrValue: atrValue
                                });

                                // Draw SL/TP Price Lines if not already drawn for this signal
                                if (activeLineSignalTimeRef.current !== param.time && seriesRef.current) {
                                    if (slLineRef.current) {
                                        try { seriesRef.current.removePriceLine(slLineRef.current); } catch (e) {}
                                    }
                                    if (tpLinesRef.current && tpLinesRef.current.length > 0) {
                                        tpLinesRef.current.forEach(line => {
                                            try { seriesRef.current.removePriceLine(line); } catch (e) {}
                                        });
                                    }
                                    tpLinesRef.current = [];

                                    // Create Trailing SL line
                                    slLineRef.current = seriesRef.current.createPriceLine({
                                        price: currentSL,
                                        color: '#ef5350', // Red for SL
                                        lineWidth: 2.0,
                                        lineStyle: 1, // Dotted
                                        axisLabelVisible: true,
                                        title: `Trailed SL: ₹${currentSL.toFixed(2)}`,
                                    });

                                    // Create 5-Phase TP lines with distinct shades of green
                                    const colors = ['#a5d6a7', '#81c784', '#66bb6a', '#4caf50', '#2e7d32'];
                                    tps.forEach((tp, idx) => {
                                        const line = seriesRef.current.createPriceLine({
                                            price: tp.price,
                                            color: colors[idx] || '#4caf50',
                                            lineWidth: 1.0,
                                            lineStyle: tp.hit ? 0 : 2, // Solid if hit, Dashed if not
                                            axisLabelVisible: true,
                                            title: `TP${tp.phase} (${tp.pct}%): ₹${tp.price.toFixed(2)}`,
                                        });
                                        tpLinesRef.current.push(line);
                                    });

                                    activeLineSignalTimeRef.current = param.time;
                                }
                            }
                        } else {
                            setHoveredSignal(null);
                            // Remove SL/TP Price Lines when not hovering over a signal
                            if (activeLineSignalTimeRef.current !== null && seriesRef.current) {
                                if (slLineRef.current) {
                                    try { seriesRef.current.removePriceLine(slLineRef.current); } catch (e) {}
                                    slLineRef.current = null;
                                }
                                if (tpLinesRef.current && tpLinesRef.current.length > 0) {
                                    tpLinesRef.current.forEach(line => {
                                        try { seriesRef.current.removePriceLine(line); } catch (e) {}
                                    });
                                    tpLinesRef.current = [];
                                }
                                activeLineSignalTimeRef.current = null;
                            }
                        }
                    } else {
                        setHoveredSignal(null);
                        // Remove SL/TP Price Lines when crosshair leaves the chart
                        if (activeLineSignalTimeRef.current !== null && seriesRef.current) {
                            if (slLineRef.current) {
                                try { seriesRef.current.removePriceLine(slLineRef.current); } catch (e) {}
                                slLineRef.current = null;
                            }
                            if (tpLinesRef.current && tpLinesRef.current.length > 0) {
                                tpLinesRef.current.forEach(line => {
                                    try { seriesRef.current.removePriceLine(line); } catch (e) {}
                                });
                                tpLinesRef.current = [];
                            }
                            activeLineSignalTimeRef.current = null;
                        }
                    }

                    if (onCrosshairMove) {
                        if (
                            !param ||
                            param.point === undefined ||
                            !param.time ||
                            param.point.x < 0 ||
                            param.point.x > container.clientWidth ||
                            param.point.y < 0 ||
                            param.point.y > container.clientHeight
                        ) {
                            onCrosshairMove(null);
                        } else {
                            if (param.seriesData && typeof param.seriesData.get === 'function') {
                                const data = param.seriesData.get(candlestickSeries);
                                onCrosshairMove(data || null);
                            } else {
                                onCrosshairMove(null);
                            }
                        }
                    }
                } catch (err) {
                    console.error("Error in crosshair handler:", err);
                }
            });

            // Store References
            chartRef.current = chart;
            rsiChartRef.current = rsiChart;
            seriesRef.current = candlestickSeries;
            volumeSeriesRef.current = volumeSeries;
            ema9SeriesRef.current = ema9Series;
            ema21SeriesRef.current = ema21Series;
            vwapSeriesRef.current = vwapSeries;
            rsiSeriesRef.current = rsiSeries;
            isChartReadyRef.current = true;

            // Initialize markers manager in lightweight-charts v5
            markersManagerRef.current = createSeriesMarkers(candlestickSeries, []);

        } catch (initErr) {
            console.error("Chart initialization crash:", initErr);
            setError(`Chart Crash: ${initErr.message}`);
        }

        const handleResize = () => {
            if (chartRef.current && container) {
                chartRef.current.applyOptions({
                    width: container.clientWidth,
                    height: container.clientHeight
                });
            }
            if (rsiChartRef.current && rsiContainer) {
                rsiChartRef.current.applyOptions({
                    width: rsiContainer.clientWidth,
                    height: rsiContainer.clientHeight
                });
            }
        };

        window.addEventListener('resize', handleResize);

        return () => {
            window.removeEventListener('resize', handleResize);
            if (activeLineSignalTimeRef.current !== null && seriesRef.current) {
                if (slLineRef.current) {
                    try { seriesRef.current.removePriceLine(slLineRef.current); } catch (e) {}
                    slLineRef.current = null;
                }
                if (tpLinesRef.current && tpLinesRef.current.length > 0) {
                    tpLinesRef.current.forEach(line => {
                        try { seriesRef.current.removePriceLine(line); } catch (e) {}
                    });
                    tpLinesRef.current = [];
                }
                activeLineSignalTimeRef.current = null;
            }
            if (markersManagerRef.current) {
                try {
                    markersManagerRef.current.detach();
                } catch (e) {
                    console.warn("Error detaching markers manager:", e);
                }
                markersManagerRef.current = null;
            }
            if (chartRef.current) {
                try {
                    chartRef.current.unsubscribeCrosshairMove();
                    chartRef.current.remove();
                } catch (e) {
                    console.warn("Error disposing chart:", e);
                }
                chartRef.current = null;
                isChartReadyRef.current = false;
            }
            if (rsiChartRef.current) {
                try {
                    rsiChartRef.current.remove();
                } catch (e) {
                    console.warn("Error disposing RSI chart:", e);
                }
                rsiChartRef.current = null;
            }
        };
    }, [theme, onCrosshairMove]);

    // -------------------------------------------------------------------------
    // 2. Fetch Data (History)
    // -------------------------------------------------------------------------
    useEffect(() => {
        if (!stock || !stock.token) return;

        // Clear existing data, markers, and price lines on interval/stock change
        candleDataRef.current = [];
        markersRef.current = [];
        if (markersManagerRef.current) {
            markersManagerRef.current.setMarkers([]);
        }
        if (slLineRef.current && seriesRef.current) {
            try { seriesRef.current.removePriceLine(slLineRef.current); } catch (e) {}
            slLineRef.current = null;
        }
        if (tpLinesRef.current && tpLinesRef.current.length > 0 && seriesRef.current) {
            tpLinesRef.current.forEach(line => {
                try { seriesRef.current.removePriceLine(line); } catch (e) {}
            });
            tpLinesRef.current = [];
        }
        activeLineSignalTimeRef.current = null;

        const fetchData = async () => {
            setIsLoading(true);
            setError(null);

            try {
                const toDate = new Date();
                const fromDate = new Date();
                fromDate.setDate(fromDate.getDate() - 5);

                const formatDate = (date) => {
                    const year = date.getFullYear();
                    const month = String(date.getMonth() + 1).padStart(2, '0');
                    const day = String(date.getDate()).padStart(2, '0');
                    return `${year}-${month}-${day}`;
                };

                const payload = {
                    exchange: stock.exch_seg || stock.exchange || 'NSE',
                    symboltoken: stock.token,
                    interval: interval,
                    fromdate: `${formatDate(fromDate)} 09:15`,
                    todate: `${formatDate(toDate)} 15:30`
                };

                let config = {};
                try {
                    const userInfo = JSON.parse(localStorage.getItem('userInfo'));
                    if (userInfo?.token) {
                        config = { headers: { Authorization: `Bearer ${userInfo.token}` } };
                    }
                } catch (e) { console.warn("No user info found"); }

                const response = await axios.post(`${BACKEND_URL}/api/stock/candle`, payload, config);

                if (response.data && Array.isArray(response.data)) {
                    const parsedData = response.data
                        .map(d => {
                            const t = new Date(d[0]).getTime() / 1000;
                            return {
                                time: t,
                                open: Number(d[1]),
                                high: Number(d[2]),
                                low: Number(d[3]),
                                close: Number(d[4]),
                                volume: Number(d[5]) || 0
                            };
                        })
                        .filter(d => !isNaN(d.time))
                        .sort((a, b) => a.time - b.time);

                    const uniqueData = [];
                    const seen = new Set();
                    for (const item of parsedData) {
                        if (!seen.has(item.time)) {
                            seen.add(item.time);
                            uniqueData.push(item);
                        }
                    }

                    candleDataRef.current = uniqueData;

                    if (uniqueData.length === 0) {
                        setNoDataMsg("No historical chart data available for this contract. Plotting live ticks instead...");
                    } else {
                        setNoDataMsg(null);
                    }

                    if (chartRef.current && seriesRef.current && volumeSeriesRef.current) {
                        seriesRef.current.setData(uniqueData);

                        const volData = uniqueData.map(d => ({
                            time: d.time,
                            value: Number(d.volume) || 0,
                            color: d.close >= d.open ? 'rgba(8, 153, 129, 0.5)' : 'rgba(242, 54, 69, 0.5)',
                        }));
                        volumeSeriesRef.current.setData(volData);

                        // Calculate technical indicators
                        const ema9Data = calculateEMA(uniqueData, 9);
                        const ema21Data = calculateEMA(uniqueData, 21);
                        const vwapData = calculateVWAP(uniqueData);
                        const rsiData = calculateRSI(uniqueData, 14);
                        const atrData = calculateATR(uniqueData, 14);
                        atrRef.current = atrData;

                        if (ema9SeriesRef.current) ema9SeriesRef.current.setData(ema9Data.filter(d => d && d.value !== null && !isNaN(d.value)));
                        if (ema21SeriesRef.current) ema21SeriesRef.current.setData(ema21Data.filter(d => d && d.value !== null && !isNaN(d.value)));
                        if (vwapSeriesRef.current) vwapSeriesRef.current.setData(vwapData.filter(d => d && d.value !== null && !isNaN(d.value)));
                        if (rsiSeriesRef.current) rsiSeriesRef.current.setData(rsiData.filter(d => d && d.value !== null && !isNaN(d.value)));

                        // Generate buy/sell markers
                        const markers = generateMarkers(uniqueData, ema9Data, ema21Data, vwapData, rsiData);
                        markersRef.current = markers;
                        if (markersManagerRef.current) {
                            markersManagerRef.current.setMarkers(markers);
                        }

                        // Zoom in: Show the last 60 candles instead of squeezing all data
                        const totalBars = uniqueData.length;
                        if (totalBars > 60) {
                            chartRef.current.timeScale().setVisibleRange({
                                from: uniqueData[totalBars - 60].time,
                                to: uniqueData[totalBars - 1].time
                            });
                        } else {
                            chartRef.current.timeScale().fitContent();
                        }
                    }
                    setIsLoading(false);
                } else {
                    console.warn("Invalid data received");
                    setIsLoading(false);
                }
            } catch (err) {
                console.error("Fetch candles error:", err);
                setError(err.response?.data?.message || err.message || "Failed to load chart data");
                setIsLoading(false);
            }
        };

        fetchData();
    }, [stock, interval]);

    // -------------------------------------------------------------------------
    // 3. Socket / Real-time Updates
    // -------------------------------------------------------------------------
    useEffect(() => {
        if (!stock || !stock.token || !socket || !isConnected) return;

        console.log(`🔌 Subscribing to ${stock.symbol} (${stock.token}) for Chart updates`);

        socket.emit('subscribe_stocks', {
            tokens: [stock],
            mode: 1
        });

        const handleTick = (tickData) => {
            if (!isChartReadyRef.current) return;
            try {
                const parsedTick = parseTickData(tickData);
                if (parsedTick && parsedTick.token === stock.token) {
                    if (noDataMsg) setNoDataMsg(null);

                    const price = Number(parsedTick.ltp);
                    if (isNaN(price) || price <= 0) return;

                    const timestamp = parsedTick.timestamp || Date.now();
                    const barTime = getBarTime(timestamp, interval);

                    const currentData = candleDataRef.current;
                    const lastBar = currentData[currentData.length - 1];

                    let updatedBar;

                    if (lastBar && lastBar.time === barTime) {
                        const open = Number(lastBar.open) || price;
                        const high = Number(lastBar.high) || price;
                        const low = Number(lastBar.low) || price;
                        updatedBar = {
                            ...lastBar,
                            open,
                            high: Math.max(high, price),
                            low: Math.min(low, price),
                            close: price
                        };
                        currentData[currentData.length - 1] = updatedBar;
                    } else {
                        updatedBar = {
                            time: barTime,
                            open: price,
                            high: price,
                            low: price,
                            close: price,
                            volume: 0
                        };
                        currentData.push(updatedBar);
                    }

                    // Always sort and remove duplicate timestamps to prevent alignment offsets in lightweight-charts
                    currentData.sort((a, b) => a.time - b.time);
                    
                    const uniqueCurrentData = [];
                    const seenTimes = new Set();
                    for (let j = 0; j < currentData.length; j++) {
                        const item = currentData[j];
                        if (item && item.time && !isNaN(item.open) && !isNaN(item.high) && !isNaN(item.low) && !isNaN(item.close)) {
                            if (!seenTimes.has(item.time)) {
                                seenTimes.add(item.time);
                                uniqueCurrentData.push({
                                    time: item.time,
                                    open: Number(item.open),
                                    high: Number(item.high),
                                    low: Number(item.low),
                                    close: Number(item.close),
                                    volume: Number(item.volume) || 0
                                });
                            } else {
                                const existing = uniqueCurrentData[uniqueCurrentData.length - 1];
                                existing.high = Math.max(existing.high, Number(item.high) || existing.high);
                                existing.low = Math.min(existing.low, Number(item.low) || existing.low);
                                existing.close = Number(item.close) || existing.close;
                                existing.volume = (Number(existing.volume) || 0) + (Number(item.volume) || 0);
                            }
                        }
                    }
                    candleDataRef.current = uniqueCurrentData;

                    // Update all series with the unified, sorted dataset to ensure perfect synchronization
                    if (seriesRef.current) {
                        seriesRef.current.setData(uniqueCurrentData);
                    }

                    if (volumeSeriesRef.current) {
                        const volData = uniqueCurrentData.map(d => ({
                            time: d.time,
                            value: Number(d.volume) || 0,
                            color: d.close >= d.open ? 'rgba(8, 153, 129, 0.5)' : 'rgba(242, 54, 69, 0.5)',
                        }));
                        volumeSeriesRef.current.setData(volData);
                    }

                    // Recalculate indicators & markers for live updates
                    const ema9Data = calculateEMA(uniqueCurrentData, 9);
                    const ema21Data = calculateEMA(uniqueCurrentData, 21);
                    const vwapData = calculateVWAP(uniqueCurrentData);
                    const rsiData = calculateRSI(uniqueCurrentData, 14);
                    const atrData = calculateATR(uniqueCurrentData, 14);
                    atrRef.current = atrData;

                    if (ema9SeriesRef.current) ema9SeriesRef.current.setData(ema9Data.filter(d => d && d.value !== null && !isNaN(d.value)));
                    if (ema21SeriesRef.current) ema21SeriesRef.current.setData(ema21Data.filter(d => d && d.value !== null && !isNaN(d.value)));
                    if (vwapSeriesRef.current) vwapSeriesRef.current.setData(vwapData.filter(d => d && d.value !== null && !isNaN(d.value)));
                    if (rsiSeriesRef.current) rsiSeriesRef.current.setData(rsiData.filter(d => d && d.value !== null && !isNaN(d.value)));

                    const markers = generateMarkers(uniqueCurrentData, ema9Data, ema21Data, vwapData, rsiData);
                    markersRef.current = markers;
                    if (markersManagerRef.current) {
                        markersManagerRef.current.setMarkers(markers);
                    }
                }
            } catch (err) {
                console.error("Chart Tick Error:", err);
            }
        };

        socket.on('tick_data', handleTick);

        return () => {
            socket.off('tick_data', handleTick);
        };
    }, [stock, isConnected, socket, interval, getBarTime, noDataMsg]);

    return (
        <div className="w-full h-full relative flex flex-col" style={{ minHeight: '100%' }}>
            {isLoading && (
                <div className="absolute inset-0 flex flex-col items-center justify-center bg-[var(--bg-main)]/80 backdrop-blur-sm z-30 transition-all duration-500">
                    <div className="w-8 h-8 border-2 border-[var(--accent-primary)]/20 border-t-[var(--accent-primary)] rounded-full animate-spin mb-3 shadow-[0_0_15px_rgba(79,70,229,0.4)]"></div>
                    <span className="text-[var(--text-primary)] text-[10px] font-black tracking-[0.2em] uppercase opacity-60">Preparing Charts</span>
                </div>
            )}
            {error && (
                <div className="absolute inset-0 flex flex-col items-center justify-center bg-[var(--bg-main)] z-30 p-6 text-center">
                    <div className="text-[#f23645] mb-2 opacity-80 underline decoration-2 underline-offset-4">Chart Error</div>
                    <span className="text-[var(--text-muted)] text-[11px] font-bold">{error}</span>
                </div>
            )}
            {!error && !isLoading && noDataMsg && candleDataRef.current?.length === 0 && (
                <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 bg-[var(--bg-secondary)] border border-[var(--border-primary)] shadow-2xl p-4 rounded text-center z-20 w-3/4 max-w-[300px]">
                    <div className="text-[var(--text-muted)] text-xs mb-1 opacity-80 font-bold uppercase tracking-widest break-words leading-relaxed">
                        No Database History
                    </div>
                    <div className="text-[var(--text-primary)] text-[10px] mt-2 leading-relaxed opacity-70">
                        {noDataMsg}
                    </div>
                </div>
            )}
            
            {/* Main Price Chart */}
            <div ref={chartContainerRef} className="w-full flex-1 min-h-[55%]" />
            
            {/* RSI Sub-pane Chart */}
            <div ref={rsiContainerRef} className="w-full h-[140px] min-h-[120px] border-t border-[var(--border-primary)] bg-[var(--bg-main)]" />

            {/* Hover Tooltip for BUY/SELL Signals */}
            {hoveredSignal && (
                <div 
                    className="absolute bg-[var(--bg-secondary)]/95 backdrop-blur-md border border-[var(--border-primary)] p-3 rounded-lg shadow-2xl z-50 text-[11px] pointer-events-none flex flex-col gap-1.5"
                    style={{ 
                        left: `${hoveredSignal.x + 15}px`, 
                        top: `${hoveredSignal.y + 15}px`,
                        minWidth: '220px' 
                    }}
                >
                    <div className={`font-black uppercase tracking-wider text-[10px] flex items-center gap-1.5 ${hoveredSignal.type === 'BUY' ? 'text-[#089981]' : 'text-[#f23645]'}`}>
                        <span>🎯</span> {hoveredSignal.type} SIGNAL DETAILS
                    </div>
                    <div className="h-[1px] bg-[var(--border-primary)]" />
                    
                    <div className="flex justify-between">
                        <span className="text-[var(--text-muted)] font-medium">Entry Price:</span>
                        <span className="font-bold text-[var(--text-primary)]">₹{hoveredSignal.entry.toFixed(2)}</span>
                    </div>

                    <div className="flex justify-between">
                        <span className="text-[var(--text-muted)] font-medium">Status:</span>
                        <span className={`font-bold uppercase text-[9px] px-1.5 py-0.5 rounded ${
                            hoveredSignal.status === 'active' ? 'bg-[#089981]/20 text-[#089981]' :
                            hoveredSignal.exitReason.includes('Profit') || hoveredSignal.exitReason.includes('Reached') ? 'bg-[#26a69a]/20 text-[#26a69a]' :
                            hoveredSignal.exitReason.includes('Breakeven') ? 'bg-[#ff9800]/20 text-[#ff9800]' :
                            'bg-[#f23645]/20 text-[#f23645]'
                        }`}>
                            {hoveredSignal.exitReason}
                        </span>
                    </div>

                    {hoveredSignal.exitPrice && (
                        <div className="flex justify-between">
                            <span className="text-[var(--text-muted)] font-medium">Exit Price:</span>
                            <span className="font-bold text-[var(--text-primary)]">₹{hoveredSignal.exitPrice.toFixed(2)}</span>
                        </div>
                    )}

                    <div className="h-[1px] bg-[var(--border-primary)]" />

                    <div className="flex justify-between">
                        <span className="text-red-400 font-medium">Trailed SL:</span>
                        <span className="font-bold text-red-400">₹{hoveredSignal.sl.toFixed(2)}</span>
                    </div>
                    <div className="flex justify-between pl-2 text-[9px] text-red-400/80">
                        <span>Initial SL:</span>
                        <span>₹{hoveredSignal.initialSL.toFixed(2)}</span>
                    </div>

                    <div className="h-[1px] bg-[var(--border-primary)]" />
                    <div className="text-[9px] font-black uppercase text-[var(--text-muted)] tracking-wider">
                        5-Phase Targets (TP)
                    </div>

                    <div className="flex flex-col gap-0.5 pl-1">
                        {hoveredSignal.tps.map(tp => (
                            <div key={tp.phase} className="flex justify-between items-center text-[10px]">
                                <span className={tp.hit ? "text-[#089981] font-semibold" : "text-[var(--text-muted)]"}>
                                    TP{tp.phase} ({tp.pct}%):
                                </span>
                                <div className="flex items-center gap-1.5">
                                    <span className={tp.hit ? "text-[#089981] font-bold" : "text-[var(--text-primary)]"}>
                                        ₹{tp.price.toFixed(2)}
                                    </span>
                                    <span className={`text-[9px] font-black ${tp.hit ? 'text-[#089981]' : 'text-[var(--text-muted)]/40'}`}>
                                        {tp.hit ? '✓' : '○'}
                                    </span>
                                </div>
                            </div>
                        ))}
                    </div>

                    <div className="h-[1px] bg-[var(--border-primary)]" />
                    <div className="flex justify-between text-[9px] text-[var(--text-muted)]/80 italic">
                        <span>ATR Range Multiplier:</span>
                        <span>4.0x ATR ({hoveredSignal.atrValue.toFixed(1)} pts)</span>
                    </div>
                </div>
            )}
        </div>
    );
};

export default TradingViewChart;
