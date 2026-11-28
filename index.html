<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />  
  <title>Stock Finder Pro - Elite Institutional Terminal</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600;700&display=swap" rel="stylesheet">
  
  <script>
    const savedTheme = localStorage.getItem('theme');
    if (['dark','light','ocean','amoled'].includes(savedTheme)) document.documentElement.setAttribute('data-theme', savedTheme);
  </script>

  <style>
    :root {
      --bg: #030508; --panel: rgba(13, 18, 27, 0.82); --border: rgba(243, 156, 18, 0.18);
      --text: #94a3b8; --muted: #64748b; --green: #2ecc71; --red: #e74c3c; --primary: #f39c12;
      --sidebar-bg: rgba(6, 9, 15, 0.95); --ticker-bg: #030508; --th-bg: rgba(13, 18, 27, 0.95);
      --hover-bg: rgba(243, 156, 18, 0.06); --bar-bg: rgba(0, 0, 0, 0.3); --bar-track: #161a23;
      --strong-text: #ffffff; --input-bg: rgba(0, 0, 0, 0.55);
      --glass-shadow: 0 30px 60px rgba(0,0,0,0.85);
      --glass-border: 1px solid rgba(243, 156, 18, 0.18);
    }
    [data-theme="light"] {
      --bg: #f3f4f6; --card: rgba(255, 255, 255, 0.85); --border: rgba(0, 0, 0, 0.1);
      --text: #374151; --muted: #6b7280; --green: #059669; --red: #dc2626; --primary: #d97706;
      --sidebar-bg: rgba(255, 255, 255, 0.95); --ticker-bg: #ffffff; --th-bg: rgba(243, 244, 246, 0.95);
      --hover-bg: rgba(0, 0, 0, 0.04); --bar-bg: rgba(255, 255, 255, 0.6); --bar-track: #e5e7eb;
      --strong-text: #111827; --input-bg: rgba(255, 255, 255, 0.5);
      --glass-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.08);
      --glass-border: 1px solid rgba(0, 0, 0, 0.08);
    }
    [data-theme="ocean"] { --bg:#061e32;--panel:#0d2d47;--sidebar-bg:#061a2b;--ticker-bg:#061a2b;--th-bg:#0c2c45;--primary:#44c9ff;--border:#216389;--hover-bg:#123c5b;--strong-text:#edfaff;--text:#b5d5e8;--input-bg:#0a2a43;--glass-border:1px solid #216389; }
    [data-theme="amoled"] { --bg:#000;--panel:#090909;--sidebar-bg:#000;--ticker-bg:#000;--th-bg:#080808;--primary:#bfc5ce;--border:#303030;--hover-bg:#171717;--strong-text:#fff;--text:#c4c4c4;--input-bg:#0b0b0b;--glass-border:1px solid #303030; }
    [data-theme="ocean"] body {background:#061e32!important;}
    [data-theme="amoled"] body {background:#000!important;}
    [data-theme="ocean"] .sidebar,[data-theme="ocean"] .panel,[data-theme="ocean"] .toolbar,[data-theme="ocean"] .table-container {background:#0d2d47!important;border-color:#216389!important;}
    [data-theme="amoled"] .sidebar,[data-theme="amoled"] .panel,[data-theme="amoled"] .toolbar,[data-theme="amoled"] .table-container {background:#090909!important;border-color:#303030!important;}
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Plus Jakarta Sans', sans-serif; -webkit-tap-highlight-color: transparent; }
    
    body {
      background: radial-gradient(circle at 50% 0%, #161a23 0%, #080b11 50%, #030508 100%);
      color: var(--text); height: 100vh; display: flex; flex-direction: row; overflow: hidden; transition: background-color 0.3s, color 0.3s;
      position: relative;
    }
    body::before {
      content: ""; position: absolute; top: 0; left: 0; right: 0; bottom: 0;
      background-image: linear-gradient(to right, rgba(243, 156, 18, 0.035) 1px, transparent 1px),
                        linear-gradient(to bottom, rgba(243, 156, 18, 0.035) 1px, transparent 1px);
      background-size: 50px 50px; z-index: -2; pointer-events: none;
    }

    .mono, td, th, .kpi-val, .ticker-price, .ticker-change, .badge, .treemap-tile, .barchart-val { font-family: 'JetBrains Mono', monospace !important; }

    .panel, .kpi-card, .movers-panel, .toolbar, .table-container, .sidebar {
      background: var(--panel); backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px); border: var(--glass-border); box-shadow: var(--glass-shadow);
    }

    ::-webkit-scrollbar { width: 4px; height: 4px; }
    ::-webkit-scrollbar-track { background: var(--input-bg); border-radius: 4px; }
    ::-webkit-scrollbar-thumb { background: var(--muted); border-radius: 4px; opacity: 0.5; }

    /* Desktop Sidebar */
    .sidebar { width: 260px; min-width: 260px; flex-shrink: 0; display: flex; flex-direction: column; padding: 1.5rem 1rem; z-index: 1000; transition: transform 0.3s ease; background: var(--sidebar-bg); }
    .sidebar.collapsed { margin-left: -260px; opacity: 0; pointer-events: none; }
    .brand { font-weight: 800; font-size: 1.15rem; display: flex; align-items: center; gap: 10px; color: var(--primary); margin-bottom: 2rem; padding-left: 0.5rem; text-shadow: 0 0 15px rgba(243, 156, 18, 0.3); font-family: 'JetBrains Mono', monospace; }
    .dot { width: 10px; height: 10px; background: var(--green); border-radius: 50%; box-shadow: 0 0 10px var(--green); flex-shrink: 0; animation: pulseDot 2s infinite; }
    @keyframes pulseDot { 0% { transform: scale(1); opacity: 1; } 50% { transform: scale(1.3); opacity: 0.6; } 100% { transform: scale(1); opacity: 1; } }

    .sidebar-nav { display: flex; flex-direction: column; gap: 8px; }
    .nav-btn { background: transparent; border: 1px solid transparent; color: var(--muted); padding: 0.8rem 1rem; font-size: 0.85rem; font-weight: 600; border-radius: 10px; cursor: pointer; text-align: left; transition: all 0.2s ease; display: flex; align-items: center; gap: 12px; text-decoration: none; }
    .nav-btn:hover { background: var(--hover-bg); color: var(--strong-text); }
    .nav-btn.active { background: rgba(243, 156, 18, 0.12); color: var(--primary); border: 1px solid rgba(243, 156, 18, 0.3); box-shadow: 0 0 20px rgba(243, 156, 18, 0.15); }
    
    .sidebar-overlay { display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.6); z-index: 999; backdrop-filter: blur(3px); }
    .sidebar-overlay.show { display: block; }

    .universe-dropdown { width: 100%; background: var(--input-bg); color: var(--strong-text); border: var(--glass-border); padding: 0.75rem 1rem; border-radius: 10px; font-size: 0.8rem; font-weight: 600; outline: none; cursor: pointer; appearance: none; background-image: url("data:image/svg+xml;charset=UTF-8,%3csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23f39c12' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3e%3cpolyline points='6 9 12 15 18 9'%3e%3c/polyline%3e%3c/svg%3e"); background-repeat: no-repeat; background-position: right 12px center; background-size: 14px; }
    .universe-dropdown option { background-color: #080b11; color: var(--strong-text); padding: 10px; }

    .toggle-row { display: flex; justify-content: space-between; align-items: center; padding: 0.7rem 1rem; background: var(--input-bg); border: var(--glass-border); border-radius: 10px; margin-top: 8px; cursor: pointer; }
    .switch { position: relative; display: inline-block; width: 42px; height: 24px; flex-shrink: 0; }
    .switch input { opacity: 0; width: 0; height: 0; }
    .slider { position: absolute; cursor: pointer; top: 0; left: 0; right: 0; bottom: 0; background-color: var(--border); transition: .3s; border-radius: 34px; }
    .slider:before { position: absolute; content: ""; height: 16px; width: 16px; left: 3px; bottom: 3px; background-color: var(--muted); transition: .3s; border-radius: 50%; }
    input:checked + .slider { background-color: rgba(243, 156, 18, 0.2); border-color: var(--primary); }
    input:checked + .slider:before { transform: translateX(18px); background-color: var(--primary); }

    .main-wrapper { flex: 1; display: flex; flex-direction: column; height: 100vh; overflow: hidden; position: relative; width: 100%; min-width: 0; }
    main { flex: 1; overflow-y: auto; padding: 1.5rem 2rem; scroll-behavior: smooth; }

    /* --- TERMINAL TICKER SCROLLER STYLES --- */
    .market-ticker-container {
      width: 100%; height: 40px; background: rgba(3, 5, 8, 0.9) !important; border-bottom: var(--glass-border);
      display: flex; align-items: center; z-index: 40; position: relative; flex-shrink: 0; backdrop-filter: blur(12px); box-shadow: var(--glass-shadow);
    }
    .hamburger-btn, .theme-btn { background: transparent; border: none; color: var(--strong-text); cursor: pointer; padding: 0 15px; display: flex; align-items: center; justify-content: center; height: 100%; border-right: var(--glass-border); flex-shrink: 0; }
    .theme-btn { border-left: var(--glass-border); border-right: none; }
    
    .ticker-wrapper {
      flex: 1; overflow: hidden; height: 100%; display: flex; align-items: center; position: relative;
      mask-image: linear-gradient(90deg, transparent, #000 3%, #000 97%, transparent);
      -webkit-mask-image: linear-gradient(90deg, transparent, #000 3%, #000 97%, transparent);
    }
    .market-ticker-track { display: inline-flex; animation: scrollTicker 45s linear infinite; white-space: nowrap; will-change: transform; }
    .ticker-wrapper:hover .market-ticker-track { animation-play-state: paused; }
    .ticker-item { display: inline-flex; align-items: center; padding: 0 20px; border-right: 1px solid rgba(255, 255, 255, 0.05); font-size: 0.72rem; gap: 6px; }
    .ticker-symbol { color: var(--muted); font-weight: 700; text-transform: uppercase; }
    .ticker-price { color: var(--strong-text); font-family: 'JetBrains Mono', monospace; font-weight: 600; }
    .ticker-change.positive { color: var(--green); font-weight: 600; }
    .ticker-change.negative { color: var(--red); font-weight: 600; }
    @keyframes scrollTicker { 0% { transform: translateX(0); } 100% { transform: translateX(-50%); } }

    .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 1rem; margin-bottom: 1.5rem; }
    .kpi-card { border-radius: 12px; padding: 1rem; cursor: pointer; transition: all 0.2s; }
    .kpi-card:hover { border-color: var(--primary) !important; transform: translateY(-3px); box-shadow: 0 10px 25px rgba(0,0,0,0.4); }
    .kpi-title { font-size: 0.7rem; font-weight: 700; text-transform: uppercase; color: var(--muted); margin-bottom: 0.4rem; }
    .kpi-val { font-size: 1.6rem; font-weight: 700; color: var(--strong-text); }

    .movers-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1.5rem; margin-bottom: 1.5rem; }
    .movers-panel { border-radius: 12px; padding: 1rem; display: flex; flex-direction: column; height: 320px; }
    .movers-title { font-size: 0.8rem; font-weight: 700; margin-bottom: 0.8rem; display: flex; justify-content: space-between; align-items: center; text-transform: uppercase; border-bottom: var(--glass-border); padding-bottom: 8px; }
    .movers-list-scroll { flex: 1; overflow-y: auto; padding-right: 4px; }
    .movers-row { display: flex; justify-content: space-between; align-items: center; padding: 0.5rem 0.4rem; border-bottom: var(--glass-border); font-size: 0.8rem; transition: background 0.2s; }
    .movers-row:hover { background: var(--hover-bg); border-radius: 6px; }

    .panel { border-radius: 12px; padding: 1.5rem; }
    .toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 1rem; margin-bottom: 1.5rem; border-radius: 12px; padding: 1rem; }
    .filter-wrapper { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; flex: 1; }
    .filter-btn { padding: 0.5rem 1rem; font-size: 0.75rem; font-weight: 600; border-radius: 8px; background: var(--input-bg); color: var(--text); border: var(--glass-border); cursor: pointer; white-space: nowrap; transition: all 0.2s; }
    .filter-btn:hover { border-color: var(--primary); color: var(--strong-text); }
    .filter-btn.active { background: rgba(243, 156, 18, 0.15); color: var(--primary); border-color: var(--primary); font-weight: 700; box-shadow: 0 0 12px rgba(243, 156, 18, 0.2); }
    
    .search-box { background: var(--input-bg); border: var(--glass-border); color: var(--strong-text); padding: 0.6rem 0.8rem; border-radius: 8px; font-size: 0.8rem; outline: none; width: 100%; transition: border-color 0.2s; }
    .search-box:focus { border-color: var(--primary); box-shadow: 0 0 10px rgba(243, 156, 18, 0.15); }

    .table-container { border-radius: 12px; overflow: auto; max-height: calc(100vh - 450px); min-height: 400px; }
    table { width: 100%; border-collapse: collapse; text-align: left; font-size: 0.85rem; white-space: nowrap; }
    th { padding: 1rem; color: var(--muted); font-weight: 600; text-transform: uppercase; font-size: 0.7rem; border-bottom: var(--glass-border); background: var(--th-bg); position: sticky; top: 0; z-index: 10; cursor: pointer; }
    th:hover { color: var(--primary); }
    td { padding: 0.9rem 1rem; border-bottom: var(--glass-border); transition: background 0.2s; }
    tr:hover td { background: var(--hover-bg); }
    .stock-link { color: var(--strong-text); text-decoration: none; font-weight: 700; cursor: pointer; }
    .stock-link:hover { color: var(--primary); }

    .watchlist-btn { background: transparent; border: none; cursor: pointer; font-size: 1.1rem; margin-right: 6px; transition: transform 0.2s; }
    .watchlist-btn:hover { transform: scale(1.2); }
    .watchlist-btn.starred { color: #f39c12; text-shadow: 0 0 8px rgba(243, 156, 18, 0.6); }

    .badge { display: inline-block; padding: 0.2rem 0.6rem; border-radius: 99px; font-size: 0.65rem; font-weight: 700; text-transform: uppercase; }
    .badge-green { background: rgba(0, 230, 118, 0.15); color: var(--green); border: 1px solid rgba(0, 230, 118, 0.3); }
    .badge-red { background: rgba(255, 23, 68, 0.15); color: var(--red); border: 1px solid rgba(255, 23, 68, 0.3); }
    .badge-blue { background: rgba(56, 189, 248, 0.15); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.3); }
    .badge-yellow { background: rgba(251, 191, 36, 0.15); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.3); }
    .badge-demand { background: rgba(0, 230, 118, 0.15); color: var(--green); border: 1px solid var(--green); }
    .badge-supply { background: rgba(255, 23, 68, 0.15); color: var(--red); border: 1px solid var(--red); }
    .badge-gold { background: rgba(243, 156, 18, 0.15); color: var(--primary); border: 1px solid var(--primary); }
    .badge-muted { background: rgba(255, 255, 255, 0.05); color: var(--muted); border: var(--glass-border); }
    .val-up { color: var(--green); font-weight: 600; }
    .val-down { color: var(--red); font-weight: 600; }

    /* --- INNOVATIVE INSTITUTIONAL SCANNER RADAR LOADING ANIMATION --- */
    .scanner-loading-wrapper {
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 4rem 1rem;
      gap: 16px;
      text-align: center;
    }
    .radar-container {
      width: 60px;
      height: 60px;
      border: 2px solid rgba(243, 156, 18, 0.2);
      border-radius: 50%;
      position: relative;
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 0 20px rgba(243, 156, 18, 0.15);
    }
    .radar-beam {
      width: 100%;
      height: 100%;
      border-radius: 50%;
      position: absolute;
      background: conic-gradient(from 0deg at 50% 50%, rgba(243, 156, 18, 0.4) 0deg, transparent 60deg, transparent 360deg);
      animation: spinRadar 1.8s linear infinite;
    }
    .radar-core {
      width: 14px;
      height: 14px;
      background: var(--primary);
      border-radius: 50%;
      box-shadow: 0 0 12px var(--primary);
      animation: pulseCore 1.2s ease-in-out infinite alternate;
    }
    @keyframes spinRadar {
      0% { transform: rotate(0deg); }
      100% { transform: rotate(360deg); }
    }
    @keyframes pulseCore {
      0% { transform: scale(0.8); opacity: 0.6; }
      100% { transform: scale(1.2); opacity: 1; }
    }
    .scanner-loading-title {
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.9rem;
      font-weight: 700;
      color: var(--primary);
      letter-spacing: 0.5px;
      text-shadow: 0 0 10px rgba(243, 156, 18, 0.3);
    }
    .scanner-loading-sub {
      font-size: 0.75rem;
      color: var(--muted);
      font-family: 'JetBrains Mono', monospace;
    }

    /* Mobile Bottom Navigation Bar */
    .bottom-nav { display: none; background: var(--sidebar-bg); border-top: var(--glass-border); padding: 0.5rem 1rem; justify-content: space-around; z-index: 100; flex-shrink: 0; backdrop-filter: blur(16px); }
    .bnav-btn { background: transparent; border: none; color: var(--muted); display: flex; flex-direction: column; align-items: center; font-size: 0.65rem; font-weight: 700; cursor: pointer; flex: 1; text-transform: uppercase; }
    .bnav-btn.active { color: var(--primary); }
    .bnav-btn .icon { font-size: 1.2rem; }

    .sector-side-by-side { display: grid; grid-template-columns: 1.3fr 1fr; gap: 1.5rem; align-items: start; }
    @media(max-width: 1200px) { .sector-side-by-side { grid-template-columns: 1fr; } }
    .sec-section-title { font-size: 0.95rem; font-weight: 700; color: var(--strong-text); text-transform: uppercase; display: flex; align-items: center; gap: 8px; }

    .sector-treemap-grid { display: flex; flex-wrap: wrap; gap: 6px; width: 100%; }
    .treemap-tile { border-radius: 8px; padding: 12px 8px; display: flex; flex-direction: column; justify-content: space-between; align-items: center; text-align: center; cursor: pointer; transition: transform 0.15s ease; border: 1px solid rgba(255,255,255,0.12); text-decoration: none; min-height: 95px; box-shadow: 0 2px 6px rgba(0,0,0,0.2); }
    .treemap-tile:hover { transform: scale(1.02); filter: brightness(1.15); z-index: 10; border-color: #fff; }
    .tile-logo { width: 26px; height: 26px; border-radius: 50%; background: #ffffff; padding: 2px; object-fit: contain; margin-bottom: 4px; box-shadow: 0 2px 5px rgba(0,0,0,0.4); }
    .tile-logo-badge { width: 26px; height: 26px; border-radius: 50%; background: rgba(0, 0, 0, 0.35); border: 1px solid rgba(255, 255, 255, 0.25); color: #ffffff; font-size: 0.58rem; font-weight: 800; display: flex; align-items: center; justify-content: center; margin-bottom: 4px; font-family: 'JetBrains Mono', monospace; }
    .tile-logo-shell {position:relative;display:flex;align-items:center;justify-content:center;width:36px;height:36px;margin-bottom:5px;flex-shrink:0}
    .tile-logo-shell .tile-logo-badge {width:32px;height:32px;margin:0}
    .tile-logo-shell .tile-logo {position:absolute;inset:0;width:36px;height:36px;border-radius:9px;background:#fff;padding:4px;margin:0;opacity:0;transition:opacity .18s ease}
    .tile-logo-shell .tile-logo.tile-logo-ready {opacity:1}
    @media(max-width:600px){.tile-logo-shell{width:30px;height:30px}.tile-logo-shell .tile-logo{width:30px;height:30px}}
    .tile-name { font-weight: 800; font-size: 0.78rem; color: #ffffff; letter-spacing: 0.3px; text-transform: uppercase; text-shadow: 0 1px 2px rgba(0,0,0,0.6); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; width: 100%; }
    .tile-change { font-size: 0.72rem; font-weight: 700; color: #ffffff; margin-top: 2px; }

    .ranking-list-col { display: flex; flex-direction: column; gap: 6px; width: 100%; }
    .barchart-row { display: flex; align-items: center; font-size: 0.78rem; border-radius: 8px; padding: 8px 12px; width: 100%; background: var(--input-bg); border: var(--glass-border); transition: all 0.2s ease; cursor: pointer; }
    .barchart-row:hover { background: var(--hover-bg); border-color: var(--primary); transform: translateX(4px); }
    .barchart-row.selected { background: rgba(243, 156, 18, 0.15); border: 1px solid var(--primary); box-shadow: 0 0 10px rgba(243, 156, 18, 0.2); }
    .barchart-label { width: 130px; min-width: 130px; flex-shrink: 0; text-align: left; padding-right: 8px; font-weight: 600; color: var(--strong-text); font-size: 0.75rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    
    .barchart-track { flex: 1; height: 16px; position: relative; display: flex; align-items: center; margin-right: 8px; }
    .barchart-bar-wrapper { flex: 1; height: 10px; position: relative; background: rgba(255,255,255,0.03); border-radius: 2px; overflow: hidden; }
    .barchart-center { position: absolute; left: 50%; top: 0; bottom: 0; width: 1px; background: var(--border); z-index: 1; }
    .barchart-bar { position: absolute; height: 10px; top: 0; border-radius: 2px; z-index: 2; }
    .barchart-bar.pos { left: 50%; background-color: var(--green); }
    .barchart-bar.neg { right: 50%; background-color: var(--red); }
    .barchart-val { width: 55px; min-width: 55px; text-align: right; font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; font-weight: 700; color: var(--strong-text); flex-shrink: 0; }

    @media(max-width: 1024px) {
      body { height: 100vh; overflow: hidden; width: 100%; position: relative; display: flex; flex-direction: row; }
      .sidebar { position: fixed; left: 0; top: 0; height: 100vh; transform: translateX(-100%); z-index: 1000; width: 260px; min-width: 260px; transition: transform 0.3s ease; }
      .sidebar.open { transform: translateX(0); }
      .bottom-nav { display: flex; position: fixed; bottom: 0; left: 0; right: 0; z-index: 100; }
      .main-wrapper { height: 100vh; display: flex; flex-direction: column; padding-bottom: 60px; width: 100%; }
      main { padding: 0.8rem; overflow-y: auto; flex: 1; }
      .kpi-grid { grid-template-columns: repeat(2, 1fr); gap: 0.6rem; }
      .movers-grid { grid-template-columns: 1fr; gap: 0.6rem; }
    }

/* StockFinder Pro — Obsidian Gold balanced motion */
:root { --panel:rgba(13,18,27,.88); --gold-glow:rgba(243,156,18,.18); }
body { background:radial-gradient(ellipse at 85% 8%,rgba(171,105,16,.10),transparent 42%),radial-gradient(ellipse at 15% 85%,rgba(115,76,20,.055),transparent 48%),#05080d; }
body::before { background-image:linear-gradient(to right,rgba(243,156,18,.025) 1px,transparent 1px),linear-gradient(to bottom,rgba(243,156,18,.025) 1px,transparent 1px);background-size:48px 48px;animation:sf-grid-drift 32s linear infinite; }
@keyframes sf-grid-drift { to {background-position:48px 48px;} }
body::after {content:"";position:fixed;inset:0;pointer-events:none;z-index:0;background:radial-gradient(420px circle at var(--sf-mouse-x,50%) var(--sf-mouse-y,40%),rgba(243,156,18,.075),transparent 75%);opacity:.8;transition:opacity .3s;}
.sidebar,.main-wrapper {position:relative;z-index:1;}
.panel,.toolbar,.kpi-card,.movers-panel,.table-container {transition:border-color .25s ease,box-shadow .25s ease,transform .25s ease;}
.panel:hover,.toolbar:hover {border-color:rgba(243,156,18,.27);}
.kpi-card:hover {box-shadow:0 10px 30px rgba(0,0,0,.32),0 0 18px rgba(243,156,18,.08);}
.sf-view-enter {animation:sf-view-in .32s cubic-bezier(.2,.7,.2,1) both;}
@keyframes sf-view-in {from {opacity:.25;transform:translateY(7px)}to{opacity:1;transform:translateY(0)}}
.sf-skeleton {position:relative;overflow:hidden;background:linear-gradient(90deg,rgba(110,120,135,.10) 0%,rgba(243,156,18,.13) 48%,rgba(110,120,135,.10) 100%);background-size:220% 100%;animation:sf-shimmer 1.45s ease-in-out infinite;border-radius:5px;}
@keyframes sf-shimmer {from{background-position:200% 0}to{background-position:-200% 0}}
.sf-loading {display:flex;flex-direction:column;align-items:center;justify-content:center;gap:16px;padding:40px 14px;min-height:220px;text-align:center;}
.sf-loader-heading {font-size:.85rem;font-weight:700;color:var(--strong-text);letter-spacing:.02em;}
.sf-loader-caption {font-size:.72rem;color:var(--muted);margin-top:5px;}
.sf-line-track {width:min(260px,80%);height:2px;background:rgba(243,156,18,.13);border-radius:8px;position:relative;overflow:hidden;}
.sf-line-track::after {content:"";position:absolute;inset:0 auto 0 0;width:35%;border-radius:8px;background:linear-gradient(90deg,transparent,#e6a13a,#ffe1a2,#e6a13a,transparent);box-shadow:0 0 8px rgba(243,156,18,.38);animation:sf-line-slide 1.6s ease-in-out infinite;}
@keyframes sf-line-slide {from{transform:translateX(-110%)}to{transform:translateX(300%)}}
.sf-zone-mark {display:flex;gap:5px;align-items:flex-end;height:34px;}
.sf-zone-mark i {display:block;width:5px;height:var(--h);border-radius:2px;background:var(--c);opacity:.65;animation:sf-candle-wave 1.2s ease-in-out infinite;animation-delay:var(--d);}
@keyframes sf-candle-wave {50%{opacity:1;transform:translateY(-4px)} }
.sf-sector-loader {display:grid;grid-template-columns:repeat(5,22px);gap:5px;justify-content:center;}
.sf-sector-loader i {height:18px;border-radius:3px;background:rgba(243,156,18,.15);animation:sf-tile 1.5s ease-in-out infinite;animation-delay:calc(var(--i)*.10s);}
@keyframes sf-tile {50%{background:rgba(243,156,18,.55);transform:scale(.94)}}
.sf-table-skeleton {padding:12px 16px;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;}
.sf-table-skeleton .sf-skeleton {height:12px;}
@media(max-width:700px){body::after{display:none}.sf-table-skeleton{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.sf-loading{min-height:180px;padding:26px 8px}.sf-sector-loader{grid-template-columns:repeat(5,18px)}}
@media(prefers-reduced-motion:reduce){body::before,.sf-view-enter,.sf-skeleton,.sf-line-track::after,.sf-zone-mark i,.sf-sector-loader i{animation:none!important} .panel,.toolbar,.kpi-card{transition:none!important}}
[data-theme="light"] body {background:#f3f4f6;}
[data-theme="light"] body::after {opacity:.35;}

  .sf-tab-transition{position:absolute;inset:0;z-index:30;display:flex;align-items:center;justify-content:center;background:var(--bg,#090d14);background:color-mix(in srgb,var(--bg,#090d14) 96%,transparent);animation:sf-tab-reveal .8s ease forwards;pointer-events:none;}
#view-sec,#view-watchlist{position:relative;min-height:220px;}
@keyframes sf-tab-reveal{0%,65%{opacity:1}100%{opacity:0}}

/* === StockFinder Pro: unified Trading Terminal theme (landing/login palette) === */
:root:is(:not([data-theme]),[data-theme="dark"]){
 --bg:#070d12;--panel:#101b23;--border:#26343e;--text:#c3d0d8;
 --muted:#93a5b1;--green:#20cf83;--red:#ff5a65;--primary:#f6aa2a;
 --sidebar-bg:#081017;--ticker-bg:#081017;--th-bg:#14232c;
 --hover-bg:rgba(246,170,42,.065);--bar-bg:#101b23;--bar-track:#26343e;
 --strong-text:#eef4f7;--input-bg:#0a141b;
 --glass-shadow:0 12px 36px rgba(0,0,0,.25);
 --glass-border:1px solid #26343e;
}
:root:is(:not([data-theme]),[data-theme="dark"]) body{
 background:radial-gradient(ellipse at 85% 5%,rgba(19,54,46,.52),transparent 43%),#070d12;
}
:root:is(:not([data-theme]),[data-theme="dark"]) body::before{
 background-image:linear-gradient(to right,rgba(71,110,115,.035) 1px,transparent 1px),linear-gradient(to bottom,rgba(71,110,115,.035) 1px,transparent 1px);
 background-size:52px 52px;animation:none;
}
:root:is(:not([data-theme]),[data-theme="dark"]) body::after{
 background:radial-gradient(460px circle at var(--sf-mouse-x,50%) var(--sf-mouse-y,40%),rgba(32,207,131,.043),transparent 75%);
}
:root:is(:not([data-theme]),[data-theme="dark"]) .sidebar{background:#081017;border-right:1px solid #26343e;box-shadow:none;}
:root:is(:not([data-theme]),[data-theme="dark"]) .brand{color:#eef4f7;font-family:'Plus Jakarta Sans',sans-serif;letter-spacing:-.65px;text-shadow:none;}
:root:is(:not([data-theme]),[data-theme="dark"]) .brand .dot{background:#20cf83;box-shadow:0 0 0 4px rgba(32,207,131,.09);}
:root:is(:not([data-theme]),[data-theme="dark"]) .panel,
:root:is(:not([data-theme]),[data-theme="dark"]) .kpi-card,
:root:is(:not([data-theme]),[data-theme="dark"]) .movers-panel,
:root:is(:not([data-theme]),[data-theme="dark"]) .toolbar,
:root:is(:not([data-theme]),[data-theme="dark"]) .table-container{
 background:linear-gradient(145deg,#14212a,#0c151c);border:1px solid #26343e;
 box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none;
}
:root:is(:not([data-theme]),[data-theme="dark"]) .panel:hover,
:root:is(:not([data-theme]),[data-theme="dark"]) .toolbar:hover{border-color:#40515c;}
:root:is(:not([data-theme]),[data-theme="dark"]) .kpi-card:hover{border-color:#a06b21!important;box-shadow:0 12px 28px #0005;}
:root:is(:not([data-theme]),[data-theme="dark"]) .nav-btn.active{
 background:rgba(246,170,42,.11);color:#ffc45c;border:1px solid #8c642b;
 box-shadow:inset 3px 0 0 #f6aa2a;
}
:root:is(:not([data-theme]),[data-theme="dark"]) .filter-btn.active{
 background:#463417;color:#ffbf53;border:1px solid #9a681b;box-shadow:none;
}
:root:is(:not([data-theme]),[data-theme="dark"]) .filter-btn:hover,
:root:is(:not([data-theme]),[data-theme="dark"]) .search-box:focus{box-shadow:none;border-color:#b88131;}
:root:is(:not([data-theme]),[data-theme="dark"]) .ticker-item{border-right:1px solid #26343e;}
:root:is(:not([data-theme]),[data-theme="dark"]) .sf-line-track{background:#3d321f;}
:root:is(:not([data-theme]),[data-theme="dark"]) .sf-line-track::after{background:linear-gradient(90deg,transparent,#f6aa2a,#ffdc8a,transparent);box-shadow:none;}
:root:is(:not([data-theme]),[data-theme="dark"]) .sf-skeleton{background:linear-gradient(90deg,#182630,#30404b,#182630);background-size:220% 100%;}
:root:is(:not([data-theme]),[data-theme="dark"]) .sf-tab-transition{background:#070d12;}
:root:is(:not([data-theme]),[data-theme="dark"]) input,
:root:is(:not([data-theme]),[data-theme="dark"]) select{accent-color:#f6aa2a;}
@media(max-width:700px){:root:is(:not([data-theme]),[data-theme="dark"]) .sidebar{background:#081017;}}



    /* Premium, low-saturation heatmap: keep market direction readable without solid neon fills. */
    .sector-treemap-grid .treemap-tile {
      position:relative; overflow:hidden; min-height:102px; gap:5px;
      border:1px solid var(--border); border-radius:10px;
      box-shadow:inset 0 1px 0 rgba(255,255,255,.035),0 4px 12px rgba(0,0,0,.12);
      transition:transform .18s ease,border-color .18s ease,box-shadow .18s ease;
    }
    .sector-treemap-grid .treemap-tile.heatmap-positive {
      background:linear-gradient(155deg,#16372f 0%,#10251f 60%,#0e1d1b 100%);
      border-color:rgba(48,183,135,.30);
    }
    .sector-treemap-grid .treemap-tile.heatmap-negative {
      background:linear-gradient(155deg,#40252e 0%,#2b1c25 60%,#1e1920 100%);
      border-color:rgba(219,107,121,.30);
    }
    .sector-treemap-grid .treemap-tile::before {
      content:"";position:absolute;inset:0 auto 0 0;width:3px;
      background:var(--heat-accent);opacity:.9;
    }
    .sector-treemap-grid .heatmap-positive {--heat-accent:#36c79a;}
    .sector-treemap-grid .heatmap-negative {--heat-accent:#f17c8a;}
    .sector-treemap-grid .treemap-tile .tile-name {color:#edf5f4;text-shadow:none;}
    .sector-treemap-grid .treemap-tile .tile-change {color:var(--heat-accent);font-weight:800;}
    .sector-treemap-grid .treemap-tile:hover {
      transform:translateY(-3px);filter:none;border-color:var(--heat-accent);
      box-shadow:0 9px 24px rgba(0,0,0,.30),0 0 0 1px var(--heat-accent);
    }
    [data-theme="light"] .sector-treemap-grid .heatmap-positive {background:linear-gradient(145deg,#e8f7ef,#d9f0e6);border-color:#a5d8c0;--heat-accent:#087e57;}
    [data-theme="light"] .sector-treemap-grid .heatmap-negative {background:linear-gradient(145deg,#fff0f1,#f9e0e4);border-color:#e9b4bc;--heat-accent:#b7354b;}
    [data-theme="light"] .sector-treemap-grid .treemap-tile .tile-name {color:#18262b;}
    @media(prefers-reduced-motion:reduce){.sector-treemap-grid .treemap-tile{transition:none}.sector-treemap-grid .treemap-tile:hover{transform:none}}


    /* Dynamic strongest bullish/bearish movers: animated travelling neon border. */
    .sector-treemap-grid .treemap-tile.heatmap-momentum {
      isolation:isolate; overflow:hidden; border:2px solid var(--heat-accent);
      box-shadow:0 0 13px var(--heat-glow),0 0 26px var(--heat-glow),inset 0 0 13px var(--heat-glow);
    }
    .sector-treemap-grid .heatmap-momentum.heatmap-positive {--heat-accent:#3fffc0;--heat-glow:rgba(22,235,146,.24);}
    .sector-treemap-grid .heatmap-momentum.heatmap-negative {--heat-accent:#ff627b;--heat-glow:rgba(255,48,86,.25);}
    .sector-treemap-grid .treemap-tile.heatmap-momentum::before {
      content:"";position:absolute;inset:-70%;width:auto;height:auto;
      background:conic-gradient(from 0deg,transparent 0deg,transparent 230deg,var(--heat-accent) 286deg,#ffffff 307deg,var(--heat-accent) 327deg,transparent 355deg);
      opacity:.85;animation:sfp-momentum-border-spin 3s linear infinite;z-index:0;
    }
    .sector-treemap-grid .treemap-tile.heatmap-momentum::after {
      content:"";position:absolute;inset:2px;border-radius:7px;
      background:linear-gradient(155deg,var(--momentum-bg1),var(--momentum-bg2));z-index:0;pointer-events:none;
    }
    .sector-treemap-grid .heatmap-momentum.heatmap-positive {--momentum-bg1:#075c42;--momentum-bg2:#10362d;}
    .sector-treemap-grid .heatmap-momentum.heatmap-negative {--momentum-bg1:#842436;--momentum-bg2:#451e2b;}
    .sector-treemap-grid .treemap-tile.heatmap-momentum > * {position:relative;z-index:1;}
    .sector-treemap-grid .treemap-tile.heatmap-momentum:hover {box-shadow:0 0 19px var(--heat-glow),0 0 35px var(--heat-glow);}
    @keyframes sfp-momentum-border-spin {to{transform:rotate(360deg)}}
    @media(prefers-reduced-motion:reduce){.sector-treemap-grid .treemap-tile.heatmap-momentum::before{animation:none}}

/* About Sector Heatmap */
.sfp-heatmap-info-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.85rem}
.sfp-heatmap-info-item{padding:1rem;border:1px solid var(--border);border-radius:10px;background:rgba(255,255,255,.018)}
.sfp-heatmap-info-item strong{display:block;color:var(--strong-text);font-size:.8rem;margin-bottom:.4rem}
.sfp-heatmap-info-item p{color:var(--muted);font-size:.76rem;line-height:1.65;margin:0}
@media(max-width:780px){.sfp-heatmap-info-grid{grid-template-columns:1fr}}

/* Light theme repair: full variable parity and high-contrast controls */
:root[data-theme="light"] {
  color-scheme:light;
  --bg:#f4f7fb;--panel:#ffffff;--card:#ffffff;--border:#dbe3ec;
  --text:#334155;--muted:#64748b;--green:#07835b;--red:#c52d43;
  --primary:#a7640a;--sidebar-bg:#ffffff;--ticker-bg:#ffffff;
  --th-bg:#eef3f8;--hover-bg:#edf4fb;--bar-bg:#f1f5f9;
  --bar-track:#e2e8f0;--strong-text:#142235;--input-bg:#ffffff;
  --glass-shadow:0 5px 20px rgba(29,50,78,.065);
  --glass-border:1px solid #dbe3ec;
}
:root[data-theme="light"] body {background:#f4f7fb;color:var(--text)}
:root[data-theme="light"] body::before {background-image:linear-gradient(to right,rgba(100,116,139,.035) 1px,transparent 1px),linear-gradient(to bottom,rgba(100,116,139,.035) 1px,transparent 1px)}
:root[data-theme="light"] body::after {opacity:.08}
:root[data-theme="light"] .sidebar {background:#fff;border-right:1px solid #dbe3ec;box-shadow:2px 0 16px rgba(25,45,70,.04)}
:root[data-theme="light"] .brand {color:#142235;text-shadow:none}
:root[data-theme="light"] .panel,
:root[data-theme="light"] .kpi-card,
:root[data-theme="light"] .movers-panel,
:root[data-theme="light"] .toolbar,
:root[data-theme="light"] .table-container {background:#fff;border:1px solid #dbe3ec;box-shadow:0 4px 16px rgba(25,45,70,.05)}
:root[data-theme="light"] .market-ticker-container {background:#fff!important;border-bottom:1px solid #dbe3ec;box-shadow:none}
:root[data-theme="light"] .ticker-item {border-right:1px solid #e2e8f0}
:root[data-theme="light"] .hamburger-btn,
:root[data-theme="light"] .theme-btn {color:#1e293b;border-color:#dbe3ec}
:root[data-theme="light"] .nav-btn.active,
:root[data-theme="light"] .filter-btn.active {background:#fff4e2;border-color:#e8c38d;color:#92590b;box-shadow:none}
:root[data-theme="light"] .nav-btn:hover,
:root[data-theme="light"] .filter-btn:hover {background:#f1f5f9}
:root[data-theme="light"] .universe-dropdown,
:root[data-theme="light"] .search-box,
:root[data-theme="light"] .filter-btn,
:root[data-theme="light"] input,
:root[data-theme="light"] select {background-color:#fff;color:#142235;border-color:#cbd5e1}
:root[data-theme="light"] .universe-dropdown option {background:#fff;color:#142235}
:root[data-theme="light"] .bottom-nav {background:#fff;border-top:1px solid #dbe3ec}
:root[data-theme="light"] .barchart-bar-wrapper {background:#edf2f7}
:root[data-theme="light"] .badge-muted {background:#f1f5f9}
:root[data-theme="light"] .sf-tab-transition {background:#f4f7fb}
:root[data-theme="light"] .sf-skeleton {background:linear-gradient(90deg,#e5ebf2,#f8fafc,#e5ebf2);background-size:220% 100%}
:root[data-theme="light"] .sf-line-track {background:#f3e4cc}
:root[data-theme="light"] .sector-treemap-grid .treemap-tile.heatmap-momentum.heatmap-positive {--momentum-bg1:#d8f3e7;--momentum-bg2:#ecfaf3;--heat-accent:#07835b;--heat-glow:rgba(7,131,91,.18)}
:root[data-theme="light"] .sector-treemap-grid .treemap-tile.heatmap-momentum.heatmap-negative {--momentum-bg1:#ffe1e5;--momentum-bg2:#fff1f3;--heat-accent:#c52d43;--heat-glow:rgba(197,45,67,.18)}
:root[data-theme="light"] .sector-treemap-grid .treemap-tile.heatmap-momentum .tile-name {color:#142235}
:root[data-theme="light"] .sector-treemap-grid .treemap-tile.heatmap-momentum .tile-change {color:var(--heat-accent)}


    /* Compact view: applied to the whole terminal, not only table wrappers. */
    body.sfp-compact main {padding:.85rem 1.1rem}
    body.sfp-compact .toolbar {padding:.6rem .75rem;margin-bottom:.75rem;gap:.5rem}
    body.sfp-compact .panel {padding:.9rem}
    body.sfp-compact .kpi-grid {gap:.55rem;margin-bottom:.8rem}
    body.sfp-compact .kpi-card {padding:.65rem .8rem}
    body.sfp-compact .kpi-val {font-size:1.3rem}
    body.sfp-compact .movers-grid {gap:.7rem;margin-bottom:.8rem}
    body.sfp-compact .movers-panel {height:245px;padding:.7rem}
    body.sfp-compact .movers-row {padding:.25rem .35rem;font-size:.73rem}
    body.sfp-compact .table-container {min-height:260px;max-height:calc(100vh - 300px)}
    body.sfp-compact table {font-size:.74rem}
    body.sfp-compact th {padding:.52rem .65rem;font-size:.65rem}
    body.sfp-compact td {padding:.42rem .65rem}
    body.sfp-compact .filter-btn {padding:.35rem .6rem;font-size:.69rem}
    body.sfp-compact .search-box {padding:.42rem .6rem}
    body.sfp-compact .sector-side-by-side {gap:.8rem}
    body.sfp-compact .sector-treemap-grid {gap:4px}
    body.sfp-compact .treemap-tile {min-height:72px;padding:7px 5px;border-radius:6px}
    body.sfp-compact .tile-logo-shell {width:25px;height:25px;margin-bottom:2px}
    body.sfp-compact .tile-logo-shell .tile-logo {width:25px;height:25px}
    body.sfp-compact .tile-logo-shell .tile-logo-badge {width:23px;height:23px;font-size:.48rem}
    body.sfp-compact .tile-name {font-size:.67rem}
    body.sfp-compact .tile-change {font-size:.7rem}
    body.sfp-compact .sfp-heatmap-info-item {padding:.65rem}
    @media(max-width:700px){body.sfp-compact main{padding:.65rem}body.sfp-compact .panel{padding:.7rem}}


/* StockFinder Pro: mobile and tablet responsive polish */
@media (max-width:1024px) {
  html,body {width:100%;max-width:100%;overscroll-behavior-x:none}
  .main-wrapper {min-width:0!important;max-width:100vw;height:100dvh!important;padding-bottom:calc(58px + env(safe-area-inset-bottom,0px))!important}
  .sidebar {position:fixed!important;z-index:1100!important;height:100dvh!important;max-height:100dvh;overflow-y:auto;transform:translateX(-105%);margin-left:0!important;opacity:1!important;pointer-events:auto!important}
  .sidebar.open {transform:translateX(0)!important}
  .sidebar-overlay.show {z-index:1050!important}
  .bottom-nav {z-index:900!important;padding-bottom:env(safe-area-inset-bottom,0px);min-height:58px}
  .main-wrapper main {min-width:0;min-height:0;overflow-x:hidden;overflow-y:auto;-webkit-overflow-scrolling:touch}
  .table-container {max-width:100%;overflow-x:auto!important;-webkit-overflow-scrolling:touch;min-height:0;max-height:min(65dvh,650px)}
  .table-container table {min-width:680px}
  .panel,.toolbar,.movers-panel,.kpi-card {min-width:0;max-width:100%}
  .sector-side-by-side {grid-template-columns:minmax(0,1fr)!important}
  .sector-treemap-grid {min-width:0}
  .sector-treemap-grid .treemap-tile {min-width:0;flex-basis:calc(33.333% - 6px)!important;box-sizing:border-box}
  .bottom-nav .bnav-btn {min-width:0;flex:1;touch-action:manipulation}
}
@media (max-width:600px) {
  .main-wrapper main {padding:10px!important}
  .panel {padding:12px!important;margin-bottom:12px!important}
  .toolbar {padding:10px!important;gap:8px!important}
  .kpi-grid {grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:8px!important}
  .movers-grid {grid-template-columns:minmax(0,1fr)!important}
  .market-ticker-container {height:44px;min-height:44px}
  .hamburger-btn,.theme-btn {min-width:44px;padding:0 11px}
  .ticker-item {padding:0 12px;font-size:11px}
  .sector-treemap-grid {gap:7px!important}
  .sector-treemap-grid .treemap-tile {flex:1 1 calc(50% - 7px)!important;min-height:105px;padding:10px 5px!important}
  .sector-treemap-grid .treemap-tile .tile-name {font-size:11px;max-width:100%}
  .sector-treemap-grid .treemap-tile .tile-change {font-size:12px}
  .barchart-label {width:95px;min-width:95px;font-size:11px}
  .barchart-val {width:48px;min-width:48px;font-size:11px}
  .bottom-nav {padding-left:3px;padding-right:3px}
  .bottom-nav .bnav-btn {padding:6px 2px;font-size:10px}
  .bottom-nav .bnav-btn .icon {font-size:18px}
  #rr-calculator-modal .panel {width:min(440px,calc(100vw - 24px))!important;max-height:85dvh;overflow-y:auto}
  input,select,textarea {max-width:100%;box-sizing:border-box}
}
@media (max-width:360px) {
  .sector-treemap-grid .treemap-tile {padding:8px 3px!important}
  .sector-treemap-grid .treemap-tile .tile-name {font-size:10px}
}


/* StockFinder Pro unified redesign / terminal polish */
:root:is(:not([data-theme]),[data-theme="dark"]){--bg:#070d12;--panel:#101b23;--border:#30414c;--primary:#f6aa2a;--green:#20cf83;--red:#ff5a65;--strong-text:#eef4f7;--muted:#93a5b1;--sidebar-bg:#081017}
:root:is(:not([data-theme]),[data-theme="dark"]) .market-ticker-container{background:#081017!important;border-bottom:1px solid #30414c;box-shadow:none}
:root:is(:not([data-theme]),[data-theme="dark"]) .panel,:root:is(:not([data-theme]),[data-theme="dark"]) .toolbar,:root:is(:not([data-theme]),[data-theme="dark"]) .kpi-card,:root:is(:not([data-theme]),[data-theme="dark"]) .movers-panel,:root:is(:not([data-theme]),[data-theme="dark"]) .table-container{background:linear-gradient(145deg,#14232c,#0c151c);border-color:#30414c;border-radius:13px}
:root:is(:not([data-theme]),[data-theme="dark"]) .sidebar{border-right:1px solid #30414c}.brand{letter-spacing:-.6px}.nav-btn{border-radius:9px}.kpi-card{position:relative;overflow:hidden}.kpi-card:before{content:'';position:absolute;inset:0 0 auto;height:2px;background:linear-gradient(90deg,transparent,#f6aa2a55,transparent)}.panel h3{letter-spacing:-.25px}button,input,select{font-family:inherit}.filter-btn{min-height:34px}.filter-btn:focus-visible,.nav-btn:focus-visible,.hamburger-btn:focus-visible{outline:2px solid var(--primary);outline-offset:2px}
@media(max-width:1024px){.sidebar.collapsed{margin-left:0;opacity:1;pointer-events:auto}.sidebar.open{transform:translateX(0)}.bottom-nav{padding-bottom:max(8px,env(safe-area-inset-bottom));min-height:58px}.main-wrapper{padding-bottom:calc(60px + env(safe-area-inset-bottom))}}
@media(max-width:600px){main{padding:10px!important}.panel{padding:13px!important}.toolbar{padding:10px!important}.kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.kpi-val{font-size:1.25rem}.sector-side-by-side{grid-template-columns:minmax(0,1fr)}.sector-treemap-grid{gap:5px}.sector-treemap-grid .treemap-tile{min-width:0;min-height:84px;padding:8px 5px}.tile-name{font-size:.64rem}.barchart-label{min-width:88px;width:88px;font-size:.66rem}.barchart-val{width:47px;min-width:47px}.table-container{max-width:100%;overflow-x:auto;-webkit-overflow-scrolling:touch}.table-container table{min-width:740px}.movers-panel{height:280px}.filter-wrapper{flex-wrap:nowrap;overflow-x:auto;max-width:100%;padding-bottom:3px}.filter-btn{flex-shrink:0}.search-wrapper{width:100%}.search-box{width:100%}#smart-orb-container{grid-template-columns:1fr!important}}

/* Ensure theme-specific overrides beat legacy dark terminal rules. */
:root[data-theme="ocean"] .market-ticker-container{background:#071b2b!important;border-color:#245571!important}
:root[data-theme="amoled"] .market-ticker-container{background:#000!important;border-color:#2d2d2d!important}
/* Account actions stay together at bottom of left sidebar, immediately above clock. */
.sfp-account-nav{display:flex;flex-direction:column;gap:6px;margin-top:20px;padding-top:14px;border-top:1px solid var(--border)}
.sfp-account-nav .nav-btn{display:flex;align-items:center;text-decoration:none;width:100%;box-sizing:border-box;padding:12px 14px;color:var(--strong-text)}
.sfp-account-nav .sfp-logout{border:1px dashed rgba(246,170,42,.5);color:var(--primary)}
:root[data-theme="ocean"]{--bg:#071c2b;--panel:#0c2b41;--border:#245571;--primary:#40caff;--green:#25e0b1;--strong-text:#effaff;--muted:#a2bfd1;--sidebar-bg:#071b2b}
:root[data-theme="amoled"]{--bg:#000;--panel:#080808;--border:#2d2d2d;--primary:#bfc5ce;--green:#20cf83;--strong-text:#f5f5f5;--muted:#a5a5a5;--sidebar-bg:#000}
:root[data-theme="amoled"] .panel,:root[data-theme="amoled"] .toolbar,:root[data-theme="amoled"] .kpi-card,:root[data-theme="amoled"] .movers-panel,:root[data-theme="amoled"] .table-container{background:#080808!important}
:root[data-theme="ocean"] .panel,:root[data-theme="ocean"] .toolbar,:root[data-theme="ocean"] .kpi-card,:root[data-theme="ocean"] .movers-panel,:root[data-theme="ocean"] .table-container{background:#0c2b41!important}

/* v15: landing-consistent sidebar identity + readable responsive terminal */
.sfp-sidebar-brand{display:flex!important;align-items:center!important;gap:10px!important;margin-bottom:24px!important;padding:9px 7px!important;text-decoration:none!important;white-space:nowrap;min-width:0;text-shadow:none!important;letter-spacing:-.5px!important}
.sfp-brand-mark{display:grid;place-items:center;flex:0 0 38px;width:38px;height:38px;border:1px solid #c98b2d;border-radius:12px;background:linear-gradient(145deg,#1c2b2c,#0b151c);color:#ffac28;font-size:33px;line-height:1;box-shadow:0 0 17px #ffac2820}
.sfp-brand-name{display:block;min-width:0;color:var(--strong-text);font-family:'Plus Jakarta Sans',sans-serif;font-size:17px;font-weight:800;letter-spacing:-.65px;line-height:1.1}
.sfp-brand-name>span{color:#ffac28}.sfp-brand-name small{display:block;margin-top:5px;font-size:7.5px;font-weight:700;letter-spacing:.6px;color:var(--muted)}
.sfp-sidebar-brand .dot{margin-left:auto!important;flex:0 0 7px!important;width:7px!important;height:7px!important}
@media(max-width:1024px){
  .sidebar{width:min(310px,88vw)!important;min-width:0!important;padding:20px 16px!important}
  .sidebar .nav-btn{min-height:47px;font-size:14px!important;display:flex;align-items:center}
  .sidebar .universe-dropdown{min-height:46px;font-size:14px!important;width:100%}
  .sidebar .toggle-row{min-height:48px}
  .bottom-nav{min-height:66px!important}
  .bottom-nav .bnav-btn{min-height:54px;font-size:11px!important;line-height:1.25;gap:4px}
  .bottom-nav .bnav-btn .icon{font-size:21px!important}
}
@media(max-width:600px){
  html{-webkit-text-size-adjust:100%;text-size-adjust:100%}
  body{font-size:14px!important}
  .main-wrapper main{padding:13px!important;padding-bottom:22px!important}
  .panel{padding:15px!important;border-radius:13px!important;margin-bottom:14px!important}
  .panel h3{font-size:15px!important;line-height:1.4}
  .panel p,.toolbar label,.toolbar span{font-size:12px;line-height:1.45}
  .toolbar{padding:12px!important;gap:10px!important;flex-wrap:wrap!important}
  .toolbar select,.toolbar input,.toolbar button,.filter-btn,.search-box,.universe-dropdown{font-size:14px!important;min-height:42px!important}
  .search-wrapper{min-width:0;width:100%!important}
  .search-box{width:100%!important}
  .filter-wrapper{max-width:100%;overflow-x:auto;scrollbar-width:thin;-webkit-overflow-scrolling:touch;gap:7px!important}
  .filter-btn{flex:0 0 auto;padding:9px 12px!important;white-space:nowrap}
  .kpi-grid{gap:10px!important}
  .kpi-card{padding:13px!important;min-height:95px}
  .kpi-val{font-size:21px!important;line-height:1.3}
  .kpi-label{font-size:11px!important;line-height:1.4}
  .table-container{overflow-x:auto!important;max-width:100%!important;-webkit-overflow-scrolling:touch;touch-action:pan-x pan-y}
  .table-container table{min-width:750px!important;font-size:12px!important}
  .table-container th,.table-container td{padding:12px 10px!important;white-space:nowrap}
  .sector-treemap-grid .treemap-tile{min-height:118px!important;padding:12px 7px!important}
  .sector-treemap-grid .treemap-tile .tile-name{font-size:12px!important;line-height:1.3}
  .sector-treemap-grid .treemap-tile .tile-change{font-size:14px!important}
  .market-ticker-container{height:50px!important;min-height:50px!important}
  .hamburger-btn,.theme-btn{min-width:48px!important}
  .ticker-item{font-size:12px!important}
  input,select,textarea{font-size:16px!important}
}
@media(max-width:380px){
  .main-wrapper main{padding:10px!important}
  .panel{padding:12px!important}
  .bottom-nav .bnav-btn{font-size:10px!important}
  .sfp-brand-name{font-size:16px}
}

/* StockFinder Pro mobile-first layout refresh — presentation only */
@media (max-width: 700px) {
  html, body { width:100%; max-width:100%; overflow-x:hidden; }
  body { height:100dvh!important; font-size:13px!important; }
  .main-wrapper { width:100%!important; height:100dvh!important; padding-bottom:calc(62px + env(safe-area-inset-bottom,0px))!important; }
  .main-wrapper main, body.sfp-compact .main-wrapper main { padding:10px 10px 22px!important; overflow-x:hidden!important; }
  .market-ticker-container { height:44px!important; min-height:44px!important; }
  .hamburger-btn,.theme-btn { min-width:44px!important; padding:0 11px!important; }
  .bottom-nav { min-height:60px!important; padding:5px 4px max(5px,env(safe-area-inset-bottom,0px))!important; gap:2px; }
  .bottom-nav .bnav-btn { min-width:0; font-size:9px!important; gap:3px; line-height:1.15; padding:5px 1px!important; }
  .bottom-nav .bnav-btn .icon { font-size:19px!important; }
  .panel,body.sfp-compact .panel { padding:12px!important; margin-bottom:10px!important; border-radius:12px!important; }
  .panel h3 { font-size:14px!important; line-height:1.35; }
  .panel p { line-height:1.5; }
  #view-scr > .panel:first-child { display:grid!important; grid-template-columns:minmax(0,1fr)!important; gap:9px!important; }
  #view-scr > .panel:first-child > div { min-width:0; max-width:100%!important; }
  #view-scr > .panel:first-child > div:last-child { width:100%; justify-content:space-between!important; gap:12px!important; }
  #view-scr > .panel:first-child > div:last-child > div:first-child { text-align:left!important; }
  #view-scr > .panel:first-child > div:last-child > div:last-child { width:90px!important; flex:0 0 90px; }
  #smart-orb-container { grid-template-columns:minmax(0,1fr)!important; gap:8px!important; }
  #view-scr > .panel:nth-child(2) > div:first-child { gap:8px; }
  #smart-orb-refresh-btn { min-width:74px; }
  .kpi-grid { grid-template-columns:repeat(2,minmax(0,1fr))!important; gap:8px!important; margin-bottom:10px!important; }
  .kpi-card,body.sfp-compact .kpi-card { min-width:0; min-height:76px!important; padding:12px!important; border-radius:11px; }
  .kpi-title { font-size:10px!important; line-height:1.3; overflow-wrap:anywhere; }
  .kpi-val,body.sfp-compact .kpi-val { font-size:22px!important; }
  .movers-grid { grid-template-columns:minmax(0,1fr)!important; gap:9px!important; margin-bottom:10px!important; }
  .movers-panel,body.sfp-compact .movers-panel { height:auto!important; min-height:0; max-height:225px; padding:12px!important; }
  .movers-list-scroll { max-height:165px; }
  .movers-row { font-size:12px!important; gap:8px; }
  .toolbar,body.sfp-compact .toolbar { display:flex!important; flex-direction:column; align-items:stretch!important; padding:10px!important; gap:10px!important; margin-bottom:10px!important; }
  .filter-wrapper { flex:0 0 auto!important; width:100%; max-width:100%!important; display:flex!important; flex-wrap:nowrap!important; overflow-x:auto!important; gap:6px!important; padding:1px 1px 5px!important; scrollbar-width:thin; }
  .filter-btn,body.sfp-compact .filter-btn { flex:0 0 auto; min-height:36px!important; padding:8px 11px!important; font-size:11px!important; }
  .search-wrapper { width:100%!important; min-width:0!important; }
  .search-box,body.sfp-compact .search-box { width:100%!important; min-width:0; min-height:42px!important; font-size:16px!important; padding:9px 12px!important; }
  .table-container,body.sfp-compact .table-container { width:100%; max-width:100%!important; min-height:0!important; max-height:58dvh!important; overflow:auto!important; border-radius:10px!important; }
  .table-container table,body.sfp-compact .table-container table { min-width:710px!important; font-size:12px!important; }
  .table-container th,.table-container td,body.sfp-compact .table-container th,body.sfp-compact .table-container td { padding:10px 9px!important; }
  #view-scr #table-wrapper th:nth-child(2),#view-scr #table-wrapper td:nth-child(2) { position:sticky;left:0;z-index:3;background:var(--th-bg);box-shadow:1px 0 0 var(--border); }
  #view-scr #table-wrapper th:nth-child(2) { z-index:12; }
  #view-zones > .panel > div:first-child { display:flex!important; flex-direction:column; align-items:stretch!important; gap:12px!important; }
  #view-zones > .panel > div:first-child > div { min-width:0; width:100%; }
  #view-zones > .panel > div:first-child > div:last-child { display:grid!important; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px!important; }
  #view-zones > .panel > div:first-child > div:last-child > select { width:100%!important; min-width:0!important; min-height:42px; font-size:12px!important; padding:8px!important; }
  #zones-cmp-distance { grid-column:1/-1; }
  #zones-search { grid-column:1/-1; width:100%!important; font-size:16px!important; }
  #tf-buttons-wrapper { grid-column:1/-1; }
  .sector-side-by-side { display:grid!important; grid-template-columns:minmax(0,1fr)!important; gap:10px!important; }
  .sector-treemap-grid { gap:6px!important; }
  .sector-treemap-grid .treemap-tile,body.sfp-compact .sector-treemap-grid .treemap-tile { flex:1 1 calc(50% - 6px)!important; min-width:0!important; min-height:90px!important; padding:9px 5px!important; }
  .sector-treemap-grid .treemap-tile .tile-name { font-size:10px!important; }
  .sector-treemap-grid .treemap-tile .tile-change { font-size:12px!important; }
  .barchart-label { width:85px!important; min-width:85px!important; }
  .barchart-row { padding:8px!important; }
  .sfp-heatmap-info-grid { grid-template-columns:1fr!important; }
  #rr-calculator-modal .panel { width:calc(100vw - 20px)!important; max-width:460px; max-height:85dvh!important; overflow-y:auto; }
  input,select,textarea { max-width:100%; }
}
@media(max-width:370px) {
  .main-wrapper main { padding:8px!important; }
  .panel { padding:10px!important; }
  .bottom-nav .bnav-btn { font-size:8px!important; }
}


/* Pullback back-navigation: keeps the user inside the terminal. */
.sfp-pullback-heading{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;margin-bottom:12px}
.sfp-pullback-back{display:inline-flex;align-items:center;justify-content:center;white-space:nowrap;border-color:var(--primary);color:var(--primary);min-height:38px}
.sfp-pullback-back:hover{background:var(--hover-bg)}
@media(max-width:600px){.sfp-pullback-heading{gap:10px}.sfp-pullback-back{min-height:42px}}
/* Pullback scanner: visible, correctly spaced timeframe/filter arrows */
#view-pullback .toolbar label {display:inline-flex;align-items:center;gap:9px;flex-wrap:nowrap;color:var(--strong-text);font-size:.78rem;font-weight:650;min-width:0}
#view-pullback .toolbar select.universe-dropdown {
  appearance:none;-webkit-appearance:none;-moz-appearance:none;
  width:auto!important;min-width:142px;max-width:100%;min-height:42px;
  padding:10px 38px 10px 13px!important;
  background-color:var(--input-bg);
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23f6aa2a' stroke-width='2.5' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E")!important;
  background-position:right 12px center!important;background-size:16px 16px!important;
  background-repeat:no-repeat!important;
  border:1px solid var(--border);border-radius:9px;color:var(--strong-text);
  line-height:1.25;cursor:pointer;
}
#view-pullback .toolbar select.universe-dropdown:focus-visible {outline:2px solid var(--primary);outline-offset:2px}
#view-pullback .toolbar select.universe-dropdown option {background:#101b23;color:#eef4f7}
:root[data-theme="light"] #view-pullback .toolbar select.universe-dropdown option {background:#fff;color:#142235}
:root[data-theme="ocean"] #view-pullback .toolbar select.universe-dropdown option {background:#0c2b41;color:#effaff}
:root[data-theme="amoled"] #view-pullback .toolbar select.universe-dropdown option {background:#080808;color:#fff}
@media(max-width:600px){
 #view-pullback .toolbar {align-items:stretch!important}
 #view-pullback .toolbar label {width:100%;justify-content:space-between}
 #view-pullback .toolbar select.universe-dropdown {width:min(210px,65%)!important;min-width:0}
}


/* Match the landing-page brand identity in the terminal sidebar. */
.sfp-sidebar-brand{gap:0!important;padding-left:7px!important;padding-right:0!important;align-items:flex-start!important;font-family:Inter,'Segoe UI',Arial,sans-serif!important;text-shadow:none!important}
.sfp-sidebar-brand .sfp-brand-mark{display:inline!important;flex:0 0 auto!important;width:auto!important;height:auto!important;border:0!important;border-radius:0!important;background:none!important;box-shadow:none!important;color:var(--primary)!important;font-size:23px!important;font-weight:850!important;line-height:1.1!important;margin-right:6px!important}
.sfp-sidebar-brand .sfp-brand-name{font-family:Inter,'Segoe UI',Arial,sans-serif!important;font-size:19px!important;font-weight:850!important;letter-spacing:-.7px!important;line-height:1.15!important;color:var(--strong-text)!important}
.sfp-sidebar-brand .sfp-brand-name em{font-style:normal!important;color:var(--primary)!important}
.sfp-sidebar-brand .sfp-brand-name small{display:block!important;margin:5px 0 0!important;font-size:7.3px!important;font-weight:700!important;letter-spacing:.8px!important;white-space:nowrap!important;color:var(--muted)!important}
.sfp-sidebar-brand #api-status{margin:7px 0 0 auto!important;flex:0 0 7px!important}

/* Stock news badge and modal */
.sfp-chart-link{display:inline-block;margin-left:5px;margin-right:3px;color:var(--muted);font-size:13px;font-weight:800;text-decoration:none;vertical-align:middle}
.sfp-chart-link:hover{color:var(--primary)}
.sfp-news-badge{display:inline-flex;align-items:center;margin-left:7px;padding:3px 7px;border:1px solid var(--primary);border-radius:6px;background:rgba(246,170,42,.12);color:var(--primary);font-size:10px;font-weight:800;cursor:pointer;vertical-align:middle}
.sfp-news-badge:hover{background:rgba(246,170,42,.24)}
.sfp-news-new{animation:sfp-news-flash 1.1s ease-in-out infinite;border-color:var(--green);color:var(--green)}
@keyframes sfp-news-flash{50%{box-shadow:0 0 12px var(--green)}}
.sfp-news-overlay{position:fixed;inset:0;background:rgba(0,0,0,.72);z-index:5000;display:none;align-items:center;justify-content:center;padding:15px}
.sfp-news-dialog{width:min(650px,100%);max-height:85dvh;overflow:auto;background:var(--panel);color:var(--strong-text);border:1px solid var(--border);border-radius:16px;padding:22px;box-shadow:0 25px 80px #0008}
.sfp-news-item{display:block;padding:14px 4px;border-bottom:1px solid var(--border);text-decoration:none;color:var(--strong-text);line-height:1.5;font-size:14px}
.sfp-news-item:hover{color:var(--primary)}
.sfp-news-meta{display:block;color:var(--muted);font-size:11px;margin-top:5px}

/* Market pulse strip */
.sfp-market-pulse{display:flex;align-items:center;gap:8px;padding:8px 12px;overflow-x:auto;flex-shrink:0;background:var(--sidebar-bg);border-bottom:1px solid var(--border);scrollbar-width:thin}
.sfp-pulse-item{display:flex;align-items:center;gap:9px;white-space:nowrap;flex-shrink:0;border:1px solid var(--border);border-radius:8px;padding:7px 10px;color:var(--strong-text);text-decoration:none;background:var(--panel);font-size:12px}
.sfp-pulse-item:hover{border-color:var(--primary)}
.sfp-pulse-symbol{font-weight:800}.sfp-pulse-price{font-family:'JetBrains Mono',monospace;font-weight:700}
.sfp-pulse-positive{color:var(--green)}.sfp-pulse-negative{color:var(--red)}
.sfp-pulse-alert{border-color:var(--red);animation:sfp-pulse-flash 1.5s ease-in-out infinite}
@keyframes sfp-pulse-flash{50%{box-shadow:0 0 12px rgba(255,90,101,.35)}}
.sfp-pulse-time{font-size:10px;color:var(--muted);flex-shrink:0}
@media(max-width:600px){.sfp-market-pulse{padding:6px 8px}.sfp-pulse-item{padding:6px 8px;font-size:11px}}

/* Market Pulse alignment v2: clean, consistent, full-width row below sector ticker */
.sfp-market-pulse{width:100%;min-width:0;display:grid;grid-template-columns:repeat(4,minmax(0,1fr)) auto;align-items:stretch;gap:10px;padding:9px 16px;background:var(--sidebar-bg);border-bottom:1px solid var(--border);overflow:visible}
.sfp-market-pulse .sfp-pulse-item{min-width:0;min-height:48px;display:flex;justify-content:center;align-items:center;flex-wrap:wrap;column-gap:10px;row-gap:2px;padding:9px 12px;text-align:center;white-space:normal;border-radius:9px;font-size:12px}
.sfp-market-pulse .sfp-pulse-symbol{font-size:11px;letter-spacing:.025em;white-space:nowrap}
.sfp-market-pulse .sfp-pulse-price{white-space:nowrap;font-size:12px}
.sfp-market-pulse .sfp-pulse-time{display:flex;align-items:center;justify-content:flex-end;text-align:right;max-width:160px;line-height:1.4}
@media(max-width:1250px){.sfp-market-pulse{grid-template-columns:repeat(4,minmax(0,1fr))}.sfp-market-pulse .sfp-pulse-time{grid-column:1/-1;justify-content:center;max-width:none}}
@media(max-width:760px){.sfp-market-pulse{display:flex;align-items:center;gap:8px;padding:8px 10px;overflow-x:auto;scrollbar-width:thin}.sfp-market-pulse .sfp-pulse-item{min-width:180px;min-height:43px;flex-shrink:0;padding:7px 10px}.sfp-market-pulse .sfp-pulse-time{min-width:115px;flex-shrink:0;text-align:left;justify-content:flex-start}}
.sfp-pulse-chart-icon{flex-shrink:0;color:var(--primary);opacity:.92;vertical-align:middle;transition:transform .2s ease}
.sfp-pulse-item:hover .sfp-pulse-chart-icon{transform:translateY(-2px);opacity:1}

/* STOCKFINDER PRO V3 — separate workspaces, no stacked dashboard */
.sfp-main-tabs{display:flex;align-items:center;gap:6px;padding:9px 16px;overflow-x:auto;flex-shrink:0;background:#0b121e;border-bottom:1px solid rgba(233,182,91,.15);scrollbar-width:thin;white-space:nowrap}
.sfp-main-tab{flex-shrink:0;display:inline-flex;align-items:center;gap:7px;padding:10px 15px;background:transparent;color:#a3b1c3;border:1px solid transparent;border-radius:10px;font-weight:700;font-size:12px;cursor:pointer;transition:background .2s,border-color .2s,color .2s,transform .2s}
.sfp-main-tab:hover{color:#f4d29b;background:rgba(233,182,91,.07);transform:translateY(-1px)}
.sfp-main-tab.is-active{color:#f1c77d;background:rgba(233,182,91,.12);border-color:rgba(233,182,91,.33);box-shadow:inset 0 -2px rgba(233,182,91,.6)}
#view-scr{display:block!important}
#view-scr[style*="display: none"],#view-scr[style*="display:none"]{display:none!important}
#view-scr .sfp-workspace[hidden]{display:none!important}
#view-scr .sfp-workspace:not([hidden]){display:flex!important;flex-direction:column;gap:16px;min-width:0;animation:sfp-pane-in .28s ease both}
#view-scr .sfp-workspace > *{margin-top:0!important;margin-bottom:0!important;min-width:0}
.sfp-page-head{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:5px 0 3px;border-bottom:1px solid rgba(233,182,91,.12);padding-bottom:15px}
.sfp-page-kicker{font:700 10px 'JetBrains Mono',monospace;letter-spacing:1.6px;color:#d9ad65}
.sfp-page-head h2{color:var(--strong-text);font-size:clamp(20px,2vw,27px);letter-spacing:-.7px;margin:5px 0}
.sfp-page-head p{font-size:12px;color:var(--muted);line-height:1.5}
.sfp-live-pill{display:flex;align-items:center;gap:7px;color:var(--muted);font-size:11px;border:1px solid var(--border);padding:9px 11px;border-radius:100px;white-space:nowrap}
.sfp-live-pill i{width:7px;height:7px;border-radius:50%;background:#e9b65b;box-shadow:0 0 8px #e9b65b66}
#sfp-pane-overview .sfp-intelligence{width:100%}
#sfp-pane-overview .kpi-grid{width:100%}
#sfp-pane-stocks .toolbar{width:100%}
#sfp-pane-stocks #table-wrapper{width:100%;min-height:calc(100vh - 355px)!important;max-height:calc(100vh - 355px)!important}
#sfp-pane-movers .movers-grid{width:100%;grid-template-columns:repeat(2,minmax(0,1fr))!important}
#sfp-pane-movers .movers-panel{max-height:calc(100vh - 330px)!important;min-height:300px!important}
#sfp-pane-movers .movers-list-scroll{max-height:none!important}
@keyframes sfp-pane-in{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
@media(max-width:760px){.sfp-main-tabs{padding:8px 10px;gap:4px}.sfp-main-tab{padding:9px 11px;font-size:11px}.sfp-page-head{align-items:flex-start}.sfp-page-head p{max-width:270px}#sfp-pane-movers .movers-grid{grid-template-columns:1fr!important}#sfp-pane-stocks #table-wrapper{min-height:55vh!important;max-height:60vh!important}}
@media(prefers-reduced-motion:reduce){#view-scr .sfp-workspace:not([hidden]){animation:none!important}.sfp-main-tab{transition:none!important}}


/* StockFinder Pro — Institutional Market Movers */
#sfp-pane-movers .sfpm-board{border:1px solid #26354a;border-radius:16px;background:linear-gradient(160deg,#111c2b,#0b131e);overflow:hidden;min-height:460px;box-shadow:0 16px 45px #0002}
#sfp-pane-movers .sfpm-toolbar{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;padding:16px 18px;border-bottom:1px solid #253448}
#sfp-pane-movers .sfpm-tabs{display:flex;gap:6px;flex-wrap:wrap}
#sfp-pane-movers .sfpm-tab{border:1px solid #29394c;border-radius:9px;padding:10px 14px;background:#142234;color:#aebfd2;cursor:pointer;font-weight:650;font-size:12px;transition:background .2s,border-color .2s,color .2s}
#sfp-pane-movers .sfpm-tab.is-active{background:#342a19;color:#f4c676;border-color:#9b7534}
#sfp-pane-movers .sfpm-tab span{opacity:.72;margin-left:4px}
#sfp-pane-movers .sfpm-actions{display:flex;align-items:center;gap:12px;color:#8197ad;font-size:11px}
#sfp-pane-movers #sfpm-search{min-width:170px;background:#0b1420;color:#f1f5f9;border:1px solid #2b3b50;border-radius:8px;padding:10px 12px;outline:none}
#sfp-pane-movers #sfpm-search:focus{border-color:#d9a64c}
#sfp-pane-movers .sfpm-table-wrap{overflow:auto;max-height:calc(100vh - 330px);min-height:320px}
#sfp-pane-movers .sfpm-table{width:100%;min-width:680px;border-collapse:collapse;table-layout:fixed}
#sfp-pane-movers .sfpm-table th{position:sticky;top:0;z-index:2;background:#111d2b;color:#8298b0;padding:15px 18px;text-align:left;font-size:10px;letter-spacing:.08em;border-bottom:1px solid #2a3b50}
#sfp-pane-movers .sfpm-table th:first-child{width:31%}#sfp-pane-movers .sfpm-table th:last-child{text-align:right}
#sfp-pane-movers .sfpm-table td{padding:15px 18px;border-bottom:1px solid #223144;color:#cbd6e3;font-size:13px}
#sfp-pane-movers .sfpm-row{transition:background .2s}#sfp-pane-movers .sfpm-row:hover{background:#192a3d}
#sfp-pane-movers .sfpm-name{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
#sfp-pane-movers .sfpm-name .stock-link{color:#eff5fb;font-size:13px}
#sfp-pane-movers .sfpm-table small{display:block;color:#8ca1b8;font-size:11px;margin-top:5px}
#sfp-pane-movers .sfpm-num{font-variant-numeric:tabular-nums;white-space:nowrap}
#sfp-pane-movers .sfpm-volume{color:#b5c6d8;font-size:12px}
#sfp-pane-movers .sfpm-move-track{width:100%;max-width:135px;height:5px;border-radius:9px;background:#2a3b4e;overflow:hidden}
#sfp-pane-movers .sfpm-move-fill{height:100%;background:#39d8a3;border-radius:9px;transition:width .55s ease}
#sfp-pane-movers .sfpm-falling .sfpm-move-fill{background:#fb7185}
#sfp-pane-movers .sfpm-table .sfpm-change{text-align:right;font-size:14px;font-weight:750;color:#39d8a3}
#sfp-pane-movers .sfpm-table .sfpm-falling .sfpm-change{color:#fb7185}
#sfp-pane-movers .sfpm-table .sfpm-empty{text-align:center;padding:60px 18px;color:#8ca1b8}
#sfp-pane-movers .sfpm-foot{padding:13px 18px;color:#7e92a9;font-size:11px;border-top:1px solid #26354a}
@media(max-width:800px){#sfp-pane-movers .sfpm-toolbar{align-items:stretch}#sfp-pane-movers .sfpm-actions{width:100%;justify-content:space-between}#sfp-pane-movers .sfpm-table-wrap{max-height:65vh}}
@media(prefers-reduced-motion:reduce){#sfp-pane-movers .sfpm-row,#sfp-pane-movers .sfpm-move-fill{transition:none}}


/* Single navigation source: left sidebar (mobile: hamburger drawer). */
.bottom-nav{display:none!important}
@media(max-width:1024px){.main-wrapper{padding-bottom:0!important}}

/* Market Command v6 — compact institutional alignment, not a giant hero banner */
.sfp-command .vfx-head{padding:14px 18px!important}.sfp-command .vfx-head h3{font-size:19px!important}
.sfp-index-trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1px;background:#2a3849;border-bottom:1px solid #2a3849}
.sfp-index-cell{background:#101b29;padding:13px 18px;font-size:11px;color:#a5b5c7;display:flex;align-items:center;justify-content:space-between;gap:8px}.sfp-index-cell strong{font-size:17px;color:#cbd5e1;font-family:'JetBrains Mono',monospace}.sfp-index-cell.is-up strong{color:#36d7a1}.sfp-index-cell.is-down strong{color:#fa7386}
.sfp-command .sfp-align-stage{min-height:180px!important}.sfp-align-content{position:relative;z-index:2;display:flex;justify-content:space-between;align-items:center;gap:20px;padding:27px 24px 38px}.sfp-align-content .vfx-direction{font-size:clamp(21px,2.3vw,31px)!important;margin:10px 0!important}.sfp-align-content .vfx-stage-sub{font-size:11px!important}.sfp-align-steps{display:flex;gap:7px;flex:0 0 auto}.sfp-align-steps>div{background:#0b1522dd;border:1px solid #32445a;padding:12px 13px;min-width:115px;border-radius:8px}.sfp-align-steps small{display:block;color:#90a4bb;font-size:9px;letter-spacing:.6px;margin-bottom:7px}.sfp-align-steps strong{font-size:12px;color:#f2f6fb}.sfp-command .vfx-corner-label{display:none!important}
.sfp-leader-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1px;background:#28394c}.sfp-leader{padding:18px 20px;background:#0e1927;min-width:0;border-top:2px solid transparent}.sfp-leader-up{border-top-color:#29c995}.sfp-leader-down{border-top-color:#f16a80}.sfp-leader-title{font-size:10px;letter-spacing:.8px;font-weight:800;color:#37d6a3;display:flex;justify-content:space-between;gap:8px}.sfp-leader-down .sfp-leader-title{color:#fb758a}.sfp-leader-title span{font-size:9px;color:#a2b5ca;letter-spacing:0;font-weight:600}.sfp-leader-sector{font-size:22px;font-weight:800;color:#f0f4fa;margin-top:11px}.sfp-leader-stock{font-size:15px;font-weight:700;color:#dce6f3;margin-top:5px}.sfp-leader-meta{font-size:11px;color:#9cb0c6;margin-top:5px}.sfp-evidence{display:flex;flex-wrap:wrap;gap:6px;margin-top:13px}.sfp-evidence-chip{border:1px solid #314357;border-radius:5px;background:#152234;color:#b4c5d8;font-size:10px;padding:6px 7px}.sfp-evidence-chip b{color:#e1ebf6}.sfp-command-foot{padding:10px 17px;border-top:1px solid #2b394b;display:flex;justify-content:space-between;gap:10px;color:#8ca1b8;font-size:10px}.sfp-hidden-compat{display:none!important}
@media(max-width:1050px){.sfp-align-content{flex-direction:column;align-items:stretch}.sfp-align-steps{flex-wrap:wrap}.sfp-align-steps>div{flex:1}}
@media(max-width:650px){.sfp-index-trio{grid-template-columns:1fr}.sfp-index-cell{padding:9px 13px}.sfp-leader-grid{grid-template-columns:1fr}.sfp-align-content{padding:22px 14px 38px}.sfp-align-steps>div{min-width:90px}.sfp-command-foot{flex-direction:column}}


/* Two side-by-side Market Movers panels; page scrolling only */
#sfp-pane-movers .sfpm-dual-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:14px;align-items:start}
#sfp-pane-movers .sfpm-side{min-width:0;border:1px solid #28384b;border-radius:13px;background:#101b29;overflow:hidden}
#sfp-pane-movers .sfpm-side-head{display:flex;justify-content:space-between;align-items:center;padding:14px 16px;border-bottom:1px solid #29394a;font-size:14px;color:#e7f0fa}
#sfp-pane-movers .sfpm-up .sfpm-side-head strong{color:#43d9a7}#sfp-pane-movers .sfpm-down .sfpm-side-head strong{color:#ff788e}
#sfp-pane-movers .sfpm-side-head span{font-size:11px;color:#9aafc6}
#sfp-pane-movers .sfpm-dual-table{width:100%;table-layout:fixed;border-collapse:collapse;white-space:normal}
#sfp-pane-movers .sfpm-dual-table th{position:static;background:#142132;padding:10px 9px;font-size:10px;letter-spacing:.04em;color:#8ea4bc}
#sfp-pane-movers .sfpm-dual-table th:nth-child(1){width:37%}#sfp-pane-movers .sfpm-dual-table th:nth-child(2){width:25%}#sfp-pane-movers .sfpm-dual-table th:nth-child(3){width:16%}#sfp-pane-movers .sfpm-dual-table th:nth-child(4){width:22%;text-align:right}
#sfp-pane-movers .sfpm-dual-table td{padding:9px 9px;border-bottom:1px solid #253346;font-size:12px;color:#d1deeb}
#sfp-pane-movers .sfpm-dual-table tr:last-child td{border-bottom:none}
#sfp-pane-movers .sfpm-dual-table tr:hover td{background:#192b3d}
#sfp-pane-movers .sfpm-dual-stock{display:flex;gap:5px;align-items:center;flex-wrap:wrap;min-width:0}
#sfp-pane-movers .sfpm-dual-stock .stock-link{font-size:12px;overflow-wrap:anywhere}
#sfp-pane-movers .sfpm-dual-table small{display:block;font-size:10px;color:#8ea3b8;margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#sfp-pane-movers .sfpm-dual-table .sfpm-num{font-size:11px;white-space:nowrap;font-variant-numeric:tabular-nums}
#sfp-pane-movers .sfpm-dual-table .sfpm-dual-change{text-align:right;font-weight:750;font-size:12px}
#sfp-pane-movers .sfpm-up .sfpm-dual-change{color:#42d6a3}#sfp-pane-movers .sfpm-down .sfpm-dual-change{color:#ff788e}
#sfp-pane-movers .sfpm-dual-table .sfpm-empty{text-align:center;padding:28px 10px;color:#8ea3b8}
#sfp-pane-movers .sfpm-dual-note{padding:12px 4px;color:#8095aa;font-size:11px}
@media(max-width:1050px){#sfp-pane-movers .sfpm-dual-grid{grid-template-columns:1fr}}
@media(max-width:600px){#sfp-pane-movers .sfpm-dual-table td{padding:9px 6px}#sfp-pane-movers .sfpm-dual-table th{padding:9px 6px}#sfp-pane-movers .sfpm-dual-stock .stock-link{font-size:11px}}


#sfp-pane-movers .sfpm-dual-stock .stock-link{cursor:pointer;text-decoration:underline;text-underline-offset:3px}

/* StockFinder Pro mobile readability fix — final override */
@media(max-width:700px){
 html{-webkit-text-size-adjust:100%!important;text-size-adjust:100%!important}
 body{font-size:16px!important}
 .main-wrapper main{padding:14px 12px 26px!important}
 .panel,body.sfp-compact .panel{padding:16px!important;margin-bottom:14px!important}
 .panel h3{font-size:17px!important}
 .panel p,.toolbar label,.toolbar span{font-size:14px!important}
 .toolbar,body.sfp-compact .toolbar{padding:14px!important;gap:12px!important}
 .filter-btn,body.sfp-compact .filter-btn{font-size:14px!important;min-height:46px!important;padding:11px 14px!important}
 .toolbar select,.toolbar input,.universe-dropdown,#view-pullback .toolbar select.universe-dropdown{font-size:16px!important;min-height:46px!important}
 .search-box,body.sfp-compact .search-box{font-size:16px!important;min-height:48px!important}
 .bottom-nav{min-height:72px!important;padding:7px 4px max(8px,env(safe-area-inset-bottom,0px))!important}
 .bottom-nav .bnav-btn{font-size:11px!important;line-height:1.25!important;min-height:56px!important;gap:5px!important}
 .bottom-nav .bnav-btn .icon{font-size:23px!important}
 .main-wrapper{padding-bottom:calc(76px + env(safe-area-inset-bottom,0px))!important}
 .kpi-title{font-size:12px!important}.kpi-val,body.sfp-compact .kpi-val{font-size:23px!important}
 .movers-panel,body.sfp-compact .movers-panel{max-height:310px!important}
 .movers-list-scroll{max-height:240px!important}.movers-row{font-size:14px!important;min-height:44px}
 .table-container,body.sfp-compact .table-container{max-height:62dvh!important;overflow-x:auto!important}
 .table-container table,body.sfp-compact .table-container table{min-width:760px!important;font-size:14px!important}
 .table-container th,.table-container td,body.sfp-compact .table-container th,body.sfp-compact .table-container td{padding:14px 12px!important;font-size:13px!important}
 .stock-link{font-size:15px!important;text-decoration:underline;text-underline-offset:3px}
 #view-zones > .panel > div:first-child > div:last-child > select{font-size:15px!important;min-height:48px!important}
 #zones-search{font-size:16px!important;min-height:48px!important}
 .sector-treemap-grid .treemap-tile,body.sfp-compact .sector-treemap-grid .treemap-tile{min-height:118px!important;padding:13px 8px!important}
 .sector-treemap-grid .treemap-tile .tile-name{font-size:13px!important}
 .sector-treemap-grid .treemap-tile .tile-change{font-size:15px!important}
 .barchart-label{font-size:13px!important;width:100px!important;min-width:100px!important}
 .barchart-val{font-size:13px!important}
 #view-pullback .toolbar label{font-size:15px!important}
 .sfp-pullback-back{font-size:14px!important;min-height:46px!important}
 .sidebar .nav-btn{font-size:16px!important;min-height:52px!important}
}

</style>
<style>
/* Compact Obsidian Gold alignment */
#view-scr .sfp-intelligence{margin:0 0 14px!important;padding:16px!important;border:1px solid rgba(243,156,18,.26)!important;min-height:0!important}
.sfp-intel-head{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:13px}.sfp-intel-head h3{color:var(--strong-text);font-size:18px!important;margin:4px 0}.sfp-intel-head p,.sfp-intel-head>span{font-size:11px;color:var(--muted)}.sfp-eyebrow{color:var(--primary);font-size:10px;font-weight:800;letter-spacing:1.4px}.sfp-intel-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.sfp-intel-tile{background:rgba(19,31,43,.75);border:1px solid var(--border);border-radius:11px;padding:14px;min-width:0;display:flex;flex-direction:column;gap:7px}.sfp-intel-tile>span{color:var(--muted);font-size:11px}.sfp-intel-tile strong{color:var(--strong-text);font-size:17px;overflow-wrap:anywhere}.sfp-intel-tile small{color:var(--text);font-size:11px}.sfp-intel-note{margin-top:11px;color:var(--muted);font-size:11px}
#view-scr .movers-grid{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:12px!important}#view-scr .movers-panel{max-height:200px!important;min-height:100px!important}#view-scr .toolbar{flex-direction:row!important;align-items:center!important}#view-scr .toolbar .filter-wrapper{flex:1 1 620px!important;width:auto!important}#view-scr .toolbar .search-wrapper{flex:0 1 230px;width:230px!important}#view-scr .toolbar .search-box{font-size:12px!important;min-height:36px!important}
@media(max-width:900px){.sfp-intel-grid{grid-template-columns:1fr}#view-scr .movers-grid{grid-template-columns:1fr!important}#view-scr .toolbar{flex-direction:column!important}#view-scr .toolbar .filter-wrapper{flex:0 0 auto!important;width:100%!important}#view-scr .toolbar .search-wrapper{width:100%!important;flex:0 0 auto!important}.sfp-intel-head{align-items:flex-start;flex-direction:column}}
</style>
<style>

/* STOCKFINDER PRO — AURORA GOLD V2: unified layout, motion & hierarchy */
:root{--sf2-gold:#e9b65b;--sf2-border:rgba(232,183,91,.16);--sf2-surface:#111a28;--sf2-deep:#080e18;--sf2-muted:#8e9cb0}
body{background:radial-gradient(ellipse 70% 45% at 80% -10%,rgba(181,121,31,.105),transparent),#080d16!important}
.main-wrapper{min-width:0!important}
.main-wrapper main{padding:20px clamp(14px,2.2vw,34px) 36px!important;scrollbar-gutter:stable;scroll-behavior:smooth}
.sidebar{background:#0a101b!important;border-right:1px solid var(--sf2-border)!important;box-shadow:8px 0 30px rgba(0,0,0,.16)!important}
.sidebar-nav{gap:5px!important}.sidebar .nav-btn{border-radius:10px!important;min-height:43px;transition:background .2s,border-color .2s,transform .2s!important}.sidebar .nav-btn:hover{transform:translateX(3px)}
.market-ticker-container{height:42px!important;min-height:42px!important;background:#0b121d!important;box-shadow:none!important}
.sfp-market-pulse{background:#0c1421!important;border-bottom:1px solid var(--sf2-border)!important;gap:8px!important;padding:8px 16px!important}
.sfp-market-pulse .sfp-pulse-item{background:#131e2c!important;border:1px solid var(--sf2-border)!important;border-radius:10px!important;min-height:46px!important;transition:background .2s,transform .2s!important}
.sfp-market-pulse .sfp-pulse-item:hover{transform:translateY(-2px);background:#1b2a3c!important}
#view-scr{display:flex!important;flex-direction:column!important;gap:14px!important;min-width:0!important}
#view-scr > *{min-width:0!important;margin-top:0!important;margin-bottom:0!important}
#view-scr > .sfp-intelligence{order:0!important}
#view-scr > .kpi-grid{order:1!important}
#view-scr > .toolbar{order:2!important}
#view-scr > .table-container{order:3!important}
#view-scr > .movers-grid{order:4!important}
#view-scr > :not(.sfp-intelligence):not(.kpi-grid):not(.toolbar):not(.table-container):not(.movers-grid){order:5}
#view-scr .sfp-intelligence{padding:20px!important;background:linear-gradient(135deg,rgba(23,35,51,.98),rgba(12,20,32,.98))!important;border:1px solid rgba(232,183,91,.26)!important;border-radius:17px!important;box-shadow:0 14px 40px rgba(0,0,0,.16)!important}
#view-scr .sfp-intel-head{margin-bottom:17px!important;gap:12px!important}
#view-scr .sfp-intel-head h3{font-size:clamp(17px,1.6vw,22px)!important;letter-spacing:-.025em}
#view-scr .sfp-intel-grid{display:grid!important;grid-template-columns:repeat(3,minmax(0,1fr))!important;gap:12px!important}
#view-scr .sfp-intel-tile{min-width:0!important;min-height:104px!important;border:1px solid rgba(232,183,91,.13)!important;border-radius:12px!important;background:linear-gradient(140deg,#172436,#101a29)!important;padding:16px!important;display:flex!important;flex-direction:column!important;justify-content:center!important;gap:8px!important;transition:transform .25s ease,border-color .25s ease,box-shadow .25s ease!important}
#view-scr .sfp-intel-tile:hover{transform:translateY(-3px);border-color:rgba(232,183,91,.48)!important;box-shadow:0 12px 24px rgba(0,0,0,.23)!important}
#view-scr .sfp-intel-tile strong{font-size:clamp(15px,1.3vw,20px)!important;line-height:1.2;overflow-wrap:anywhere}
#view-scr .sfp-intel-tile small{line-height:1.45!important}
#view-scr .sfp-intel-note{margin-top:13px!important;padding-top:12px!important;border-top:1px solid rgba(232,183,91,.12)}
#view-scr .kpi-grid{display:grid!important;grid-template-columns:repeat(4,minmax(0,1fr))!important;gap:12px!important}
#view-scr .kpi-card{min-height:95px!important;padding:16px!important;background:#121e2d!important;border:1px solid var(--sf2-border)!important;border-radius:13px!important;box-shadow:none!important;position:relative;overflow:hidden;transition:transform .2s,border-color .2s,box-shadow .2s!important}
#view-scr .kpi-card::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--sf2-gold);opacity:.55}
#view-scr .kpi-card:hover{transform:translateY(-3px)!important;border-color:rgba(232,183,91,.4)!important;box-shadow:0 10px 25px rgba(0,0,0,.2)!important}
#view-scr .kpi-val{font-size:clamp(21px,2vw,28px)!important;line-height:1.25!important}
#view-scr .toolbar{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(185px,245px)!important;align-items:center!important;gap:12px!important;background:#101a29!important;border:1px solid var(--sf2-border)!important;padding:12px!important;border-radius:13px!important;box-shadow:none!important}
#view-scr .toolbar .filter-wrapper{display:flex!important;flex:initial!important;width:100%!important;min-width:0!important;flex-wrap:wrap!important;overflow:visible!important;gap:7px!important}
#view-scr .toolbar .filter-btn{min-height:35px!important;padding:8px 11px!important;font-size:11px!important;line-height:1.2!important;white-space:nowrap!important}
#view-scr .toolbar .search-wrapper{width:100%!important;min-width:0!important;flex:initial!important}
#view-scr .toolbar .search-box{height:39px!important;min-height:39px!important;width:100%!important;background:#0b1420!important}
#view-scr #table-wrapper{max-height:58vh!important;min-height:240px!important;overflow:auto!important;background:#0e1725!important;border:1px solid var(--sf2-border)!important;border-radius:14px!important;box-shadow:none!important}
#view-scr #table-wrapper table{min-width:960px!important}
#view-scr #table-wrapper th{background:#172235!important;color:#aebad0!important;font-size:10px!important;letter-spacing:.04em;padding:13px 12px!important;border-bottom:1px solid rgba(232,183,91,.2)!important}
#view-scr #table-wrapper td{padding:12px!important;border-bottom:1px solid rgba(255,255,255,.055)!important;font-size:12px!important}
#view-scr #table-wrapper tbody tr:hover td{background:rgba(232,183,91,.055)!important}
#view-scr .movers-grid{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:12px!important}
#view-scr .movers-panel{height:auto!important;min-height:150px!important;max-height:250px!important;padding:15px!important;background:#111c2a!important;border:1px solid var(--sf2-border)!important;border-radius:13px!important;box-shadow:none!important}
#view-scr .movers-list-scroll{max-height:180px!important;overflow-y:auto!important}
.panel,.toolbar,.table-container{border-radius:14px}
@keyframes sf2-rise{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:translateY(0)}}
#view-scr > .sfp-intelligence,#view-scr > .kpi-grid,#view-scr > .toolbar,#view-scr > .table-container,#view-scr > .movers-grid{animation:sf2-rise .55s both cubic-bezier(.2,.7,.2,1)}
#view-scr > .kpi-grid{animation-delay:.07s}#view-scr > .toolbar{animation-delay:.13s}#view-scr > .table-container{animation-delay:.19s}#view-scr > .movers-grid{animation-delay:.25s}
@keyframes sf2-shimmer{0%{background-position:200% 0}100%{background-position:-200% 0}}
#view-scr .scanner-loading-wrapper{padding:32px 14px!important;min-height:150px!important}
#view-scr .radar-container{border-radius:999px!important;width:62px!important;height:5px!important;border:0!important;background:linear-gradient(90deg,transparent,rgba(233,182,91,.4),#f4d99c,rgba(233,182,91,.4),transparent)!important;background-size:200% 100%!important;animation:sf2-shimmer 1.7s linear infinite!important;box-shadow:0 0 14px rgba(233,182,91,.2)!important}
#view-scr .radar-beam,#view-scr .radar-core{display:none!important}
@media(max-width:1150px){#view-scr .toolbar{grid-template-columns:1fr!important}#view-scr .toolbar .filter-wrapper{flex-wrap:nowrap!important;overflow-x:auto!important;padding-bottom:4px!important}#view-scr .kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr))!important}}
@media(max-width:760px){.main-wrapper main{padding:11px 10px 24px!important}#view-scr{gap:10px!important}#view-scr .sfp-intelligence{padding:14px!important}#view-scr .sfp-intel-grid{grid-template-columns:1fr!important;gap:8px!important}#view-scr .sfp-intel-tile{min-height:70px!important;padding:12px!important;gap:4px!important}#view-scr .sfp-intel-head{flex-direction:column!important;align-items:flex-start!important}#view-scr .kpi-grid{gap:8px!important}#view-scr .kpi-card{min-height:80px!important;padding:12px!important}#view-scr .movers-grid{grid-template-columns:1fr!important}#view-scr .toolbar{display:flex!important;flex-direction:column!important;align-items:stretch!important}#view-scr .toolbar .filter-wrapper{flex-wrap:nowrap!important;overflow-x:auto!important}#view-scr .toolbar .filter-btn{flex-shrink:0!important}#view-scr #table-wrapper{max-height:55vh!important}#view-scr #table-wrapper table{min-width:920px!important}}
@media(prefers-reduced-motion:reduce){#view-scr > *,#view-scr .radar-container{animation:none!important}#view-scr .kpi-card,#view-scr .sfp-intel-tile,.sidebar .nav-btn{transition:none!important;transform:none!important}}


/* Institutional VFX Terminal — scoped to Market Intelligence only */
#view-scr .sfp-vfx-terminal{padding:0!important;overflow:hidden;background:#0a111b!important;border:1px solid #263446!important;border-radius:15px!important;box-shadow:0 14px 35px rgba(0,0,0,.2)!important}
.sfp-vfx-terminal .vfx-head{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:20px 22px 16px;border-bottom:1px solid #233044}
.vfx-kicker{font:700 10px/1.4 inherit;letter-spacing:1.7px;color:#d6ae6d;display:flex;align-items:center;gap:8px}.vfx-status-dot{width:7px;height:7px;border-radius:50%;background:#66778b;display:inline-block}.vfx-status-dot.is-ready{background:#39d9a2;box-shadow:0 0 12px rgba(57,217,162,.35)}
.sfp-vfx-terminal .vfx-head h3{font-size:21px!important;letter-spacing:-.4px!important;color:#e9f0f8!important;margin:7px 0 4px!important}.vfx-head h3 em{font-size:9px;font-style:normal;font-weight:700;letter-spacing:1px;color:#8da1b8;border:1px solid #33445b;border-radius:4px;padding:4px 6px;vertical-align:middle;margin-left:8px}.vfx-head p{font-size:11px;color:#9aadc3}.vfx-head-right{display:flex;align-items:center;gap:12px;flex-wrap:wrap;justify-content:flex-end}.vfx-head-right>span{color:#98a9bb;font-size:11px}.vfx-head-right button{cursor:pointer;background:#1a2839;color:#d8e5f3;border:1px solid #384c63;border-radius:6px;padding:7px 10px;font-size:10px;font-weight:700;letter-spacing:.6px}
.vfx-stage{position:relative;min-height:265px;overflow:hidden;background:radial-gradient(ellipse at 75% 45%,rgba(41,69,95,.19),transparent 55%),linear-gradient(115deg,#0c1624,#0a111b);isolation:isolate;transition:background .5s}
.vfx-stage[data-direction="up"]{background:radial-gradient(ellipse at 80% 45%,rgba(23,110,83,.16),transparent 60%),linear-gradient(115deg,#0c1624,#0a111b)}.vfx-stage[data-direction="down"]{background:radial-gradient(ellipse at 80% 45%,rgba(133,42,62,.15),transparent 60%),linear-gradient(115deg,#0c1624,#0a111b)}
#vfx-canvas,.vfx-stage-grid{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}.vfx-stage-grid{opacity:.25;background-image:linear-gradient(#263a50 1px,transparent 1px),linear-gradient(90deg,#263a50 1px,transparent 1px);background-size:48px 48px;mask-image:linear-gradient(90deg,transparent 0%,#000 65%)}
.vfx-stage-copy{position:relative;z-index:1;padding:47px 26px 55px;max-width:72%;pointer-events:none}.vfx-overline{font-size:10px;font-weight:700;letter-spacing:1.6px;color:#91a6bd}.vfx-direction{font-size:clamp(24px,3.2vw,40px);font-weight:800;line-height:1.18;letter-spacing:-1.2px;color:#edf3fa;margin:12px 0 4px}.vfx-stage[data-direction="up"] .vfx-direction,.vfx-stage[data-direction="up"] .vfx-change{color:#36d5a0}.vfx-stage[data-direction="down"] .vfx-direction,.vfx-stage[data-direction="down"] .vfx-change{color:#fb7a8e}.vfx-stage[data-direction="flat"] .vfx-direction,.vfx-stage[data-direction="flat"] .vfx-change{color:#e5ba73}.vfx-change{font-size:20px;font-weight:700;color:#b5c6d9;font-variant-numeric:tabular-nums}.vfx-stage-sub{font-size:11px;color:#a9bbcf;margin-top:8px}.vfx-corner-label{position:absolute;right:22px;top:23px;z-index:1;font-size:10px;letter-spacing:1px;color:#a9bdd1;border:1px solid #34475d;padding:7px 10px;background:rgba(10,17,27,.65)}.vfx-stage-foot{position:absolute;bottom:0;left:0;right:0;display:flex;justify-content:space-between;gap:12px;padding:12px 24px;border-top:1px solid #243449;font-size:9px;letter-spacing:.8px;color:#8196ad;z-index:1}
.vfx-data-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-top:1px solid #253448}.vfx-data-cell{padding:18px 18px;min-width:0;border-right:1px solid #253448;display:flex;flex-direction:column;gap:8px}.vfx-data-cell:last-child{border-right:0}.vfx-data-cell>span{font-size:10px;color:#90a4bc;letter-spacing:.9px;font-weight:700}.vfx-data-cell strong{font-size:clamp(14px,1.3vw,19px);color:#eef3f9;overflow-wrap:anywhere}.vfx-data-cell small{font-size:10px;color:#91a6bd;line-height:1.4}.vfx-breadth-track{display:flex;height:5px;background:#253448;overflow:hidden}.vfx-breadth-track>div{width:0;transition:width .8s cubic-bezier(.2,.7,.2,1)}#vfx-advance-bar{background:#2dd5a0}#vfx-flat-bar{background:#c5a15e}#vfx-decline-bar{background:#f16d84}.vfx-footer{display:flex;justify-content:space-between;gap:15px;padding:12px 20px;font-size:10px;color:#859ab1;line-height:1.5}
@media(max-width:1050px){.vfx-data-strip{grid-template-columns:repeat(2,minmax(0,1fr))}.vfx-data-cell:nth-child(2){border-right:0}.vfx-data-cell:nth-child(-n+2){border-bottom:1px solid #253448}}
@media(max-width:600px){.sfp-vfx-terminal .vfx-head{padding:16px;align-items:flex-start;flex-direction:column}.vfx-head h3 em{display:none}.vfx-head-right{width:100%;justify-content:space-between}.vfx-stage{min-height:275px}.vfx-stage-copy{padding:65px 16px 55px;max-width:100%}.vfx-direction{font-size:28px}.vfx-corner-label{top:13px;right:13px;font-size:8px}.vfx-stage-foot{padding:10px 14px;font-size:8px}.vfx-data-cell{padding:13px 12px}.vfx-data-cell strong{font-size:14px}.vfx-footer{flex-direction:column;gap:3px}}
@media(prefers-reduced-motion:reduce){.vfx-breadth-track>div,.vfx-stage{transition:none!important}}
</style>
<style>.alert-modal-header{display:flex;align-items:center;justify-content:space-between;gap:16px;padding-right:40px}.alert-modal-header .alert-modal-x{position:absolute;top:14px;right:14px;z-index:5;display:grid!important;visibility:visible!important;opacity:1!important}.alert-modal-x{display:grid;place-items:center;flex:0 0 34px;width:34px;height:34px;padding:0;border:1px solid #34495e;border-radius:9px;background:#182838;color:#dce8f4;font:26px/1 Arial,sans-serif;cursor:pointer}.alert-modal-x:hover{background:#35485b;color:white}.alert-modal-x:focus-visible{outline:2px solid #38bdf8;outline-offset:2px}#za-dialog #za-list[hidden]{display:none!important}</style><style>html[data-theme=light] body,html[data-theme=ocean] body,html[data-theme=amoled] body{background:var(--bg)!important}html[data-theme] .sidebar,html[data-theme] .market-ticker-container,html[data-theme] .sfp-market-pulse{background:var(--sidebar-bg)!important;border-color:var(--border)!important}html[data-theme] .sfp-pulse-item,html[data-theme] #view-scr .kpi-card,html[data-theme] #view-scr .toolbar,html[data-theme] #view-scr #table-wrapper,html[data-theme] #view-scr .sfp-intelligence,html[data-theme] #view-scr .sfp-intel-tile{background:var(--panel)!important;border-color:var(--border)!important}html[data-theme] #view-scr #table-wrapper th{background:var(--th-bg)!important;color:var(--muted)!important}html[data-theme] #view-scr .search-box{background:var(--input-bg)!important}html[data-theme=light]{--panel:#fff}</style><style id="sfp-sidebar-spacing">
#app-sidebar {padding:22px 16px!important; overflow-y:auto!important; overflow-x:hidden; scrollbar-width:thin; flex-shrink:0; background:var(--sidebar-bg)!important;}
#app-sidebar > * {flex-shrink:0;}
#app-sidebar .sfp-sidebar-brand {margin-bottom:26px!important; padding:8px 5px!important;}
#app-sidebar .sidebar-nav {gap:9px!important;}
#app-sidebar .nav-btn {min-height:46px!important; padding:11px 13px!important; gap:12px!important; line-height:1.4; white-space:normal; flex-shrink:0;}
#app-sidebar .sfp-universe-section {margin-top:24px!important; padding-top:16px; border-top:1px solid var(--border);}
#app-sidebar .universe-dropdown {min-height:44px;}
#app-sidebar .toggle-row {min-height:44px; margin-top:10px; padding:10px 12px;}
#app-sidebar .sfp-account-nav {margin-top:24px; padding-top:16px; gap:9px;}
#app-sidebar .sfp-section-label {font-size:10px; font-weight:700; letter-spacing:1px; color:var(--muted); padding:0 5px 5px;}
@media(min-width:1025px){#app-sidebar {width:260px!important;min-width:260px!important;} }
@media(max-width:1024px){#app-sidebar {width:min(310px,88vw)!important;min-width:0!important;}}
</style>
<style>
#app-sidebar{height:100vh!important;height:100dvh!important;max-height:100dvh!important;min-height:0!important;overflow:hidden!important;display:flex!important;flex-direction:column!important;padding:16px 12px!important;}
#app-sidebar > .sfp-sidebar-brand{flex:0 0 auto!important;margin-bottom:14px!important;}
#app-sidebar > .sfp-sidebar-scroll{flex:1 1 0!important;min-height:0!important;overflow-y:auto!important;overflow-x:hidden!important;overscroll-behavior-y:contain;scrollbar-gutter:stable;scrollbar-width:thin;scrollbar-color:var(--primary) transparent;padding:0 7px 10px 0;touch-action:pan-y;}
#app-sidebar .sfp-sidebar-scroll::-webkit-scrollbar{width:5px;}
#app-sidebar .sfp-sidebar-scroll::-webkit-scrollbar-thumb{background:var(--primary);border-radius:10px;}
#app-sidebar .sfp-sidebar-scroll::-webkit-scrollbar-track{background:transparent;}
#app-sidebar > .sfp-sidebar-clock{flex:0 0 auto!important;margin:0!important;padding:12px 0 0;border-top:1px solid var(--border);}
</style>
</head>
<body>

  <div class="sidebar-overlay" id="sidebar-overlay" onclick="toggleSidebar()"></div>

  <aside class="sidebar" id="app-sidebar">
    <a class="brand sfp-sidebar-brand" href="/" aria-label="StockFinder Pro landing page"><span class="sfp-brand-mark" aria-hidden="true">⌕</span><span class="sfp-brand-name">StockFinder<em>Pro</em><small>TRADING SCREENER &amp; ZONE ANALYSIS</small></span><span class="dot" id="api-status" title="API connection status"></span></a>
    <div class="sfp-sidebar-scroll"><div class="sidebar-nav"><div class="sfp-section-label">MARKET WORKSPACE</div>

      <button class="nav-btn" onclick="sfpNavigate('overview')" data-sfp-side="overview"><span style="font-size:1.1rem;">◈</span> Market Overview</button>
      <button class="nav-btn active" id="btn-scr" onclick="sfpNavigate('stocks')" data-sfp-side="stocks"><span style="font-size:1.1rem;">📊</span> Live Screener</button>
      <button class="nav-btn" onclick="sfpNavigate('movers')" data-sfp-side="movers"><span style="font-size:1.1rem;">↗</span> Market Movers</button>
      <button class="nav-btn" data-sfp-side="pullback" onclick="sfpNavigate('pullback')"><span style="font-size:1.1rem;">⌁</span> Pullback Scanner</button>
      <button class="nav-btn" id="btn-sec" onclick="sfpNavigate('sec')" data-sfp-side="sec"><span style="font-size:1.1rem;">🥧</span> Sector Heatmap</button>
      <button class="nav-btn" id="btn-zones" onclick="sfpNavigate('zones')" data-sfp-side="zones"><span style="font-size:1.1rem;">🎯</span> D&S Zones</button>
      <button class="nav-btn" id="btn-watchlist" onclick="sfpNavigate('watchlist')" data-sfp-side="watchlist"><span style="font-size:1.1rem;">⭐</span> My Watchlist</button>
      <a class="nav-btn" href="/journal"><span style="font-size:1.1rem;">▤</span> Trading Journal</a>
    </div>
    <div class="sfp-universe-section">
        <label style="font-size: 0.7rem; color: var(--muted); font-weight: 700; margin-bottom: 8px; display: block;">MARKET UNIVERSE</label>
        <select id="universe-selector" class="universe-dropdown" onchange="switchUniverse(this.value)">
          <option value="FO">📊 F&O Universe (Default)</option>
          <option value="NIFTY500">📈 NIFTY 500</option>
          <option value="MIDCAP">🚀 Nifty Midcap 150</option>
          <option value="SMALLCAP">⚡ Nifty Smallcap 250</option>
          <option value="TOTALMARKET">🌐 Nifty Total Market</option>
        </select>
      </div>
     <div class="toggle-row" onclick="document.getElementById('auto-refresh-toggle').click()">
        <span class="toggle-label">🔄 Auto-Refresh</span>
        <label class="switch" onclick="event.stopPropagation()"><input type="checkbox" id="auto-refresh-toggle" checked onchange="toggleAutoRefresh(this.checked)"><span class="slider"></span></label>
      </div>
      <div class="sfp-account-nav" aria-label="Account menu"><div class="sfp-section-label">ACCOUNT &amp; ACCESS</div>
        <button type="button" class="nav-btn" onclick="sfpOpenBroker()">🔗 &nbsp; Connect Broker</button>
        <a href="/admin" class="nav-btn" id="adminAccessLink" style="display:none">🔐 &nbsp; Administrator Console</a><a href="/account/profile" class="nav-btn">👤 &nbsp; Profile</a>
        <a href="/settings" class="nav-btn">⚙️ &nbsp; Settings</a>
        <a href="/logout" class="nav-btn sfp-logout">🚪 &nbsp; Logout</a>
      </div>
      </div>
      <div class="mono sfp-sidebar-clock" style="font-size: 0.75rem; color: var(--muted); text-align: center;">MARKET TIME<br><span id="clock" style="color:var(--strong-text); font-size: 1.1rem; font-weight: 700; display: block; margin-top: 4px;">--:--:--</span></div>
  </aside>

  <div class="main-wrapper">
    <!-- Smooth Terminal Ticker Scroller -->
    <div class="market-ticker-container">
      <button class="hamburger-btn" onclick="toggleSidebar()"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="3" y1="12" x2="21" y2="12"></line><line x1="3" y1="6" x2="21" y2="6"></line><line x1="3" y1="18" x2="21" y2="18"></line></svg></button>
      <div class="ticker-wrapper"><div class="market-ticker-track" id="tickerTrack"><div class="ticker-item"><span class="ticker-symbol" style="color:var(--muted);">Loading Sector Ticker...</span></div></div></div>
      <div id="theme-control"><div id="theme-swatches" inert role="group" aria-label="Terminal appearance"><button type="button" class="theme-swatch" data-mode="dark" aria-label="Color palette 1" aria-pressed="false" onclick="applySfpTheme(this.dataset.mode); setThemeDrawer(false)" style="--swatch-bg:#101b23;--swatch-accent:#f6aa2a"><span aria-hidden="true"></span></button><button type="button" class="theme-swatch" data-mode="light" aria-label="Color palette 2" aria-pressed="false" onclick="applySfpTheme(this.dataset.mode); setThemeDrawer(false)" style="--swatch-bg:#ffffff;--swatch-accent:#64748b"><span aria-hidden="true"></span></button><button type="button" class="theme-swatch" data-mode="ocean" aria-label="Color palette 3" aria-pressed="false" onclick="applySfpTheme(this.dataset.mode); setThemeDrawer(false)" style="--swatch-bg:#0c2b41;--swatch-accent:#44c9ff"><span aria-hidden="true"></span></button><button type="button" class="theme-swatch" data-mode="amoled" aria-label="Color palette 4" aria-pressed="false" onclick="applySfpTheme(this.dataset.mode); setThemeDrawer(false)" style="--swatch-bg:#000000;--swatch-accent:#bfc5ce"><span aria-hidden="true"></span></button></div><button type="button" id="theme-arrow" aria-label="Show color options" aria-expanded="false" aria-controls="theme-swatches" onclick="setThemeDrawer(this.getAttribute('aria-expanded')!=='true')"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 6-6 6 6 6"/></svg></button></div>
    </div>
    <!-- Dedicated Market Pulse row, below the existing sector ticker -->
    <div class="sfp-market-pulse" id="sfpMarketPulse" aria-label="Market indices and crude oil prices"><span class="sfp-pulse-time">Loading market prices…</span></div>

    <main>
      <!-- ================= SCREENER VIEW ================= -->
      <div id="view-scr">
        <div class="sfp-workspace" id="sfp-pane-overview" hidden>
          <div class="sfp-page-head"><div><span class="sfp-page-kicker">MARKET / OVERVIEW</span><h2>Market Overview</h2><p>Market direction, sector participation and activity summary</p></div></div>
        <section class="sfp-intelligence sfp-vfx-terminal panel sfp-command" id="sfp-vfx-terminal" aria-label="Market Alignment Intelligence">
          <header class="vfx-head"><div><span class="vfx-kicker"><i class="vfx-status-dot" id="vfx-dot"></i> MARKET INTELLIGENCE / LIVE ALIGNMENT</span><h3>Market Command <em>DATA DRIVEN</em></h3><p>Index direction → strongest sector → strongest qualifying stock. No sector heatmap duplication.</p></div><div class="vfx-head-right"><span id="sfp-intel-updated">Awaiting data</span></div></header>
          <div class="sfp-index-trio" id="sfp-index-trio" aria-label="Index trends"><div class="sfp-index-cell">NIFTY 50<strong>Awaiting feed</strong></div><div class="sfp-index-cell">BANK NIFTY<strong>Awaiting feed</strong></div><div class="sfp-index-cell">SENSEX<strong>Awaiting feed</strong></div></div>
          <div class="vfx-stage sfp-align-stage" id="vfx-stage" data-direction="unknown">
            <canvas id="vfx-canvas" aria-hidden="true"></canvas><div class="vfx-stage-grid" aria-hidden="true"></div>
            <div class="sfp-align-content"><div><span class="vfx-overline">MARKET ALIGNMENT · INDEX / BREADTH / LEADERSHIP</span><div class="vfx-direction" id="sfp-market-trend">Awaiting market data</div><div class="vfx-stage-sub" id="sfp-market-detail">Market state needs valid index and stock quotes</div></div><div class="sfp-align-steps" aria-label="Alignment layers"><div><small>01 · INDICES</small><strong id="sfp-align-indices">—</strong></div><div><small>02 · PARTICIPATION</small><strong id="sfp-align-breadth">—</strong></div><div><small>03 · LEADERSHIP</small><strong id="sfp-align-leadership">—</strong></div></div></div>
            <div class="vfx-corner-label" id="vfx-market-state">FEED PENDING</div><div class="vfx-stage-foot"><span id="vfx-source">AWAITING VERIFIED DATA</span><span id="vfx-nifty-change">—</span></div>
          </div>
          <div class="sfp-leader-grid"><article class="sfp-leader sfp-leader-up"><div class="sfp-leader-title">↗ UPSIDE LEADERSHIP <span id="sfp-up-confirm">Pending</span></div><div class="sfp-leader-sector" id="sfp-up-sector">Awaiting sector data</div><div class="sfp-leader-stock" id="sfp-up-stock">—</div><div class="sfp-leader-meta" id="sfp-up-meta">No verified confirmation yet</div><div class="sfp-evidence" id="sfp-up-evidence"></div></article><article class="sfp-leader sfp-leader-down"><div class="sfp-leader-title">↘ DOWNSIDE LEADERSHIP <span id="sfp-down-confirm">Pending</span></div><div class="sfp-leader-sector" id="sfp-down-sector">Awaiting sector data</div><div class="sfp-leader-stock" id="sfp-down-stock">—</div><div class="sfp-leader-meta" id="sfp-down-meta">No verified confirmation yet</div><div class="sfp-evidence" id="sfp-down-evidence"></div></article></div>
          <div class="sfp-command-foot"><span id="sfp-feed-status">Live quotes required. Missing technical feeds are marked unavailable.</span><span>ADX · VWAP · ORDER FLOW: displayed only when real readings are supplied</span></div>
          <div class="sfp-hidden-compat" aria-hidden="true"><span id="sfp-stock-trend"></span><span id="sfp-stock-detail"></span><span id="vfx-breadth"></span><span id="vfx-breadth-label"></span><span id="vfx-pressure"></span><span id="vfx-pressure-detail"></span><span id="vfx-alignment"></span><span id="vfx-alignment-detail"></span><span id="sfp-market-trend-compat"></span><span id="vfx-advance-bar"></span><span id="vfx-flat-bar"></span><span id="vfx-decline-bar"></span></div>
        </section>
        <div class="kpi-grid">
          <div class="kpi-card" onclick="setFilter('Long Buildup')"><div class="kpi-title" style="color:var(--green);">Long Buildup</div><div class="kpi-val" id="k-lb">--</div></div>
          <div class="kpi-card" onclick="setFilter('Short Buildup')"><div class="kpi-title" style="color:var(--red);">Short Buildup</div><div class="kpi-val" id="k-sb">--</div></div>
          <div class="kpi-card" onclick="setFilter('Short Covering')"><div class="kpi-title" style="color:#38bdf8;">Short Covering</div><div class="kpi-val" id="k-sc">--</div></div>
          <div class="kpi-card" onclick="setFilter('Long Unwinding')"><div class="kpi-title" style="color:#fbbf24;">Long Unwinding</div><div class="kpi-val" id="k-lu">--</div></div>
        </div>

        </div>
        <div class="sfp-workspace" id="sfp-pane-movers" hidden>
          <div class="sfp-page-head"><div><span class="sfp-page-kicker">MARKET / MOVERS</span><h2>Market Movers</h2><p>Rising and falling stocks, separated from the live screener</p></div></div>
        <section class="sfpm-dual-grid" aria-label="Market Movers">
          <div class="sfpm-side sfpm-up"><div class="sfpm-side-head"><strong>↗ Top 20 Rising Stocks</strong><span id="sfpm-up-count">—</span></div>
            <table class="sfpm-dual-table"><thead><tr><th>Stock / Sector</th><th>LTP</th><th>Volume</th><th>Change</th></tr></thead><tbody id="sfpm-up-rows"><tr><td colspan="4" class="sfpm-empty">Waiting for market feed…</td></tr></tbody></table></div>
          <div class="sfpm-side sfpm-down"><div class="sfpm-side-head"><strong>↘ Top 20 Falling Stocks</strong><span id="sfpm-down-count">—</span></div>
            <table class="sfpm-dual-table"><thead><tr><th>Stock / Sector</th><th>LTP</th><th>Volume</th><th>Change</th></tr></thead><tbody id="sfpm-down-rows"><tr><td colspan="4" class="sfpm-empty">Waiting for market feed…</td></tr></tbody></table></div>
        </section>
        <div class="sfpm-dual-note">Top 20 in each direction · Live screener feed · Volume activity only when supplied · No trade signals</div>

        </div>
        <div class="sfp-workspace" id="sfp-pane-stocks">
          <div class="sfp-page-head"><div><span class="sfp-page-kicker">SCREENER / LIVE STOCKS</span><h2>Live Stock Screener</h2><p>Filters and market observations in one focused workspace</p></div><span class="sfp-live-pill"><i></i> Data as available</span></div>
        <div class="toolbar">
          <div class="filter-wrapper" id="screener-filters">
            <button class="filter-btn active" onclick="setFilter('VOL_SHOCKER', this)">💥 VOL SHOCKERS</button>
            
            <button class="filter-btn" onclick="setFilter('OPEN=LOW', this)">🟢 OPEN=LOW</button>
            <button class="filter-btn" onclick="setFilter('OPEN=HIGH', this)">🔴 OPEN=HIGH</button>
            <button class="filter-btn" onclick="setFilter('Long Buildup', this)">LONG</button>
            <button class="filter-btn" onclick="setFilter('Short Buildup', this)">SHORT</button>
          </div>
          <div class="search-wrapper"><input type="text" id="search" class="search-box" placeholder="🔍 SEARCH SYMBOL..." oninput="renderTable()" /></div>
        </div>

        <div class="table-container" id="table-wrapper">
          <table>
            <thead>
              <tr>
                <th style="width: 35px; text-align: center;">⭐</th>
                <th onclick="toggleSort('symbol')">Symbol ↕</th>
                <th onclick="toggleSort('ltp')">LTP (₹) ↕</th>
                <th onclick="toggleSort('pricePct')">Chg % ↕</th>
                <th onclick="toggleSort('volume')">Volume ↕</th>
                <th onclick="toggleSort('oiPct')">OI % ↕</th>
                <th onclick="toggleSort('buildup')">Buildup ↕</th>
                <th onclick="toggleSort('momentumScore')">Momentum ▼</th>
                <th>PRICE TREND</th>
                <th>MARKET OBSERVATION</th>
              </tr>
            </thead>
            <tbody id="tbody">
              <tr><td colspan="10" style="text-align:center; padding:3rem; color:var(--muted);">Loading Market Data...</td></tr>
            </tbody>
          </table>
        </div>
        </div>
      </div>


      <!-- PULLBACK SCANNER VIEW -->
      <div id="view-pullback" style="display:none">
        <div class="panel">
          <div class="sfp-pullback-heading"><h3 style="color:var(--strong-text);margin:0">📈 Pullback Scanner</h3><button type="button" class="filter-btn sfp-pullback-back" onclick="sfpNavigate('stocks')" aria-label="Back to Live Screener">← Back to Screener</button></div>
          <p style="font-size:.76rem;margin-bottom:16px">5-minute and 15-minute Swing Pullbacks: strong impulse, controlled retracement and prior swing breakout. Latest available session, completed candles only; VWAP and alignment are optional context.</p>
          <div class="toolbar" style="gap:10px">
            <label>Timeframe <select class="universe-dropdown" style="width:auto" id="pb-tf" onchange="fetchPullbacks(true)"><option value="5">5 Minutes</option><option value="15">15 Minutes</option></select></label>
            <label>Setup <select class="universe-dropdown" style="width:auto" id="pb-pattern" onchange="renderPullbacks()"><option value="Swing Pullback">Swing Pullback</option></select></label>
            <label>Direction <select class="universe-dropdown" style="width:auto" id="pb-direction" onchange="renderPullbacks()"><option value="All">All</option><option value="Bullish">Bullish</option><option value="Bearish">Bearish</option></select></label>
            <label>Momentum <select class="universe-dropdown" style="width:auto" id="pb-momentum" onchange="renderPullbacks()"><option value="All">All Momentum</option><option value="Strong">Strong</option><option value="Moderate">Moderate</option></select></label>
            <button class="filter-btn" onclick="fetchPullbacks(true)">↻ Refresh</button>
          </div>
          <div id="pb-status" style="font-size:.78rem;margin-bottom:10px;color:var(--muted)">Waiting for scan...</div>
          <div class="table-container" style="min-height:300px;max-height:calc(100vh - 350px)">
            <table><thead><tr><th>Stock</th><th>Type</th><th>Signal</th><th>Pullback IST</th><th>Momentum</th><th>Trigger ₹</th><th>Stop ₹</th><th>Target ₹</th><th>Depth</th><th>Count</th><th>Sector</th><th>Alignment</th><th>VWAP</th></tr></thead>
            <tbody id="pb-tbody"><tr><td colspan="13">Open scanner to load results</td></tr></tbody></table>
          </div>
        </div>
      </div>

      <!-- ================= WATCHLIST VIEW ================= -->
      <div id="view-watchlist" style="display: none;">
        <div class="panel">
          <h3 style="font-size: 1.15rem; font-weight: 700; color: var(--strong-text); margin-bottom: 0.5rem;">⭐ My Custom Watchlist</h3>
          <p style="font-size: 0.75rem; color: var(--muted); margin-bottom: 1.5rem;">Quick tracking of your bookmarked stocks across market sessions.</p>
          <div class="table-container" style="max-height: calc(100vh - 280px); min-height: 400px;">
            <table>
              <thead>
                <tr>
                  <th style="width: 35px; text-align: center;">⭐</th>
                  <th>Symbol</th>
                  <th>LTP (₹)</th>
                  <th>Chg %</th>
                  <th>Volume</th>
                  <th>Buildup</th>
                  <th>Momentum</th>
                  <th>Sector</th>
                </tr>
              </thead>
              <tbody id="watchlist-tbody">
                <tr><td colspan="8" style="text-align:center; padding:3rem; color:var(--muted);">No stocks in watchlist yet. Click the star icon (☆) on any stock in the screener to bookmark it.</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <!-- ================= SECTOR VIEW ================= -->
      <div id="view-sec" style="display: none;">
        <div class="panel" style="background: transparent; border: none; padding: 0; box-shadow: none;">
          <div style="font-size: 0.75rem; color: var(--muted); margin-bottom: 1.5rem; display: flex; flex-wrap: wrap; gap: 1.5rem; background: var(--input-bg); padding: 0.8rem 1rem; border-radius: 8px;">
            <span>📊 Market Breadth: <strong style="color:var(--green);" id="breadth-adv">--</strong> Adv / <strong style="color:var(--red);" id="breadth-dec">--</strong> Dec</span>
            <span>📦 Total Volume: <strong style="color:var(--strong-text);" id="breadth-vol">--</strong></span>
          </div>
          <div class="sector-side-by-side">
            <div class="panel">
              <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.8rem;">
                <div class="sec-section-title" id="heatmap-section-header">🟩 Sector Heatmap</div>
                <button class="filter-btn" id="reset-heatmap-btn" onclick="selectedHeatmapSector=null; renderSectors();" style="display: none; background: rgba(243, 156, 18, 0.15); color: var(--primary); padding: 0.3rem 0.6rem; font-size: 0.7rem;">⬅ Back to Sectors</button>
              </div>
              <div id="sec-heatmap-section" class="sector-treemap-grid" style="max-height: 520px; overflow-y: auto; margin-top: 1rem;"><div style="color: var(--muted);">Loading Heatmap...</div></div>
            </div>
            <div class="panel">
              <div class="sec-section-title">📊 PERFORMANCE RANKINGS</div>
              <div class="ranking-list-col" id="sec-bars-section" style="max-height: 520px; overflow-y: auto; margin-top: 1rem;"><div style="color: var(--muted);">Loading Rankings...</div></div>
            </div>
          </div>
          <section class="panel" aria-labelledby="about-sector-heatmap-title" style="margin-top:1.25rem;padding:1.5rem;background:linear-gradient(135deg,var(--panel),var(--input-bg));border:1px solid var(--border);">
            <div style="display:flex;align-items:center;gap:.65rem;margin-bottom:.7rem;">
              <span style="color:var(--primary);font-size:1.15rem;">▦</span>
              <h3 id="about-sector-heatmap-title" style="margin:0;color:var(--strong-text);font-size:1.05rem;">About Sector Heatmap</h3>
            </div>
            <p style="color:var(--muted);font-size:.83rem;line-height:1.8;margin:0 0 1rem;max-width:950px;">The Sector Heatmap gives you a quick visual overview of market strength and weakness across stock-market sectors. Each tile shows the sector's average percentage price change for the stocks currently included in your selected market universe.</p>
            <div class="sfp-heatmap-info-grid">
              <div class="sfp-heatmap-info-item"><strong><span style="color:var(--green);">●</span> Green — Positive Momentum</strong><p>Sectors with a positive average price change. A stronger reading can help you identify areas showing relative buying interest.</p></div>
              <div class="sfp-heatmap-info-item"><strong><span style="color:var(--red);">●</span> Red — Negative Momentum</strong><p>Sectors with a negative average price change. Use these readings to spot weaker areas of the market.</p></div>
              <div class="sfp-heatmap-info-item"><strong><span style="color:var(--primary);">↗</span> Explore Individual Stocks</strong><p>Click any sector tile to see its constituent stocks, then use the performance rankings to compare sectors.</p></div>
            </div>
            <p style="color:var(--muted);font-size:.73rem;line-height:1.7;margin:1rem 0 0;border-top:1px solid var(--border);padding-top:.8rem;">Trading tip: Use sector strength as context alongside price action, volume, and demand/supply zones—not as a standalone buy or sell signal. Sector readings reflect the stocks available in the current data set.</p>
          </section>
        </div>
      </div>

      <!-- ================= DEMAND & SUPPLY ZONES VIEW ================= -->
      <div id="view-zones" style="display: none;">
        <div class="panel">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1.2rem; flex-wrap: wrap; gap: 10px;">
            <div>
              <h3 style="font-size: 1.15rem; font-weight: 700; color: var(--strong-text);">Institutional Demand & Supply Zones</h3>
              <p style="font-size: 0.72rem; color: var(--muted); margin-top: 3px;">Auto-scans past candles to detect unviolated Proximal and Distal levels.</p>
            </div>
            
            <div style="display: flex; gap: 10px; align-items: center; flex-wrap: wrap;">
              <button class="filter-btn" onclick="azOpen()">🔔 Auto Zone Alerts</button> <button class="filter-btn" onclick="customPriceOpen()">🔔 Custom Price Alert</button> <button class="filter-btn" onclick="historyOpen()">◷ Alerts History</button>
              <select id="zones-bias-filter" aria-label="Demand or Supply zones" onchange="renderZonesTable()" style="background:var(--panel);color:var(--strong-text);border:1px solid var(--border);border-radius:6px;padding:0.4rem 0.6rem;font-size:0.75rem;cursor:pointer;">
                <option value="ALL">Demand &amp; Supply</option>
                <option value="DEMAND">Demand Only</option>
                <option value="SUPPLY">Supply Only</option>
              </select>
              <select id="zones-pattern-filter" aria-label="Zone pattern" onchange="renderZonesTable()" style="background:var(--panel);color:var(--strong-text);border:1px solid var(--border);border-radius:6px;padding:0.4rem 0.6rem;font-size:0.75rem;cursor:pointer;">
                <option value="all">All Patterns</option>
                <option value="Rally-Base-Rally">Rally Base Rally (RBR)</option>
                <option value="Drop-Base-Rally">Drop Base Rally (DBR)</option>
                <option value="Rally-Base-Drop">Rally Base Drop (RBD)</option>
                <option value="Drop-Base-Drop">Drop Base Drop (DBD)</option>
                <option value="Drop-Rally">Drop Rally (DR)</option>
                <option value="Rally-Drop">Rally Drop (RD)</option>
              </select>
              <select id="zones-status-filter" aria-label="Fresh or Tested zones" onchange="renderZonesTable()" style="background:var(--panel);color:var(--strong-text);border:1px solid var(--border);border-radius:6px;padding:0.4rem 0.6rem;font-size:0.75rem;cursor:pointer;">
                <option value="all">All Statuses</option>
                <option value="fresh">Fresh Zones</option>
                <option value="tested">Tested Zones</option>
              </select>
              <select id="zones-cmp-distance" aria-label="Maximum distance from current market price" onchange="renderZonesTable()" style="background:var(--panel);color:var(--strong-text);border:1px solid var(--border);border-radius:6px;padding:0.4rem 0.6rem;font-size:0.75rem;cursor:pointer;">
                <option value="nearest">Nearest Zone / First from CMP</option>
                <option value="1">Within 1% of CMP</option>
                <option value="2">Within 2% of CMP</option>
                <option value="5">Within 5% of CMP</option>
                <option value="10">Within 10% of CMP</option>
                <option value="20">Within 20% of CMP</option>
                <option value="all" selected>All Zones</option>
              </select>
              <input type="text" id="zones-search" class="search-box mono" placeholder="🔍 SEARCH SYMBOL..." oninput="renderZonesTable()" style="width: 160px; padding: 0.4rem 0.8rem; font-size: 0.75rem;" />
              <div class="filter-wrapper" id="tf-buttons-wrapper">
                <button class="filter-btn active" id="tf-btn-day" onclick="fetchZones('day', this)">Daily</button>
                <button class="filter-btn" id="tf-btn-week" onclick="fetchZones('week', this)">Weekly</button>
                <button class="filter-btn" id="tf-btn-month" onclick="fetchZones('month', this)">Monthly</button>
                <button class="filter-btn" id="tf-btn-quarter" onclick="fetchZones('quarter', this)">Quarterly</button>
                <button class="filter-btn" id="tf-btn-halfyear" onclick="fetchZones('halfyear', this)">Half-Yearly</button>
              </div>
            </div>
          </div>

          <div class="table-container" style="max-height: calc(100vh - 280px); min-height: 400px;">
            <table>
              <thead>
                <tr>
                  <th>SYMBOL</th>
                  <th>BIAS</th>
                  <th>PATTERN</th>
                  <th>CURRENT PRICE</th>
                  <th>PROXIMAL LINE</th>
                  <th>DISTAL LINE</th>
                  <th>ZONE STATUS</th>
                  <th>ACTION</th>
                </tr>
              </thead>
              <tbody id="zones-tbody">
                <tr><td colspan="8" style="text-align:center; padding:3rem; color:var(--muted);">Select a timeframe to scan zones...</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </main>

    <!-- Mobile Bottom Navigation Bar -->
    <nav class="bottom-nav">
      <button class="bnav-btn active" id="bnav-scr" onclick="sfpNavigate('stocks')"><span class="icon">📊</span><span>Screener</span></button>
      <button class="bnav-btn" id="bnav-sec" onclick="switchTab('sec')"><span class="icon">🥧</span><span>Sectors</span></button>
      <button class="bnav-btn" id="bnav-zones" onclick="switchTab('zones')"><span class="icon">🎯</span><span>Zones</span></button>
      <button class="bnav-btn" id="bnav-watchlist" onclick="switchTab('watchlist')"><span class="icon">⭐</span><span>Watchlist</span></button>
    </nav>
  </div>

  <!-- Smart Position Sizing & R:R Calculator Modal -->
  <div id="rr-calculator-modal" class="sidebar-overlay" style="display: none; align-items: center; justify-content: center; z-index: 2000;">
    <div class="panel" style="width: 440px; background: var(--sidebar-bg) !important; border: 1px solid var(--primary); position: relative;">
      <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: var(--glass-border); padding-bottom: 10px; margin-bottom: 15px;">
        <h3 style="font-size: 0.95rem; color: var(--primary);">🎯 Smart Position Sizing & R:R Calculator</h3>
        <button onclick="closeRRCalculator()" style="background: transparent; border: none; color: var(--muted); font-size: 1.2rem; cursor: pointer;">✕</button>
      </div>
      
      <div style="display: flex; flex-direction: column; gap: 12px; font-size: 0.8rem;">
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span style="color: var(--muted);">Symbol & Bias:</span>
          <div style="display: flex; align-items: center; gap: 6px;">
            <strong id="calc-symbol" class="mono" style="color: var(--strong-text);">--</strong>
            <div style="display: flex; gap: 4px;" id="bias-toggle-group">
              <button class="filter-btn active" id="bias-long-btn" style="padding: 2px 8px; font-size: 0.65rem;" onclick="setTradeBias('DEMAND')">LONG</button>
              <button class="filter-btn" id="bias-short-btn" style="padding: 2px 8px; font-size: 0.65rem;" onclick="setTradeBias('SUPPLY')">SHORT</button>
            </div>
          </div>
        </div>

        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span style="color: var(--muted);">Entry Price ($P_{entry}$):</span>
          <input type="number" id="calc-entry-input" class="search-box mono" style="width: 140px; padding: 4px 8px; text-align: right;" oninput="recalculateTradeMetrics()" />
        </div>

        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span style="color: var(--muted);">Stop-Loss Points ($P_{sl}$ pts):</span>
          <input type="number" id="calc-sl-pts" class="search-box mono" value="15" style="width: 140px; padding: 4px 8px; text-align: right;" oninput="recalculateTradeMetrics()" />
        </div>

        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span style="color: var(--muted);">Total Risk Capital ($Risk_{total}$):</span>
          <input type="number" id="calc-max-risk" class="search-box mono" value="2000" style="width: 140px; padding: 4px 8px; text-align: right;" oninput="recalculateTradeMetrics()" />
        </div>

        <div style="background: var(--input-bg); padding: 12px; border-radius: 8px; border: var(--glass-border); margin-top: 4px;">
          <div style="display: flex; justify-content: space-between; margin-bottom: 6px;">
            <span style="color: var(--muted);">Calculated Stop-Loss Price:</span>
            <strong id="calc-sl-price" class="mono val-down">₹0.00</strong>
          </div>
          <div style="display: flex; justify-content: space-between; margin-bottom: 6px;">
            <span style="color: var(--muted);">Risk Per Share:</span>
            <strong id="calc-risk-per-share" class="mono" style="color: var(--strong-text);">₹0.00</strong>
          </div>
          <div style="display: flex; justify-content: space-between; margin-bottom: 6px; border-top: var(--glass-border); padding-top: 6px;">
            <span style="color: var(--strong-text); font-weight: 700;">Trade Quantity (Shares):</span>
            <strong id="calc-qty" class="mono" style="color: var(--primary); font-size: 0.95rem;">0 Shares</strong>
          </div>
          <div style="display: flex; justify-content: space-between; margin-bottom: 6px;">
            <span style="color: var(--muted);">Total Investment Value:</span>
            <strong id="calc-total-inv" class="mono" style="color: var(--strong-text);">₹0.00</strong>
          </div>
          <div style="display: flex; justify-content: space-between; margin-bottom: 6px; border-top: var(--glass-border); padding-top: 6px;">
            <span style="color: var(--muted);">Target 1:2 (Reward):</span>
            <strong id="calc-t2" class="mono val-up">₹0.00</strong>
          </div>
          <div style="display: flex; justify-content: space-between;">
            <span style="color: var(--muted);">Target 1:3 (Reward):</span>
            <strong id="calc-t3" class="mono val-up">₹0.00</strong>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script>
    let currentTab = 'scr', currentFilter = 'VOL_SHOCKER', currentUniverse = 'FO', currentZoneTF = 'day';
    let marketStocks = [], sectorsData = [], rawZonesData = [];
    let watchlistSymbols = new Set();
    let selectedHeatmapSector = null;
    let autoRefreshInterval = null, tickerInterval = null, fetchRequestId = 0;
    let sortColumn = 'pricePct', sortDirection = 'desc';
    let activeTradeData = {};

    // Official company website favicons. Unknown symbols retain the initials badge.
    // Using explicit symbol-to-domain mappings prevents incorrect company logos.

    function getStockLogoUrl(symbol) {
      const key = String(symbol || '').trim().toUpperCase();
      return key ? `/api/company-logo/${encodeURIComponent(key)}` : '';
    }

    function createStockLogoMarkup(symbol) {
      const safeSymbol = String(symbol || '').replace(/[^A-Za-z0-9&._-]/g, '');
      const initials = safeSymbol.slice(0, 3).toUpperCase();
      const badge = `<span class="tile-logo-badge" aria-hidden="true">${initials}</span>`;
      const url = getStockLogoUrl(symbol);
      if (!url) return badge;
      // Display the initials until a real image successfully loads.
      return `<span class="tile-logo-shell">${badge}<img src="${url}" class="tile-logo" alt="${safeSymbol} logo" loading="lazy" decoding="async" referrerpolicy="no-referrer" onload="this.classList.add('tile-logo-ready')" onerror="this.remove()"></span>`;
    }

    document.addEventListener("DOMContentLoaded", () => {
      applySfpTheme(localStorage.getItem('theme') || 'dark');
      try { toggleCompactMode(localStorage.getItem('sfp_compact_view') === '1'); } catch(e) { toggleCompactMode(false); }
      loadWatchlistFromStorage();
      fetchTickerBar(); fetchData(); startIntervals(); fetchSmartORBSignals();
    });

    function loadWatchlistFromStorage() {
      try {
        const saved = localStorage.getItem('stock_finder_watchlist');
        watchlistSymbols = saved ? new Set(JSON.parse(saved)) : new Set();
      } catch (e) { watchlistSymbols = new Set(); }
    }

    function toggleWatchlist(symbol) {
      symbol = symbol.toUpperCase();
      if (watchlistSymbols.has(symbol)) watchlistSymbols.delete(symbol);
      else watchlistSymbols.add(symbol);
      try { localStorage.setItem('stock_finder_watchlist', JSON.stringify(Array.from(watchlistSymbols))); } catch (e) {}
      renderTable();
      if (currentTab === 'watchlist') renderWatchlistTable();
    }

    async function fetchSmartORBSignals(forceRefresh = false) {
      const container = document.getElementById('smart-orb-container');
      const btn = document.getElementById('smart-orb-refresh-btn');
      if (btn && btn.disabled) return;
      if (btn && forceRefresh) { btn.disabled = true; btn.textContent = '⏳ Refreshing...'; }
      try {
        const res = await fetch(`/api/smart-orb?refresh=${forceRefresh ? '1' : '0'}&_t=${Date.now()}`, { cache: 'no-store' });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = await res.json();
        if (json.status !== 'success') throw new Error(json.message || 'Unable to refresh signals');
        if (json.status === 'success' && json.data && json.data.length > 0) {
          container.innerHTML = json.data.map(s => `
            <div style="background: var(--input-bg); padding: 0.8rem; border-radius: 8px; border: var(--glass-border);">
              <div style="display: flex; justify-content: space-between; font-weight: 700;">
                <a href="https://in.tradingview.com/chart/?symbol=NSE%3A${s.symbol}" target="_blank" class="stock-link">${s.symbol}</a>${sfpNewsBadge(s.symbol)}
                <span class="badge ${s.bias && s.bias.includes('BULLISH') ? 'badge-green' : 'badge-red'}">${s.bias}</span>
            </div>
              <div style="font-size: 0.75rem; color: var(--muted); margin-top: 4px;">Sector: ${s.sector || 'N/A'} | LTP: ₹${s.ltp || '0.00'}</div>
              <div style="font-size: 0.7rem; color: var(--primary); margin-top: 4px;">${s.reason}</div>
            </div>
          `).join('');
        } else {
          container.innerHTML = `<div style="color: var(--muted); font-size: 0.8rem;">No matching ORB setups found.</div>`;
        }
      } catch (e) { container.innerHTML = `<div style="color: var(--red); font-size: 0.8rem;">⚠️ Failed to load ORB data: ${String(e.message || e).replace(/[<>&"']/g, '')}</div>`; }
      finally { if (btn && forceRefresh) { btn.disabled = false; btn.textContent = '🔄 Refresh'; } }
    }

    function setThemeDrawer(open) {
      const control=document.getElementById('theme-control'), arrow=document.getElementById('theme-arrow'), swatches=document.getElementById('theme-swatches');
      if(!control || !arrow || !swatches) return;
      if(!open && swatches.contains(document.activeElement)) arrow.focus();
      control.classList.toggle('expanded',open);
      arrow.setAttribute('aria-expanded',String(open));
      arrow.setAttribute('aria-label',open?'Hide color options':'Show color options');
      swatches.inert=!open;
    }
    document.addEventListener('keydown',e=>{if(e.key==='Escape')setThemeDrawer(false)});
    document.addEventListener('click',e=>{if(!e.target.closest('#theme-control'))setThemeDrawer(false)});
    function applySfpTheme(theme) {
      const valid = ['dark','light','ocean','amoled'];
      theme = valid.includes(theme) ? theme : 'dark';
      document.documentElement.setAttribute('data-theme', theme);
      localStorage.setItem('theme', theme);
      document.querySelectorAll('#theme-swatches .theme-swatch').forEach(btn => btn.setAttribute('aria-pressed', String(btn.dataset.mode === theme)));
    }
    function toggleThemeBtn() {
      applySfpTheme(document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light');
    }

    function toggleSidebar() {
      const sb = document.getElementById('app-sidebar'), ov = document.getElementById('sidebar-overlay');
      if (window.innerWidth <= 1024) { sb.classList.toggle('open'); ov.classList.toggle('show'); }
      else { sb.classList.toggle('collapsed'); }
    }


    let pbData=[],pbPolling=null;
    function openPullbackScanner(){switchTab('pullback');fetchPullbacks();}
    async function fetchPullbacks(force=false){
      if(pbPolling){clearTimeout(pbPolling);pbPolling=null;}
      const tf=document.getElementById('pb-tf').value;
      const status=document.getElementById('pb-status');
      status.textContent='Scanning  '+tf+'-minute candles and sector indices...';
      try{
        const response=await fetch('/api/pullback-scanner?tf='+tf+(force?'&refresh=1':'')+'&_t='+Date.now(),{cache:'no-store'});
        const result=await response.json();
        if(!response.ok||result.status!=='success')throw new Error(result.message||'Scanner unavailable');
        pbData=result.data||[];
        status.textContent=result.done?(result.message?('Scan error: '+result.message):('Scan complete • '+result.completed+' checked • '+pbData.length+' qualified')):((result.stage||'Scanning')+' • '+result.completed+(result.total?' / '+result.total:'')+' checked • '+pbData.length+' qualified');
        const reasons=result.diagnostics?.rejections||{};
        if(Object.keys(reasons).length) status.textContent+=' • '+Object.entries(reasons).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' | ');
        renderPullbacks();
        if(!result.done&&currentTab==='pullback')pbPolling=setTimeout(fetchPullbacks,3500);
      }catch(e){status.textContent='Scan error: '+e.message;}
    }
    function renderPullbacks(){
      const dir=document.getElementById('pb-direction').value;
      const momentum=document.getElementById('pb-momentum').value;
      const pattern=document.getElementById('pb-pattern').value;
      const list=pbData.filter(x=>(dir==='All'||x.direction===dir)&&(momentum==='All'||x.momentum===momentum)&&(pattern==='All'||x.pattern===pattern));
      const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      document.getElementById('pb-tbody').innerHTML=list.length?list.map(x=>`<tr>
        <td><a class="stock-link" target="_blank" rel="noopener" href="https://in.tradingview.com/chart/?symbol=NSE%3A${encodeURIComponent(x.symbol)}">${esc(x.symbol)}</a></td>
        <td>${esc(x.pattern)}</td>
        <td><span class="badge ${x.direction==='Bullish'?'badge-green':'badge-red'}">${esc(x.direction)} ${esc(x.state)}</span></td>
        <td>${esc(x.sessionDate)} ${esc(x.time)}</td><td>${esc(x.momentum)}</td>
        <td>₹${esc(x.triggerPrice)}</td><td>₹${esc(x.stopPrice)}</td><td>₹${esc(x.targetPrice)}</td><td>${esc(x.depth)}%</td><td>${esc(x.pullbackNumber)}</td>
        <td>${esc(x.sector)}</td><td>${esc(x.alignment)}</td><td>${esc(x.vwap)}</td>
      </tr>`).join(''):'<tr><td colspan="13" style="text-align:center;padding:2rem">No qualified pullbacks yet (or scan in progress).</td></tr>';
    }

    function sfpHighlightSidebar(tab) {
      const normalized = tab === 'scr' ? 'stocks' : tab;
      document.querySelectorAll('.sidebar-nav [data-sfp-side]').forEach(btn => {
        const active = btn.dataset.sfpSide === normalized;
        btn.classList.toggle('active', active);
        if (active) btn.setAttribute('aria-current', 'page');
        else btn.removeAttribute('aria-current');
      });
    }
    function sfpNavigate(tab) {
      if (['overview','stocks','movers'].includes(tab)) {
        switchTab('scr');
        document.querySelectorAll('#view-scr .sfp-workspace').forEach(p => {
          p.hidden = p.id !== 'sfp-pane-' + tab;
        });
      } else if (tab === 'pullback') {
        if (typeof openPullbackScanner === 'function') openPullbackScanner();
        else switchTab('pullback');
      } else {
        switchTab(tab);
      }
      document.querySelectorAll('.sfp-main-tab').forEach(btn => {
        const active = btn.dataset.sfpTab === tab;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-current', active ? 'page' : 'false');
      });
      sfpHighlightSidebar(tab);
      const main = document.querySelector('.main-wrapper main');
      if (main) main.scrollTop = 0;
    }
    function switchTab(tab) {
      currentTab = tab;
      if (typeof sfpHighlightSidebar === "function") sfpHighlightSidebar(tab);
      document.querySelectorAll('.sfp-main-tab').forEach(btn => btn.classList.toggle('is-active', btn.dataset.sfpTab === (tab === 'scr' ? 'stocks' : tab)));
      ['scr', 'sec', 'zones', 'watchlist', 'pullback'].forEach(t => {
        const btn = document.getElementById(`btn-${t}`), bnav = document.getElementById(`bnav-${t}`), view = document.getElementById(`view-${t}`);
        if(btn) btn.classList.toggle('active', t === tab);
        if(bnav) bnav.classList.toggle('active', t === tab);
        if(view) { view.style.display = t === tab ? 'block' : 'none'; if (t === tab) { view.classList.remove('sf-view-enter'); void view.offsetWidth; view.classList.add('sf-view-enter'); } }
      });
      if (tab === 'sec') { sfShowTabTransition('sec'); setTimeout(() => { sfpUpdateIntelligence();
        if (currentTab === 'sec') renderSectors(); }, 650); }
      if (tab === 'watchlist') { sfShowTabTransition('watchlist'); setTimeout(() => { if (currentTab === 'watchlist') renderWatchlistTable(); }, 650); }
      if (tab === 'zones') fetchZones(currentZoneTF, document.getElementById(`tf-btn-${currentZoneTF}`));
    }

    function toggleCompactMode(c) {
      document.body.classList.toggle('sfp-compact', Boolean(c));
      document.querySelectorAll('.table-container').forEach(tc => tc.classList.toggle('compact', Boolean(c)));
      const toggle = document.getElementById('compact-toggle');
      if (toggle) toggle.checked = Boolean(c);
      try { localStorage.setItem('sfp_compact_view', c ? '1' : '0'); } catch(e) {}
    }
    function toggleAutoRefresh(c) { c ? startIntervals() : stopIntervals(); }
    function startIntervals() { if (!autoRefreshInterval) autoRefreshInterval = setInterval(fetchData, 60000); if (!tickerInterval) tickerInterval = setInterval(fetchTickerBar, 30000); }
    function stopIntervals() { clearInterval(autoRefreshInterval); clearInterval(tickerInterval); autoRefreshInterval = null; tickerInterval = null; }

    async function switchUniverse(type) {
      currentUniverse = type;
      marketStocks = []; sectorsData = []; rawZonesData = [];
      selectedHeatmapSector = null;
      await fetchData(); fetchTickerBar();
      if (currentTab === 'zones') fetchZones(currentZoneTF);
    }

    async function fetchTickerBar() {
      try {
        const res = await fetch(`/api/ticker-bar?universe=${encodeURIComponent(currentUniverse)}&_t=${Date.now()}`, { cache: 'no-store' });
        const json = await res.json();
        if(json.status === 'success' && json.data.length > 0) {
          const track = document.getElementById('tickerTrack');
          const html = json.data.map(item => `
            <div class="ticker-item">
              <span class="ticker-symbol">${item.symbol}</span>
              <span class="ticker-price">${item.price ? '₹' + item.price : ''}</span>
              <span class="ticker-change ${item.isPositive ? 'positive' : 'negative'}">${item.change}</span>
            </div>
          `).join('');
          track.innerHTML = html + html;
        }
      } catch(e) {}
    }

    let sfpOiPolling = false;
    async function sfpRefreshOI() {
      if (sfpOiPolling || !marketStocks.length) return;
      sfpOiPolling = true;
      const universe = currentUniverse;
      try {
        const res = await fetch('/api/oi-snapshot', {cache:'no-store'});
        const payload = await res.json();
        if (universe !== currentUniverse || payload.status !== 'success' || !payload.count) return;
        const fields = ['oi','prevOi','oiContract','oiExpiry','prevOiSource','oiSource','oiPct','futuresLtp','futuresPrevClose','futuresPricePct','previousSessionDate','buildup'];
        for (const stock of marketStocks) {
          const info = payload.data[String(stock.symbol).trim().toUpperCase()];
          if (!info) continue;
          for (const key of fields) stock[key] = info[key] ?? null;
          stock.oiVerified = info.oiPct != null && info.futuresPricePct != null;
        }
        updateKPIs(marketStocks); renderTable(); sfpUpdateIntelligence();
        if (currentTab === 'watchlist') renderWatchlistTable();
      } catch(e) { console.warn('OI snapshot unavailable'); }
      finally { sfpOiPolling = false; }
    }
    setInterval(sfpRefreshOI, 5000);

    async function fetchData() {
      const reqId = ++fetchRequestId, reqUniv = currentUniverse;
      try {
        const valid = () => reqId === fetchRequestId && reqUniv === currentUniverse;
        const stockTask = (async () => {
        const res1 = await fetch(`/api/screener?filter=ALL&universe=${encodeURIComponent(reqUniv)}&_t=${Date.now()}`, {cache:'no-store'});
        const d1 = await res1.json();
        if (!valid()) return;
        if (d1.status !== 'success') { const status=document.getElementById('sfp-feed-status'); if(status) status.textContent = d1.message || 'Market data temporarily unavailable. Retry shortly.'; }
        if (d1.status === 'success') {
          sfDataEverLoaded = true;
          marketStocks = d1.data || [];
          document.getElementById('clock').innerText = d1.timestamp || '--:--:--';
          updateKPIs(marketStocks); renderMovers(d1.topGainers, d1.topLosers); renderTable(); sfpUpdateIntelligence();
          if (currentTab === 'watchlist') renderWatchlistTable();
          sfpRefreshOI();
        }
        })();
        const sectorTask = (async () => {
        const res2 = await fetch(`/api/sectors?universe=${encodeURIComponent(reqUniv)}&_t=${Date.now()}`, {cache:'no-store'});
        const d2 = await res2.json();
        if (!valid()) return;
        if (d2.status === 'success') {
          sectorsData = d2.data || [];
          sfpUpdateIntelligence();
          if (d2.marketBreadth) {
            document.getElementById('breadth-adv').innerText = d2.marketBreadth.advances;
            document.getElementById('breadth-dec').innerText = d2.marketBreadth.declines;
            document.getElementById('breadth-vol').innerText = Number(d2.marketBreadth.totalVolume).toLocaleString('en-IN');
            updateMarketPulseMeter(d2.marketBreadth, marketStocks);
          }
        }
        if (currentTab === 'sec') renderSectors();
        })();
        const results = await Promise.allSettled([stockTask, sectorTask]);
        if (valid() && results.some(r => r.status === 'rejected')) throw new Error('Partial feed failure');
      } catch(e) { const status=document.getElementById('sfp-feed-status'); if(status) status.textContent='Unable to refresh stock data. Existing values may be stale.'; }
    }

    function updateMarketPulseMeter(breadth, stocks) {
      if (!document.getElementById("pulse-status-text")) return;
      if (!breadth || !stocks || stocks.length === 0) return;
      const adv = breadth.advances || 0;
      const dec = breadth.declines || 0;
      const total = adv + dec || 1;
      const breadthScore = (adv / total) * 50;
      const positiveStocks = stocks.filter(s => (s.pricePct || 0) > 0).length;
      const momentumScore = (positiveStocks / stocks.length) * 50;
      const finalScore = Math.round(breadthScore + momentumScore);

      let statusText = "NEUTRAL", statusColor = "var(--primary)", descText = "Balanced market conditions";
      if (finalScore >= 75) {
        statusText = `EXTREME GREED (${finalScore}/100)`; statusColor = "var(--green)"; descText = "Aggressive bullish participation";
      } else if (finalScore >= 55) {
        statusText = `BULLISH (${finalScore}/100)`; statusColor = "var(--green)"; descText = "Strong buying momentum across sectors";
      } else if (finalScore <= 25) {
        statusText = `EXTREME FEAR (${finalScore}/100)`; statusColor = "var(--red)"; descText = "Heavy selling pressure / panic";
      } else if (finalScore <= 45) {
        statusText = `BEARISH (${finalScore}/100)`; statusColor = "var(--red)"; descText = "Weak breadth and downward pressure";
      }

      const statusEl = document.getElementById('pulse-status-text');
      const barEl = document.getElementById('pulse-meter-bar');
      const descEl = document.getElementById('pulse-desc');
      if (statusEl) { statusEl.innerText = statusText; statusEl.style.color = statusColor; }
      if (barEl) { barEl.style.width = finalScore + '%'; }
      if (descEl) { descEl.innerText = descText; }
    }

    function updateKPIs(stocks) {
      let c = {'Long Buildup':0, 'Short Buildup':0, 'Short Covering':0, 'Long Unwinding':0};
      (stocks || []).forEach(s => { if(c[s.buildup] !== undefined) c[s.buildup]++; });
      document.getElementById('k-lb').innerText = c['Long Buildup'];
      document.getElementById('k-sb').innerText = c['Short Buildup'];
      document.getElementById('k-sc').innerText = c['Short Covering'];
      document.getElementById('k-lu').innerText = c['Long Unwinding'];
    }

    function sfpRenderMoverRows() { /* Compatibility: movers render via renderMovers */ }
    function renderMovers(g, l) {
      const safe = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      const money = v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v)) ? '₹' + Number(v).toLocaleString('en-IN', {minimumFractionDigits:2, maximumFractionDigits:2}) : '—';
      const renderSide = (items, direction, id) => {
        const list = (Array.isArray(items) ? items : []).filter(s => s && Number.isFinite(Number(s.pricePct)) && (direction === 'up' ? Number(s.pricePct) > 0 : Number(s.pricePct) < 0))
          .sort((a,b) => direction === 'up' ? Number(b.pricePct)-Number(a.pricePct) : Number(a.pricePct)-Number(b.pricePct)).slice(0,20);
        const tbody = document.getElementById(id);
        if (!tbody) return;
        tbody.innerHTML = list.length ? list.map(s => {
          const symbol = String(s.symbol || '').toUpperCase().replace(/[^A-Z0-9_.-]/g,'');
          const pct = Number(s.pricePct);
          const mult = Number(s.volMultiplier);
          const volume = Number.isFinite(mult) && mult > 0 ? mult.toFixed(1) + '×' : '—';
          return `<tr><td><div class="sfpm-dual-stock"><a class="stock-link" href="https://in.tradingview.com/chart/?symbol=NSE%3A${encodeURIComponent(symbol)}" target="_blank" rel="noopener noreferrer">${safe(symbol)}</a>${typeof sfpNewsBadge === 'function' ? sfpNewsBadge(symbol) : ''}</div><small>${safe(s.sector || 'Sector unavailable')}</small></td><td class="sfpm-num">${money(s.ltp)}</td><td class="sfpm-num">${volume}</td><td class="sfpm-num sfpm-dual-change">${pct>0?'+':''}${pct.toFixed(2)}%</td></tr>`;
        }).join('') : `<tr><td colspan="4" class="sfpm-empty">No ${direction === 'up' ? 'rising' : 'falling'} stocks in current feed</td></tr>`;
        const count = document.getElementById(direction === 'up' ? 'sfpm-up-count' : 'sfpm-down-count');
        if (count) count.textContent = list.length + ' stocks';
      };
      renderSide(g, 'up', 'sfpm-up-rows');
      renderSide(l, 'down', 'sfpm-down-rows');
    }

    function toggleSort(col) {
      if (sortColumn === col) sortDirection = sortDirection === 'desc' ? 'asc' : 'desc';
      else { sortColumn = col; sortDirection = 'desc'; }
      renderTable();
    }

    function renderTable() {
      const search = document.getElementById('search').value.toLowerCase();
      let filtered = [...marketStocks];
      if (currentFilter === 'OPEN=LOW') filtered = filtered.filter(s => s.candleTag === 'OPEN=LOW');
      else if (currentFilter === 'OPEN=HIGH') filtered = filtered.filter(s => s.candleTag === 'OPEN=HIGH');
      else if (currentFilter === 'VOL_SHOCKER') filtered = filtered.filter(s => (s.volMultiplier || 0) >= 1.5);
      else if (currentFilter !== 'ALL') filtered = filtered.filter(s => s.buildup === currentFilter);

      if (search) filtered = filtered.filter(s => s.symbol.toLowerCase().includes(search) || s.name.toLowerCase().includes(search));

      filtered.sort((a, b) => {
        let vA = a[sortColumn], vB = b[sortColumn];
        if (typeof vA === 'string') return sortDirection === 'asc' ? vA.localeCompare(vB) : vB.localeCompare(vA);
        return sortDirection === 'asc' ? Number(vA || 0) - Number(vB || 0) : Number(vB || 0) - Number(vA || 0);
      });

      const tbody = document.getElementById('tbody');
      if (!filtered.length) { tbody.innerHTML = `<tr><td colspan="10" style="text-align:center; padding:3rem; color:var(--muted);">No matching stocks found.</td></tr>`; return; }

      tbody.innerHTML = filtered.map(s => {
        const isStarred = watchlistSymbols.has(s.symbol.toUpperCase());
        const defaultBias = s.pricePct >= 0 ? 'DEMAND' : 'SUPPLY';
        const defaultSLPts = Math.max(5, Number(s.ltp * 0.01).toFixed(1));
        
        return `
          <tr>
            <td style="text-align: center;"><button class="watchlist-btn ${isStarred ? 'starred' : ''}" onclick="toggleWatchlist('${s.symbol}')">${isStarred ? '★' : '☆'}</button></td>
            <td>
              <span class="live-pulse-dot" style="background-color: ${s.pricePct >= 0 ? 'var(--green)' : 'var(--red)'};"></span>
              <a href="https://in.tradingview.com/chart/?symbol=NSE%3A${s.symbol}" target="_blank" class="stock-link">${s.symbol}</a>${sfpNewsBadge(s.symbol)}
              ${s.candleTag === 'OPEN=LOW' ? '<span class="badge badge-green">OPEN=LOW</span>' : s.candleTag === 'OPEN=HIGH' ? '<span class="badge badge-red">OPEN=HIGH</span>' : ''}
              <div style="font-size:0.65rem; color:var(--muted);">${s.sector || ''}</div>
            </td>
            <td style="font-weight:600;">₹${Number(s.ltp || 0).toFixed(2)}</td>
            <td class="${s.pricePct >= 0 ? 'val-up' : 'val-down'}">${s.pricePct > 0 ? '+' : ''}${s.pricePct}%</td>
            <td style="color:var(--muted);">${Number(s.volume || 0).toLocaleString('en-IN')}</td>
            <td class="${s.oiPct >= 0 ? 'val-up' : 'val-down'}">${s.oiPct != null && Number.isFinite(Number(s.oiPct)) ? (s.oiPct > 0 ? '+' : '') + Number(s.oiPct).toFixed(2) + '%' : (s.oi != null ? 'OI '+Number(s.oi).toLocaleString('en-IN') : '—')}</td>
            <td><span class="badge ${s.buildup === 'Long Buildup' ? 'badge-green' : s.buildup === 'Short Buildup' ? 'badge-red' : 'badge-blue'}">${s.buildup || 'CASH'}</span></td>
            <td style="color:var(--primary); font-weight:600;">${Number(s.momentumScore || 0).toFixed(1)}</td>
            <td><canvas class="sparkline-canvas" width="90" height="28" data-prices='${JSON.stringify(s.sparkline || [])}' data-change='${s.pricePct}'></canvas></td>
            <td>
              <button class="filter-btn" style="padding: 4px 10px; font-size: 0.7rem; background: rgba(243,156,18,0.15); color: var(--primary); border: 1px solid rgba(243,156,18,0.3);" onclick="openRRCalculator('${s.symbol}', ${s.ltp}, ${defaultSLPts}, '${defaultBias}')">🎯 R:R</button>
            </td>
          </tr>
        `;
      }).join('');
      drawSparklines();
    }

    function renderWatchlistTable() {
      const tbody = document.getElementById('watchlist-tbody');
      const watchStocks = marketStocks.filter(s => watchlistSymbols.has(s.symbol.toUpperCase()));
      if (!watchStocks.length) {
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; padding:3rem; color:var(--muted);">No stocks in watchlist yet. Click the star icon (☆) on any stock in the screener to bookmark it.</td></tr>`;
        return;
      }
      tbody.innerHTML = watchStocks.map(s => `
        <tr>
          <td style="text-align: center;"><button class="watchlist-btn starred" onclick="toggleWatchlist('${s.symbol}')">★</button></td>
          <td><a href="https://in.tradingview.com/chart/?symbol=NSE%3A${s.symbol}" target="_blank" class="stock-link">${s.symbol}</a>${sfpNewsBadge(s.symbol)}<div style="font-size:0.65rem; color:var(--muted);">${s.sector || ''}</div></td>
          <td style="font-weight:600;">₹${Number(s.ltp || 0).toFixed(2)}</td>
          <td class="${s.pricePct >= 0 ? 'val-up' : 'val-down'}">${s.pricePct > 0 ? '+' : ''}${s.pricePct}%</td>
          <td style="color:var(--muted);">${Number(s.volume || 0).toLocaleString('en-IN')}</td>
          <td><span class="badge ${s.buildup === 'Long Buildup' ? 'badge-green' : 'badge-red'}">${s.buildup || 'CASH'}</span></td>
          <td style="color:var(--primary); font-weight:600;">${Number(s.momentumScore || 0).toFixed(1)}</td>
          <td><span style="font-size:0.75rem; color:var(--muted);">${s.sector || '-'}</span></td>
        </tr>
      `).join('');
    }

    function drawSparklines() {
      document.querySelectorAll('.sparkline-canvas').forEach(canvas => {
        const ctx = canvas.getContext('2d'), prices = JSON.parse(canvas.getAttribute('data-prices') || '[]');
        const isPositive = parseFloat(canvas.getAttribute('data-change') || '0') >= 0;
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        if (prices.length < 2) return;
        const min = Math.min(...prices), max = Math.max(...prices), range = max - min || 1;
        ctx.beginPath();
        prices.forEach((price, index) => {
          const x = 3 + (index / (prices.length - 1)) * (canvas.width - 6);
          const y = 3 + (canvas.height - 6) - ((price - min) / range) * (canvas.height - 6);
          if (index === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        });
        ctx.strokeStyle = isPositive ? '#2ecc71' : '#e74c3c';
        ctx.lineWidth = 1.8;
        ctx.stroke();
      });
    }

    function setFilter(flt, el) {
      currentFilter = flt;
      if (el) { document.querySelectorAll('#screener-filters .filter-btn').forEach(b => b.classList.remove('active')); el.classList.add('active'); }
      renderTable();
    }

    function filterHeatmapBySector(secName) {
      selectedHeatmapSector = secName;
      renderSectors();
    }

    function renderSectors() {
      if (!sectorsData.length) return;
      let sortedSectors = [...sectorsData].sort((a, b) => b.avgChange - a.avgChange);
      const maxChange = Math.max(...sortedSectors.map(s => Math.abs(s.avgChange || 0)), 1);
      // Select the strongest positive and negative sectors from CURRENT market data.
      // No fixed percentage threshold: ranks are recalculated on every render.
      const validSectors = sortedSectors.filter(s => Number.isFinite(Number(s.avgChange)));
      const topBullSector = validSectors.find(s => Number(s.avgChange) > 0)?.sector;
      const topBearSector = [...validSectors].reverse().find(s => Number(s.avgChange) < 0)?.sector;

      const heatmapContainer = document.getElementById('sec-heatmap-section');
      const headerTitle = document.getElementById('heatmap-section-header');
      const resetBtn = document.getElementById('reset-heatmap-btn');

      if (selectedHeatmapSector) {
        headerTitle.innerText = `STOCKS: ${selectedHeatmapSector}`;
        resetBtn.style.display = 'inline-block';
        let sectorStocks = marketStocks.filter(s => (s.sector || '').toUpperCase() === selectedHeatmapSector.toUpperCase());
        sectorStocks.sort((a, b) => (b.pricePct || 0) - (a.pricePct || 0));
        const validStocks = sectorStocks.filter(s => Number.isFinite(Number(s.pricePct)));
        const topBullStock = validStocks.find(s => Number(s.pricePct) > 0)?.symbol;
        const topBearStock = [...validStocks].reverse().find(s => Number(s.pricePct) < 0)?.symbol;

        heatmapContainer.innerHTML = sectorStocks.map(s => {
          const pct = Number(s.pricePct || 0);
          const tileTone = (pct < 0 ? 'heatmap-negative' : 'heatmap-positive') + ((pct > 0 && s.symbol === topBullStock) || (pct < 0 && s.symbol === topBearStock) ? ' heatmap-momentum' : '');
          const arrow = pct >= 0 ? '▲' : '▼';

          return `
            <a href="https://in.tradingview.com/chart/?symbol=NSE%3A${s.symbol}" target="_blank" class="treemap-tile ${tileTone}" style="flex: 1 1 110px;">
              ${createStockLogoMarkup(s.symbol)}
              <div class="tile-name">${s.symbol}</div>
              <div class="tile-change">${arrow} ${pct > 0 ? '+' : ''}${pct}%</div>
            </a>
          `;
        }).join('') || `<div style="color: var(--muted); padding: 1rem;">No stocks found.</div>`;
      } else {
        headerTitle.innerText = `🟩 Sector Heatmap`;
        resetBtn.style.display = 'none';

        heatmapContainer.innerHTML = sortedSectors.map(sec => {
          const avg = sec.avgChange || 0;
          const tileTone = (avg < 0 ? 'heatmap-negative' : 'heatmap-positive') + ((avg > 0 && sec.sector === topBullSector) || (avg < 0 && sec.sector === topBearSector) ? ' heatmap-momentum' : '');
          return `<div class="treemap-tile ${tileTone}" style="flex: 1 1 120px;" onclick="filterHeatmapBySector('${sec.sector}')"><div class="tile-name">${sec.sector}</div><div class="tile-change">${avg >= 0 ? '+' : ''}${avg.toFixed(2)}%</div></div>`;
        }).join('');
      }

      document.getElementById('sec-bars-section').innerHTML = sortedSectors.map(sec => {
        const isPos = sec.avgChange >= 0, widthPct = (Math.abs(sec.avgChange) / maxChange) * 48;
        const isSelected = selectedHeatmapSector && selectedHeatmapSector.toUpperCase() === sec.sector.toUpperCase();
        return `
          <div class="barchart-row ${isSelected ? 'selected' : ''}" onclick="filterHeatmapBySector('${sec.sector}')">
            <div class="barchart-label">${sec.sector}</div>
            <div class="barchart-track">
              <div class="barchart-bar-wrapper">
                <div class="barchart-center"></div>
                <div class="barchart-bar ${isPos ? 'pos' : 'neg'}" style="width: ${widthPct}%;"></div>
              </div>
            </div>
            <div class="barchart-val">${sec.avgChange > 0 ? '+' : ''}${sec.avgChange.toFixed(2)}%</div>
          </div>`;
      }).join('');
    }

    // Timeframe + universe cache: avoids repeated server scans during normal navigation.
    const zoneResponseCache = new Map();
    const ZONE_RESPONSE_TTL_MS = 10 * 60 * 1000;
    // Coincidence lookups are sequential to avoid saturating Upstox.
    const CONFLUENCE_TFS = ['day', 'week', 'month', 'quarter', 'halfyear'];
    const CONFLUENCE_NAMES = {day:'Daily', week:'Weekly', month:'Monthly', quarter:'Quarterly', halfyear:'Half-Yearly'};
    const confluenceCompleted = new Set();
    const confluenceUnavailable = new Set();
    const confluencePending = new Set();
    const confluenceRunning = new Set();
    function zoneOverlap(a,b) {
      if (a.symbol !== b.symbol || a.bias !== b.bias) return false;
      const aLo=Math.min(Number(a.proximal),Number(a.distal));
      const aHi=Math.max(Number(a.proximal),Number(a.distal));
      const bLo=Math.min(Number(b.proximal),Number(b.distal));
      const bHi=Math.max(Number(b.proximal),Number(b.distal));
      return [aLo,aHi,bLo,bHi].every(Number.isFinite) && Math.max(aLo,bLo)<=Math.min(aHi,bHi);
    }
    function zoneActionHTML(z) {
      const tags=[];
      if (z.strongZone === true) tags.push('<span class="badge badge-demand">Strong Zone</span>');
      const names=[];
      let pending=false;
      for (const tf of CONFLUENCE_TFS) {
        if (tf === currentZoneTF) continue;
        const key=`${currentUniverse}:${tf}`;
        const cached=zoneResponseCache.get(key);
        if (!cached || Date.now()-cached.savedAt>=ZONE_RESPONSE_TTL_MS) {if (!confluenceUnavailable.has(key)) pending=true;continue;}
        if (cached.data.some(other=>zoneOverlap(z,other))) names.push(CONFLUENCE_NAMES[tf]);
      }
      if (names.length) tags.push(`<span class="badge badge-gold">Coinciding with ${names.join(', ')}</span>`);
      if (pending) tags.push('<span class="badge badge-muted">Checking other TFs...</span>');
      else if (!names.length && CONFLUENCE_TFS.some(tf=>tf!==currentZoneTF && confluenceUnavailable.has(`${currentUniverse}:${tf}`))) tags.push('<span class="badge badge-muted">TF data temporarily unavailable</span>');
      else if (!names.length) tags.push('<span class="badge badge-muted">No Coincidence</span>');
      return tags.join(' ');
    }
    async function checkConfluenceInBackground(universe, activeTF) {
      if (confluenceRunning.has(universe)) return;
      confluenceRunning.add(universe);
      try {
        // No automatic heavy scans of other timeframes on every click.
        // Only request already-precomputed snapshots when the server says ready.
        const statusRes = await fetch(`/api/zone-cache-status?universe=${encodeURIComponent(universe)}`, {cache:'no-store'});
        if (!statusRes.ok) { console.debug('Confluence status HTTP',statusRes.status); return; }
        const status = await statusRes.json();
        for (const tf of CONFLUENCE_TFS) {
          if (tf === activeTF || currentUniverse !== universe) continue;
          const key = `${universe}:${tf}`;
          const entry = status.timeframes && status.timeframes[tf];
          if (!entry || !entry.ready) { confluenceUnavailable.delete(key); confluencePending.add(key); continue; }
          const cached = zoneResponseCache.get(key);
          if (cached && Date.now()-cached.savedAt<ZONE_RESPONSE_TTL_MS) continue;
          try {
            const res = await fetch(`/api/zone-screener?tf=${encodeURIComponent(tf)}&universe=${encodeURIComponent(universe)}`, {cache:'no-store'});
            const result = await res.json();
            if (res.ok && result.status==='success' && result.done && Array.isArray(result.data)) {
              zoneResponseCache.set(key,{data:result.data,savedAt:Date.now()});
              confluenceUnavailable.delete(key);
              confluencePending.delete(key);
            } else { confluenceUnavailable.add(key); }
          } catch(err) { confluenceUnavailable.add(key); }
        }
        if (currentUniverse===universe) renderZonesTable();
      } catch(err) { console.debug('Confluence status unavailable',err); }
      finally { confluenceRunning.delete(universe); }
    }


    // Refresh the confluence status while the zone screen is open.
    // This only reads completed server snapshots; it never triggers scans.
    setInterval(() => {
      if (document.hidden) return;
      if (confluencePending.size || confluenceUnavailable.size) {
        checkConfluenceInBackground(currentUniverse, currentZoneTF);
      }
    }, 20000);

    function zoneLoaderHTML(tf) {
      const label = ({day:'Daily',week:'Weekly',month:'Monthly',quarter:'Quarterly',halfyear:'Half-Yearly'})[tf] || tf;
      const bars = [16,26,20,33,23,14,28,19].map((h,i)=>`<i style="--h:${h}px;--d:${i*.11}s;--c:${i%3===0?'#2ecc71':'#e6a13a'}"></i>`).join('');
      return `<tr><td colspan="8"><div class="sf-loading" role="status" aria-live="polite"><div class="sf-zone-mark" aria-hidden="true">${bars}</div><div><div class="sf-loader-heading">Finding ${label} Institutional Zones</div><div class="sf-loader-caption" id="zone-scan-progress">Analyzing demand & supply levels...</div></div><div class="sf-line-track" aria-hidden="true"></div></div></td></tr>`;
    }
    function sfTableSkeletonRows(columns=10,rows=5) {
      return Array.from({length:rows},()=>`<tr><td colspan="${columns}"><div class="sf-table-skeleton" aria-hidden="true">${Array.from({length:4},()=>'<div class="sf-skeleton"></div>').join('')}</div></td></tr>`).join('');
    }
    function sfSectorLoaderHTML() {
      return `<div class="sf-loading" role="status"><div class="sf-sector-loader" aria-hidden="true">${Array.from({length:15},(_,i)=>`<i style="--i:${i}"></i>`).join('')}</div><div class="sf-loader-heading">Loading Sector Heatmap</div><div class="sf-loader-caption">Preparing sector performance...</div></div>`;
    }
    let sfDataEverLoaded = false;
    function sfShowInitialLoaders() {
      const body = document.getElementById('tbody');
      if (body && !sfDataEverLoaded) body.innerHTML = sfTableSkeletonRows(10,6);
      const heatmap = document.getElementById('sec-heatmap-section');
      if (heatmap && !sectorsData.length) heatmap.innerHTML = sfSectorLoaderHTML();
      const bars = document.getElementById('sec-bars-section');
      if (bars && !sectorsData.length) bars.innerHTML = '<div class="sf-loading"><div class="sf-line-track"></div><div class="sf-loader-caption">Preparing rankings...</div></div>';
    }
    document.addEventListener('DOMContentLoaded', () => {
      sfShowInitialLoaders();
      let lastMove = 0;
      document.addEventListener('pointermove', e => {
        if (e.pointerType === 'touch' || Date.now()-lastMove < 45) return;
        lastMove=Date.now();
        document.body.style.setProperty('--sf-mouse-x',`${e.clientX}px`);
        document.body.style.setProperty('--sf-mouse-y',`${e.clientY}px`);
      },{passive:true});
    });

    function sfShowTabTransition(tab) {
      const view = document.getElementById(`view-${tab}`);
      if (!view) return;
      const existing = view.querySelector('.sf-tab-transition');
      if (existing) existing.remove();
      const overlay = document.createElement('div');
      overlay.className = 'sf-tab-transition';
      overlay.innerHTML = tab === 'sec' ? sfSectorLoaderHTML() : `<div class="sf-loading"><div class="sf-line-track"></div><div class="sf-loader-heading">Preparing Watchlist</div></div>`;
      view.appendChild(overlay);
      setTimeout(() => overlay.remove(), 850);
    }
    let zoneRequestSequence = 0;

    async function fetchZones(tf, btnElement = null, forceRefresh = false) {
      currentZoneTF = tf;
      const requestSequence = ++zoneRequestSequence;
      const requestUniverse = currentUniverse;
      const cacheKey = `${requestUniverse}:${tf}`;
      const activeButton = btnElement || document.getElementById(`tf-btn-${tf}`);
      document.querySelectorAll('#tf-buttons-wrapper .filter-btn').forEach(b => b.classList.remove('active'));
      if (activeButton) activeButton.classList.add('active');
      const tbody = document.getElementById('zones-tbody');

      rawZonesData = [];
      const loaderStartedAt = Date.now();
      const holdLoader = async () => { const remaining = 1250 - (Date.now() - loaderStartedAt); if (remaining > 0) await new Promise(resolve => setTimeout(resolve, remaining)); };
      const cached = zoneResponseCache.get(cacheKey);
      if (!forceRefresh && cached && Date.now() - cached.savedAt < ZONE_RESPONSE_TTL_MS) {
        tbody.innerHTML = zoneLoaderHTML(tf);
        await holdLoader();
        if (requestSequence !== zoneRequestSequence || currentUniverse !== requestUniverse || currentZoneTF !== tf) return;
        rawZonesData = cached.data;
        renderZonesTable();
        checkConfluenceInBackground(requestUniverse, tf);
        return;
      }

      tbody.innerHTML = zoneLoaderHTML(tf);


      try {
        const startedAt = Date.now();
        let previousCompleted = -1;
        while (true) {
          if (requestSequence !== zoneRequestSequence || currentUniverse !== requestUniverse || currentZoneTF !== tf) return;
          const url = `/api/zone-screener?tf=${encodeURIComponent(tf)}&universe=${encodeURIComponent(requestUniverse)}${forceRefresh && previousCompleted === -1 ? '&refresh=1' : ''}`;
          const controller = new AbortController();
          const timeout = setTimeout(() => controller.abort(), 12000);
          let data;
          try {
            const res = await fetch(url, {signal: controller.signal, cache: 'no-store'});
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            data = await res.json();
          } finally { clearTimeout(timeout); }
          if (requestSequence !== zoneRequestSequence || currentUniverse !== requestUniverse || currentZoneTF !== tf) return;
          if (data.status !== 'success' || !Array.isArray(data.data)) throw new Error(data.message || 'Invalid response');
          rawZonesData = data.data;
          if (data.data.length) {
            await holdLoader();
            if (requestSequence !== zoneRequestSequence || currentUniverse !== requestUniverse || currentZoneTF !== tf) return;
            renderZonesTable();
          }
          if (data.done) {
            if (data.message) throw new Error(data.message);
            zoneResponseCache.set(cacheKey, {data: data.data, savedAt: Date.now()});
            confluenceUnavailable.delete(cacheKey);
            confluencePending.delete(cacheKey);
            checkConfluenceInBackground(requestUniverse, tf);
            if (!data.data.length) { await holdLoader(); if (requestSequence !== zoneRequestSequence) return; }
            if (!data.data.length) tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;padding:2rem;">Scan completed. No matching zones found for ${tf.toUpperCase()}.</td></tr>`;
            return;
          }
          if (Date.now() - startedAt > 120000) {
            if (!data.data.length) throw new Error('Scan timed out after 2 minutes. Check Render logs / Upstox API.');
            return; // Keep the partial results visible rather than spinning forever.
          }
          if (data.completed !== previousCompleted || !data.data.length) {
            previousCompleted = data.completed;
            const msg = `Scanning ${tf.toUpperCase()}: ${data.completed || 0}/${data.total || '?'} stocks checked, ${data.data.length} zones found`;
            if (!data.data.length) { const statusText = document.getElementById('zone-scan-progress'); if (statusText) statusText.textContent = msg; }
            const status = document.getElementById('zone-scan-progress');
            if (status) status.textContent = msg;
          }
          await new Promise(resolve => setTimeout(resolve, 1500));
        }
      } catch (e) {
        if (requestSequence !== zoneRequestSequence || currentUniverse !== requestUniverse || currentZoneTF !== tf) return;
        console.error('Zone scan failed:', e);
        if (!rawZonesData.length) tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;padding:2rem;color:var(--red);">⚠️ ${String(e.message || 'Network error')}</td></tr>`;
      }
    }

    function renderZonesTable() {
      const searchVal = document.getElementById('zones-search').value.toLowerCase().trim();
      let filteredZones = [...rawZonesData];

      if (searchVal) {
        filteredZones = filteredZones.filter(z => z.symbol.toLowerCase().includes(searchVal) || (z.sector && z.sector.toLowerCase().includes(searchVal)));
      }

      const biasFilter = document.getElementById('zones-bias-filter').value;
      if (biasFilter !== 'ALL') filteredZones = filteredZones.filter(z => z.bias === biasFilter);

      const patternFilter = document.getElementById('zones-pattern-filter').value;
      if (patternFilter !== 'all') filteredZones = filteredZones.filter(z => z.pattern === patternFilter);

      const statusFilter = document.getElementById('zones-status-filter').value;
      if (statusFilter !== 'all') {
        filteredZones = filteredZones.filter(z => {
          const count = Number(z.testCount);
          if (Number.isFinite(count) && z.testCount !== undefined && z.testCount !== null) {
            return statusFilter === 'fresh' ? count === 0 : count > 0;
          }
          const status = String(z.status || '').toLowerCase();
          return statusFilter === 'fresh' ? status.includes('fresh') : status.includes('tested') && !status.includes('untested');
        });
      }

      // CMP-based price-side proximity. The zone boundary nearest the CMP is used.
      const distanceSetting = document.getElementById('zones-cmp-distance').value;
      function cmpDistance(z) {
        const cmp = Number(z.ltp), proximal = Number(z.proximal), distal = Number(z.distal);
        if (!(cmp > 0) || !(proximal > 0) || !(distal > 0)) return Infinity;
        if (cmp >= Math.min(proximal, distal) && cmp <= Math.max(proximal, distal)) return 0;
        if (z.bias === 'DEMAND') return proximal <= cmp ? (cmp - proximal) / cmp * 100 : Infinity;
        if (z.bias === 'SUPPLY') return proximal >= cmp ? (proximal - cmp) / cmp * 100 : Infinity;
        return Infinity;
      }
      // All Zones must not discard historical zones based on CMP direction.
      if (distanceSetting !== 'all') filteredZones = filteredZones.filter(z => Number.isFinite(cmpDistance(z)));
      filteredZones.sort((a, b) => cmpDistance(a) - cmpDistance(b) || a.symbol.localeCompare(b.symbol));
      if (distanceSetting === 'nearest') {
        // Only the closest demand and closest supply for each stock.
        const seen = new Set();
        filteredZones = filteredZones.filter(z => {
          const key = z.symbol + ':' + z.bias;
          if (seen.has(key)) return false;
          seen.add(key);
          return true;
        });
      } else if (distanceSetting !== 'all') {
        const maxPct = Number(distanceSetting);
        filteredZones = filteredZones.filter(z => cmpDistance(z) <= maxPct);
      }

      const tbody = document.getElementById('zones-tbody');
      if (!filteredZones.length) {
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; padding:3rem; color:var(--muted);">No matching zones found.</td></tr>`;
        return;
      }

      tbody.innerHTML = filteredZones.map(z => `
        <tr>
          <td><a href="https://in.tradingview.com/chart/?symbol=NSE%3A${z.symbol}" target="_blank" class="stock-link">${z.symbol}</a>${sfpNewsBadge(z.symbol)}<div style="font-size:0.65rem; color:var(--muted);">${z.sector || ''}</div></td>
          <td><span class="${z.bias === 'DEMAND' ? 'badge-demand' : 'badge-supply'} badge">${z.bias}</span></td>
          <td style="font-weight:700;">${z.pattern}</td>
          <td>₹${Number(z.ltp || 0).toFixed(2)}</td>
          <td style="font-weight:700; color:${z.bias === 'DEMAND' ? 'var(--green)' : 'var(--red)'};">₹${Number(z.proximal || 0).toFixed(2)}</td>
          <td style="color:var(--strong-text);">₹${Number(z.distal || 0).toFixed(2)}</td>
          <td><span class="badge ${z.status.includes('In Zone') ? 'badge-gold' : 'badge-muted'}">${z.status}</span></td>
          <td style="min-width:180px;white-space:normal;line-height:1.9">${zoneActionHTML(z)} <button class="filter-btn" onclick="zoneAlertOpen(${rawZonesData.indexOf(z)})">🔔 Set Alert</button></td>
        </tr>
      `).join('');
    }

    function openRRCalculator(symbol, entryPrice, defaultSLPts, bias) {
      activeTradeData = { symbol, bias };
      document.getElementById('calc-symbol').innerText = symbol;
      setTradeBias(bias);
      document.getElementById('calc-entry-input').value = Number(entryPrice).toFixed(2);
      document.getElementById('calc-sl-pts').value = defaultSLPts;
      recalculateTradeMetrics();
      document.getElementById('rr-calculator-modal').style.display = 'flex';
    }

    function setTradeBias(bias) {
      activeTradeData.bias = bias;
      const longBtn = document.getElementById('bias-long-btn');
      const shortBtn = document.getElementById('bias-short-btn');
      if (bias === 'DEMAND') { longBtn.classList.add('active'); shortBtn.classList.remove('active'); }
      else { shortBtn.classList.add('active'); longBtn.classList.remove('active'); }
      recalculateTradeMetrics();
    }

    function recalculateTradeMetrics() {
      const entry = parseFloat(document.getElementById('calc-entry-input').value) || 0;
      const slPts = parseFloat(document.getElementById('calc-sl-pts').value) || 0;
      const maxRisk = parseFloat(document.getElementById('calc-max-risk').value) || 0;
      const bias = activeTradeData.bias;

      if (entry <= 0 || slPts <= 0) return;

      const slPrice = bias === 'DEMAND' ? entry - slPts : entry + slPts;
      const riskPerShare = Math.abs(entry - slPrice);
      const quantity = riskPerShare > 0 ? Math.floor(maxRisk / riskPerShare) : 0;
      const totalInvestment = quantity * entry;
      const mult = bias === 'DEMAND' ? 1 : -1;
      const target2R = entry + (mult * riskPerShare * 2);
      const target3R = entry + (mult * riskPerShare * 3);

      document.getElementById('calc-sl-price').innerText = '₹' + slPrice.toFixed(2);
      document.getElementById('calc-risk-per-share').innerText = '₹' + riskPerShare.toFixed(2);
      document.getElementById('calc-qty').innerText = quantity + ' Shares';
      document.getElementById('calc-total-inv').innerText = '₹' + totalInvestment.toLocaleString('en-IN', {maximumFractionDigits: 2});
      document.getElementById('calc-t2').innerText = '₹' + target2R.toFixed(2);
      document.getElementById('calc-t3').innerText = '₹' + target3R.toFixed(2);
    }

    function closeRRCalculator() {
      document.getElementById('rr-calculator-modal').style.display = 'none';
    }

    // Refresh visible stock news automatically every 5 seconds.
    const sfpNewsStates = new Map();
    const sfpNewsLatest = new Map();
    let sfpNewsTimer = null;
    let sfpNewsBusy = false;
    let sfpNewsCursor = 0;
    function sfpNewsBadge(symbol) {
      const safe = String(symbol || '').toUpperCase();
      return sfpNewsStates.get(safe) === true
        ? `<button type="button" class="sfp-news-badge" data-news-symbol="${safe}" onclick="openStockNews('${safe}')">📰 NEWS</button>` : '';
    }
    function sfpScheduleNewsCheck() {
      if (!sfpNewsTimer) sfpNewsTimer = setTimeout(sfpFetchNewsStatuses, 350);
    }
    async function sfpFetchNewsStatuses() {
      sfpNewsTimer = null;
      if (sfpNewsBusy || document.hidden) { sfpNewsTimer = setTimeout(sfpFetchNewsStatuses, 5000); return; }
      sfpEnsureChartLinks();
      const links = [...document.querySelectorAll('a.stock-link')];
      const symbolsAll = [...new Set(links.map(a => {
        const m = (a.getAttribute('href') || '').match(/NSE(?:%3A|:)([A-Z0-9&.-]+)/i);
        return m ? m[1].toUpperCase() : null;
      }).filter(Boolean))];
      if (!symbolsAll.length) { sfpNewsTimer = setTimeout(sfpFetchNewsStatuses, 5000); return; }
      // Rotate batches so large 200+ stock universes do not overload the API.
      const symbols = Array.from({length:Math.min(30,symbolsAll.length)}, (_,i) => symbolsAll[(sfpNewsCursor+i)%symbolsAll.length]);
      sfpNewsCursor = (sfpNewsCursor + symbols.length) % symbolsAll.length;
      sfpNewsBusy = true;
      try {
        const response = await fetch('/api/stock-news-status?symbols=' + encodeURIComponent(symbols.join(',')), {credentials:'same-origin',cache:'no-store'});
        if (!response.ok) throw new Error('Upstox news API HTTP ' + response.status);
        const data = await response.json();
        for (const [symbol, value] of Object.entries(data.hasNews || {})) {
          const prior = sfpNewsLatest.get(symbol);
          const latest = data.latest?.[symbol] || null;
          sfpNewsStates.set(symbol, value === true);
          sfpNewsLatest.set(symbol, latest);
          links.forEach(a => {
            const match = (a.getAttribute('href') || '').match(/NSE(?:%3A|:)([A-Z0-9&.-]+)/i);
            if (!match || match[1].toUpperCase() !== symbol) return;
            const badge = a.parentElement?.querySelector('.sfp-news-badge[data-news-symbol="' + symbol + '"]') || null;
            if (!value && badge) badge.remove();
            if (value && !badge) (a.nextElementSibling?.classList.contains('sfp-chart-link') ? a.nextElementSibling : a).insertAdjacentHTML('afterend', sfpNewsBadge(symbol));
            if (value && prior && latest && latest !== prior) {
              const current = a.parentElement?.querySelector('.sfp-news-badge[data-news-symbol="' + symbol + '"]');
              if (current?.classList.contains('sfp-news-badge')) {
                current.classList.add('sfp-news-new');
                current.title = 'New headline detected';
              }
            }
          });
        }
      } catch (err) { console.warn('Stock news refresh:', err.message); }
      finally { sfpNewsBusy = false; sfpNewsTimer = setTimeout(sfpFetchNewsStatuses, 5000); }
    }
    // Stock names always open their TradingView charts in a new tab.
    // News remains accessible through the separate NEWS badge.
    document.addEventListener('click', function(event) {
      const link = event.target.closest('a.stock-link');
      if (!link) return;
      const href = link.getAttribute('href') || '';
      if (!href.includes('tradingview.com/chart/')) return;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
    });
    function sfpEnsureChartLinks() {
      document.querySelectorAll('a.stock-link').forEach(link => {
        if (link.nextElementSibling?.classList.contains('sfp-chart-link')) return;
        if (link.parentElement?.querySelector('a.sfp-chart-link[data-for="' + link.textContent.trim() + '"]')) return;
        const chart = document.createElement('a');
        chart.className = 'sfp-chart-link';
        chart.dataset.for = link.textContent.trim();
        chart.href = link.href;
        chart.target = '_blank';
        chart.rel = 'noopener noreferrer';
        chart.textContent = '↗';
        chart.title = 'Open TradingView chart';
        chart.setAttribute('aria-label', 'Open ' + link.textContent.trim() + ' TradingView chart');
        link.insertAdjacentElement('afterend', chart);
      });
    }
    function closeStockNews() { document.getElementById('sfp-news-overlay').style.display = 'none'; }
    async function openStockNews(symbol) {
      const overlay = document.getElementById('sfp-news-overlay');
      const content = document.getElementById('sfp-news-content');
      document.getElementById('sfp-news-title').textContent = symbol + ' · Latest News';
      overlay.style.display = 'flex';
      content.textContent = 'Loading latest headlines...';
      try {
        const response = await fetch('/api/stock-news?symbol=' + encodeURIComponent(symbol), {credentials:'same-origin',cache:'no-store'});
        if (!response.ok) throw new Error('News service temporarily unavailable');
        const data = await response.json();
        content.replaceChildren();
        if (!data.news?.length) { content.textContent = 'No recent news found for this stock.'; return; }
        // Always show the most recently published company news first.
        const newestFirst = [...data.news].sort((a, b) => {
          const timestamp = item => {
            const numeric = Number(item.publishedTime);
            if (Number.isFinite(numeric) && numeric > 0) return numeric;
            const parsed = Date.parse(item.publishedAt || '');
            return Number.isFinite(parsed) ? parsed : 0;
          };
          return timestamp(b) - timestamp(a);
        });
        for (const [index, item] of newestFirst.entries()) {
          const a = document.createElement('a');
          a.className = 'sfp-news-item'; a.href = item.url;
          a.target = '_blank'; a.rel = 'noopener noreferrer';
          a.append(document.createTextNode((index === 0 ? 'LATEST · ' : '') + item.title));
          const meta = document.createElement('span'); meta.className = 'sfp-news-meta';
          const when = item.publishedAt ? new Date(item.publishedAt).toLocaleString('en-IN', {dateStyle:'medium',timeStyle:'short'}) : '';
          meta.textContent = [item.source, when].filter(Boolean).join(' · ');
          a.append(meta); content.append(a);
        }
      } catch(e) { content.textContent = 'Unable to load news right now. Please try again later.'; }
    }
    document.addEventListener('keydown', e => { if(e.key === 'Escape') closeStockNews(); });

    const sfpNewsObserver = new MutationObserver(() => sfpScheduleNewsCheck());
    window.addEventListener('DOMContentLoaded', () => {
      sfpEnsureChartLinks();
      for (const id of ['tbody','watchlist-tbody','zones-tbody','top-gainers-list','top-losers-list','pb-tbody']) {
        const el = document.getElementById(id);
        if (el) sfpNewsObserver.observe(el, {childList:true,subtree:false});
      }
      sfpScheduleNewsCheck();
    });
  

    // Institutional VFX: motion is tied only to actual NIFTY session % change and
    // screener breadth. This is an abstract data-reactive visualization, NOT a price chart.
    const sfpVfx = {pct:null, breadth:null, active:true, raf:0, lastFrame:0, phase:0};
    function sfpUpdateIntelligence() {
      const put=(id,v)=>{const el=document.getElementById(id);if(el)el.textContent=v;};
      const indices=window.sfpLastIndices||[];
      const names=['NIFTY 50','BANK NIFTY','SENSEX'];
      const found=names.map(name=>indices.find(x=>x.symbol===name&&x.available!==false&&Number.isFinite(Number(x.percent))&&x.price!=null));
      const sign=x=>x>0.15?1:x< -0.15?-1:0;
      const fmt=x=>(x>=0?'+':'')+x.toFixed(2)+'%';
      const trio=document.getElementById('sfp-index-trio');
      if(trio) [...trio.children].forEach((el,i)=>{const q=found[i],p=q?Number(q.percent):null;el.className='sfp-index-cell '+(p===null?'is-missing':sign(p)>0?'is-up':sign(p)<0?'is-down':'is-flat');el.replaceChildren(document.createTextNode(names[i]));const strong=document.createElement('strong');strong.textContent=p===null?'Feed unavailable':fmt(p);el.append(strong);});
      const validIdx=found.filter(Boolean).map(x=>Number(x.percent));
      const idxDir=validIdx.length>=2?(validIdx.reduce((a,b)=>a+sign(b),0)>=2?1:validIdx.reduce((a,b)=>a+sign(b),0)<=-2?-1:0):0;
      const stocks=typeof marketStocks!=='undefined'&&Array.isArray(marketStocks)?marketStocks:[];
      const valid=stocks.filter(x=>x.sector&&Number.isFinite(Number(x.pricePct))&&x.pricePct!==null&&x.pricePct!==undefined);
      const up=valid.filter(x=>Number(x.pricePct)>0).length,down=valid.filter(x=>Number(x.pricePct)<0).length;
      const breadthDir=valid.length>=10?(up/valid.length>.58?1:down/valid.length>.58?-1:0):0;
      const marketDir=idxDir&&breadthDir&&idxDir===breadthDir?idxDir:0;
      const direction=marketDir===1?'Broad Upward Alignment':marketDir===-1?'Broad Downward Alignment':validIdx.length<2||valid.length<10?'Insufficient Market Data':'Mixed Market Alignment';
      put('sfp-market-trend',direction);put('sfp-market-detail',validIdx.length+' of 3 indices available · '+valid.length+' stocks observed · '+up+' rising / '+down+' falling');
      put('sfp-align-indices',idxDir===1?'Upward':idxDir===-1?'Downward':validIdx.length<2?'Unavailable':'Mixed');
      put('sfp-align-breadth',breadthDir===1?'Broadly Rising':breadthDir===-1?'Broadly Falling':valid.length<10?'Unavailable':'Mixed');
      put('vfx-market-state',marketDir===1?'UPSIDE ALIGNMENT':marketDir===-1?'DOWNSIDE ALIGNMENT':'MIXED / PENDING');
      put('vfx-nifty-change',found[0]?('NIFTY '+fmt(Number(found[0].percent))):'NIFTY unavailable');
      put('vfx-source',validIdx.length>=2?'VERIFIED INDEX SESSION QUOTES':'INDEX FEED INCOMPLETE');
      const stage=document.getElementById('vfx-stage');if(stage)stage.dataset.direction=marketDir===1?'up':marketDir===-1?'down':'flat';
      const dot=document.getElementById('vfx-dot');if(dot)dot.classList.toggle('is-ready',validIdx.length>=2&&valid.length>=10);
      sfpVfx.pct=validIdx.length>=2&&valid.length>=10?(marketDir||0)*Math.min(2,Math.abs(validIdx.reduce((a,b)=>a+b,0)/validIdx.length)):null;
      sfpVfx.breadth=valid.length?(up-down)/valid.length:null;
      const grouped=new Map();for(const x of valid){const k=x.sector; if(!grouped.has(k))grouped.set(k,[]);grouped.get(k).push(x);}
      const ranked=[...grouped].filter(([k,v])=>v.length>=2).map(([name,arr])=>({name,arr,avg:arr.reduce((n,x)=>n+Number(x.pricePct),0)/arr.length,up:arr.filter(x=>Number(x.pricePct)>0).length/arr.length,down:arr.filter(x=>Number(x.pricePct)<0).length/arr.length}));
      const leadUp=ranked.filter(x=>x.avg>0&&x.up>=.6).sort((a,b)=>b.avg-a.avg)[0];
      const leadDown=ranked.filter(x=>x.avg<0&&x.down>=.6).sort((a,b)=>a.avg-b.avg)[0];
      const evidence=(x,dir)=>{
        const p=Number(x.pricePct);const oi=Number(x.oiPct);const oiOK=x.oiVerified===true&&x.oiPct!==null&&Number.isFinite(oi);
        const oiSupport=oiOK&&oi>0&&Math.sign(p)===dir;
        return [['TREND',dir*p>0?'Aligned':'Mixed'],['VOLUME',Number.isFinite(Number(x.volMultiplier))?'×'+Number(x.volMultiplier).toFixed(1):'Unavailable'],['OI',oiOK?(oiSupport?'Supporting '+fmt(oi):'Not confirming '+fmt(oi)):'Unavailable'],['ADX','Unavailable'],['VWAP','Unavailable'],['ORDER FLOW','Unavailable']];
      };
      const show=(dir,leader)=>{
        const prefix=dir===1?'sfp-up-':'sfp-down-';
        if(!leader){put(prefix+'sector','No qualifying sector');put(prefix+'stock','—');put(prefix+'meta','Awaiting sector breadth and stock movement');put(prefix+'confirm','Unconfirmed');document.getElementById(prefix+'evidence').replaceChildren();return;}
        const top=leader.arr.filter(x=>dir*Number(x.pricePct)>0).sort((a,b)=>dir*(Number(b.pricePct)-Number(a.pricePct)))[0];
        put(prefix+'sector',leader.name);put(prefix+'stock',top.symbol+' · '+fmt(Number(top.pricePct)));
        put(prefix+'meta','Sector average '+fmt(leader.avg)+' · '+Math.round((dir===1?leader.up:leader.down)*100)+'% participating');
        put(prefix+'confirm',marketDir===dir?'Market aligned':marketDir===-dir?'Against market':'Sector-led');
        const target=document.getElementById(prefix+'evidence');target.replaceChildren();for(const [label,value] of evidence(top,dir)){const chip=document.createElement('span');chip.className='sfp-evidence-chip';const bold=document.createElement('b');bold.textContent=label;chip.append(bold,document.createTextNode(' '+value));target.append(chip);}
      };
      show(1,leadUp);show(-1,leadDown);
      put('sfp-align-leadership',marketDir===1?(leadUp?leadUp.name:'Unavailable'):marketDir===-1?(leadDown?leadDown.name:'Unavailable'):'Mixed / Sector-led');
      put('sfp-feed-status',validIdx.length<2||!valid.length?'Market data incomplete. No simulated confirmations.':'Sector leaders use real price changes and breadth. Technical readings show Unavailable unless verified.');
      if(validIdx.length||valid.length)put('sfp-intel-updated','Observed '+new Date().toLocaleTimeString('en-IN',{hour12:false}));
    }
    function sfpVfxDraw(t){
      const canvas=document.getElementById('vfx-canvas'), stage=document.getElementById('vfx-stage');
      if(!canvas||!stage)return;
      const visible=stage.getClientRects().length>0&&!document.hidden;
      const reduce=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if(!visible||sfpVfx.pct===null){
        const ctx=canvas.getContext('2d');if(ctx)ctx.clearRect(0,0,canvas.width,canvas.height);
        sfpVfx.raf=requestAnimationFrame(sfpVfxDraw);return;
      }
      if(t-sfpVfx.lastFrame<32){sfpVfx.raf=requestAnimationFrame(sfpVfxDraw);return;}
      sfpVfx.lastFrame=t;
      const r=stage.getBoundingClientRect(), dpr=Math.min(window.devicePixelRatio||1,1.6);
      const w=Math.max(1,Math.round(r.width*dpr)),h=Math.max(1,Math.round(r.height*dpr));
      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
      const ctx=canvas.getContext('2d');ctx.clearRect(0,0,w,h);
      const pct=sfpVfx.pct, amp=Math.min(Math.abs(pct)/2.5,1);
      const rising=pct>0.15,falling=pct< -0.15;
      const rgb=rising?'46,213,154':falling?'247,98,119':'225,177,93';
      const direction=rising?-1:falling?1:0;
      const time=t*.00027;
      // Abstract strands: amplitude and tint are data-driven; time is decorative motion only.
      for(let j=0;j<7;j++){
        const y0=h*(.26+j*.092);
        const alpha=.05+j*.018;
        ctx.beginPath();
        for(let x=0;x<=w;x+=5*dpr){
          const u=x/w;
          const wave=Math.sin(u*12+time*(direction||.2)*3+j*.64)*amp*16*dpr;
          const bend=(u-.5)*direction*amp*38*dpr;
          const y=y0+wave+bend;
          if(x===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);
        }
        ctx.strokeStyle=`rgba(${rgb},${alpha})`;ctx.lineWidth=(j===3?2:1)*dpr;ctx.stroke();
      }
      const sweep=((t*.028*dpr)%(w+200*dpr))-100*dpr;
      const gradient=ctx.createLinearGradient(sweep-90*dpr,0,sweep+90*dpr,0);
      gradient.addColorStop(0,'rgba(255,255,255,0)');gradient.addColorStop(.5,`rgba(${rgb},${.025+amp*.045})`);gradient.addColorStop(1,'rgba(255,255,255,0)');
      ctx.fillStyle=gradient;ctx.fillRect(sweep-90*dpr,0,180*dpr,h);
      sfpVfx.raf=requestAnimationFrame(sfpVfxDraw);
    }
    window.addEventListener('DOMContentLoaded',()=>{
      if(!sfpVfx.raf)sfpVfx.raf=requestAnimationFrame(sfpVfxDraw);
    });

    // Market pulse is independent of the sector ticker and scans.
    let sfpMarketPulseBusy = false;
    const sfpPulseEscape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    async function sfpFetchMarketPulse() {
      if (sfpMarketPulseBusy || document.hidden) return;
      sfpMarketPulseBusy = true;
      try {
        const response = await fetch('/api/market-pulse', {cache:'no-store'});
        if (!response.ok) throw new Error('Market feed unavailable');
        const payload = await response.json();
        if (payload.status !== 'success') throw new Error('Market feed unavailable');
        const target = document.getElementById('sfpMarketPulse');
        if (!target) return;
        const quotes = payload.data || [];
        const cards = quotes.map(item => {
          const hasPrice = item.price !== null && item.price !== undefined && Number.isFinite(Number(item.price));
          const pct = item.percent == null ? '' : `${Number(item.percent) >= 0 ? '+' : ''}${Number(item.percent).toFixed(2)}%`;
          const cls = Number(item.change) >= 0 ? 'sfp-pulse-positive' : 'sfp-pulse-negative';
          const price = hasPrice ? `${item.currency === 'USD/bbl' ? '$' : '₹'}${Number(item.price).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}` : 'Unavailable';
          const chart = 'https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(item.chart || 'NSE:NIFTY');
          const alertText = item.alert ? ` ⚠ ${sfpPulseEscape(item.alertText)}` : '';
          return `<a class="sfp-pulse-item ${item.alert?'sfp-pulse-alert':''}" href="${chart}" target="_blank" rel="noopener noreferrer" title="Open chart" aria-label="Open ${sfpPulseEscape(item.symbol)} chart"><span class="sfp-pulse-symbol">${sfpPulseEscape(item.symbol)}</span>${/^(NIFTY 50|NIFTY BANK|BANK ?NIFTY|SENSEX)$/i.test(String(item.symbol || "").trim()) ? `<svg class="sfp-pulse-chart-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3v18h18"/><path d="m7 16 4-5 4 3 5-7"/></svg>` : ""}<span class="sfp-pulse-price">${price}</span><span class="${cls}">${pct}</span>${alertText}</a>`;
        }).join('');
        const time = payload.asOf ? new Date(payload.asOf).toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit'}) : '';
        target.innerHTML = cards + `<span class="sfp-pulse-time">Checked ${sfpPulseEscape(time)} • 60s refresh • Brent indicative</span>`;
        window.sfpLastIndices = quotes; sfpUpdateIntelligence();
      } catch (e) {
        const target = document.getElementById('sfpMarketPulse');
        if (target && !target.querySelector('a')) target.textContent = 'Market feed unavailable — checking again…';
      } finally { sfpMarketPulseBusy = false; }
    }
    sfpFetchMarketPulse();
    setInterval(sfpFetchMarketPulse, 60000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) sfpFetchMarketPulse(); });

</script>
<div id="sfp-news-overlay" class="sfp-news-overlay" role="presentation" onclick="if(event.target===this)closeStockNews()">
  <section class="sfp-news-dialog" role="dialog" aria-modal="true" aria-labelledby="sfp-news-title">
    <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px"><h3 id="sfp-news-title">Stock News</h3><button type="button" class="filter-btn" onclick="closeStockNews()" aria-label="Close news">✕</button></div>
    <div id="sfp-news-content" aria-live="polite">Loading news...</div>
  </section>
</div>

<style>
.sfp-broker-overlay{position:fixed;inset:0;background:rgba(0,0,0,.72);z-index:9999;display:none;align-items:center;justify-content:center;padding:16px}
.sfp-broker-overlay.open{display:flex}
.sfp-broker-dialog{width:min(560px,100%);max-height:85vh;overflow:auto;background:var(--sidebar-bg,#10151e);border:1px solid var(--primary);border-radius:18px;padding:22px;color:var(--strong-text);box-shadow:0 20px 70px #0009}
.sfp-broker-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:18px}
.sfp-broker-item{border:1px solid var(--border);border-radius:12px;padding:15px;background:var(--input-bg);min-width:0}
.sfp-broker-item button{width:100%;padding:10px;background:var(--primary);color:#151515;border:0;border-radius:8px;font-weight:800;cursor:pointer;margin-top:10px}
.sfp-broker-item button:disabled{opacity:.6;cursor:wait}
.sfp-broker-message{font-size:12px;color:var(--muted);margin-top:8px;overflow-wrap:anywhere}
@media(max-width:480px){.sfp-broker-grid{grid-template-columns:1fr}.sfp-broker-dialog{padding:16px}}
</style>
<div class="sfp-broker-overlay" id="sfp-broker-overlay" role="dialog" aria-modal="true" aria-label="Connect broker" onclick="if(event.target===this)sfpCloseBroker()">
 <div class="sfp-broker-dialog">
  <div style="display:flex;justify-content:space-between;align-items:center;gap:12px"><strong style="font-size:18px;color:var(--primary)">Connect Your Broker</strong><button class="filter-btn" onclick="sfpCloseBroker()" aria-label="Close">✕</button></div>
  <p class="sfp-broker-message">Private integration testing. Only an authorized broker connection is saved; existing screener data source is unchanged.</p>
  <div id="sfp-broker-grid" class="sfp-broker-grid">Loading…</div>
  <p id="sfp-broker-feedback" class="sfp-broker-message" role="status"></p>
 </div>
</div>
<script>
function sfpCloseBroker(){document.getElementById('sfp-broker-overlay').classList.remove('open')}
async function sfpOpenBroker(){
 document.getElementById('sfp-broker-overlay').classList.add('open');
 const grid=document.getElementById('sfp-broker-grid');grid.textContent='Loading…';
 try{const r=await fetch('/api/brokers/status',{credentials:'same-origin'});if(!r.ok)throw Error('Please log in again');const j=await r.json();grid.replaceChildren();
 for(const b of j.brokers){const card=document.createElement('div');card.className='sfp-broker-item';const name=document.createElement('strong');name.textContent=b.name;const state=document.createElement('p');state.className='sfp-broker-message';state.textContent=b.connected?'● Connected':'Not connected';const btn=document.createElement('button');btn.textContent=b.connected?'Disconnect':'Connect / Test';btn.onclick=()=>sfpBrokerAction(b.id,b.connected,btn);card.append(name,state,btn);grid.append(card)}
 }catch(e){grid.textContent=e.message}
}
async function sfpBrokerAction(id,connected,btn){
 const feedback=document.getElementById('sfp-broker-feedback');feedback.textContent='';btn.disabled=true;
 try{const url=connected?'/api/brokers/disconnect/'+id:'/api/brokers/connect/'+id;const r=await fetch(url,{method:connected?'POST':'GET',credentials:'same-origin',redirect:'manual'});
 if(!connected && (r.type==='opaqueredirect'||r.status>=300&&r.status<400)){window.location.href=url;return}
 const data=await r.json();if(!r.ok)throw Error(data.error||'Connection failed');sfpOpenBroker();
 }catch(e){feedback.textContent=e.message;btn.disabled=false}
}
if(new URLSearchParams(location.search).get('broker_connected')){window.addEventListener('load',()=>sfpOpenBroker())}
</script>
<style>
#za-dialog,#auto-zone-dialog{box-sizing:border-box!important;width:min(94vw,540px)!important;padding:26px!important;background:#101b26!important;color:#e8f0fa!important;border:1px solid #304256!important;border-radius:22px!important;box-shadow:0 24px 90px #0009;font-size:14px;line-height:1.5}#za-dialog::backdrop,#auto-zone-dialog::backdrop{background:#050a12b8;backdrop-filter:blur(5px)}#za-dialog h2,#auto-zone-dialog h2{font-size:23px;margin:0 0 18px;font-weight:750}#za-dialog label,#auto-zone-dialog label{display:block;font-size:13px;color:#aebed0;margin:9px 0}#za-dialog select,#za-dialog input:not([type=checkbox]),#auto-zone-dialog select,#auto-zone-dialog input:not([type=checkbox]){display:block;width:100%;box-sizing:border-box;min-height:44px;margin-top:6px;background:#0a1420;color:#eef5ff;border:1px solid #35475b;border-radius:10px;padding:10px 12px;font-size:14px}#za-dialog input[type=checkbox],#auto-zone-dialog input[type=checkbox]{accent-color:#38bdf8;margin-right:8px}#za-title{padding:14px;background:#172b3b;border:1px solid #304b60;border-radius:12px;font-weight:700;font-size:16px}#za-choices,#az-tfs,#az-bias{padding:10px 14px;background:#142331;border:1px solid #293d50;border-radius:12px}#za-zone-help{font-size:12px;color:#92a6bb}#za-dialog .filter-btn,#auto-zone-dialog .filter-btn{padding:9px 13px;border-radius:9px;min-height:36px;font-size:12px;border:1px solid #344b61;background:#192b3c;color:#e5effa}#za-save,#auto-zone-dialog button[onclick="azSave(true)"]{background:#38bdf8!important;color:#082032!important;font-weight:750;width:100%;margin:12px 0 8px;min-height:44px!important}#za-list{max-height:200px;overflow:auto}#za-list p{padding:10px 12px;background:#142331;border-radius:10px;font-size:12px;overflow-wrap:anywhere}#za-dialog h3{margin-top:20px;font-size:14px}#za-status,#az-status,#za-tg-status,#az-tg-status{font-size:12px;color:#9db3c9;overflow-wrap:anywhere} .alert-connection{padding:12px;background:#142331;border:1px solid #30465b;border-radius:12px;display:flex;flex-wrap:wrap;gap:6px}.alert-connection button:first-child{background:#1678a6!important}.alert-connection[hidden]{display:none!important}
</style><dialog id="za-dialog" style="margin:auto;width:min(92vw,560px);max-height:85vh;overflow:auto;background:var(--panel);color:var(--strong-text);border:var(--glass-border);border-radius:16px;padding:24px"><div class="alert-modal-header"><h2>🔔 Zone Alert</h2><button type="button" class="alert-modal-x" aria-label="Close alert popup" title="Close" onclick="this.closest('dialog').close()">&times;</button></div><p id="za-title" style="margin:12px 0"></p><div id="za-choices" style="display:grid;gap:10px"></div><p id="za-zone-help" style="margin:12px 0">Other timeframes appear when their scanner results are loaded.</p><label>Trigger<select id="za-trigger" class="universe-dropdown" onchange="zaMode()"><option value="touch">Price enters zone</option><option value="near">Within 1% or inside zone</option><option value="above">Custom price — at or above</option><option value="below">Custom price — at or below</option></select></label><div id="za-custom"><label>Stock symbol<input id="za-symbol" class="search-box" placeholder="BEL"></label><label>Enter your target price (₹)<input id="za-price" class="search-box" placeholder="e.g. 400.50" inputmode="decimal" type="number" min="0.01" step="0.01"></label></div><label>Delivery channel<select id="za-channel" class="universe-dropdown"><option value="telegram">Telegram</option><option value="whatsapp">WhatsApp</option></select></label><div class="alert-connection"><button type="button" class="filter-btn" onclick="tgConnect('za')">Connect Telegram</button> <button type="button" class="filter-btn" onclick="tgCheck('za')">Check connection</button> <button type="button" class="filter-btn" onclick="tgTest('za')">Test</button> <button type="button" class="filter-btn" onclick="tgDisconnect('za')">Disconnect</button></div><p id="za-tg-status" role="status"></p><label>WhatsApp number<input id="za-phone" class="search-box" placeholder="+91" type="tel"></label><p style="margin:12px 0"><label><input id="za-consent" type="checkbox"> I consent to alerts on my own account.</label></p><button class="filter-btn" type="button" id="za-save" onclick="zaSave()">Create Alert</button> <p id="za-status" role="status" style="margin:12px 0"></p><div id="za-list" hidden></div></dialog><script>
const za=id=>document.getElementById('za-'+id); let zaRows=[];
async function zaReq(data){const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),20000);try{const r=await fetch('/api/zone-whatsapp',{credentials:'same-origin',signal:controller.signal,...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-SFP-Alert':'1'},body:JSON.stringify(data)})});let j;try{j=await r.json()}catch(e){throw Error('Server returned HTTP '+r.status+' — check server logs or log in again');}if(!r.ok)throw Error(j.message||'Request failed: HTTP '+r.status);return j;}catch(e){if(e.name==='AbortError')throw Error('Request timed out. Check My Alerts before retrying.');throw e;}finally{clearTimeout(timer);}}
async function zaList(){const d=await zaReq();za('list').replaceChildren(...d.alerts.filter(a=>a.status==='armed').map(a=>{const p=document.createElement('p');p.style.margin='8px 0';p.textContent=`${a.symbol} | ${a.tf==='price'?`Target ₹${a.low} (${a.trigger})`:`${a.tf} | ${a.bias} | ${a.low}–${a.high}`} | ${a.status} `;if(a.status==='armed'){const b=document.createElement('button');b.className='filter-btn';b.textContent='Cancel';b.onclick=async()=>{try{await zaReq({cancel:a.id});await zaList()}catch(e){za('status').textContent=e.message}};p.append(b)}return p}));if(!d.configured)za('status').textContent+=(za('status').textContent?' — ':'')+'Notification API or worker not configured';}
function zoneAlertOpen(i){const z=rawZonesData[i];if(!z)return;zaRows=[{...z,tf:currentZoneTF}];for(const tf of CONFLUENCE_TFS){if(tf===currentZoneTF)continue;const c=zoneResponseCache.get(`${currentUniverse}:${tf}`);if(c&&Date.now()-c.savedAt<ZONE_RESPONSE_TTL_MS)for(const x of c.data)if(x.symbol===z.symbol&&x.bias===z.bias)zaRows.push({...x,tf});}za('title').textContent=z.symbol+' — '+z.bias;za('symbol').value=z.symbol;za('price').value='';za('trigger').value='touch';zaMode();za('choices').replaceChildren(...zaRows.map((x,i)=>{const l=document.createElement('label'),c=document.createElement('input');c.type='checkbox';c.value=i;c.checked=i===0;l.append(c,` ${CONFLUENCE_NAMES[x.tf]||x.tf} | ₹${Math.min(x.proximal,x.distal)}–₹${Math.max(x.proximal,x.distal)}`);return l}));za('consent').checked=false;za('status').textContent='';za('dialog').showModal();tgToggle('za');zaList().catch(e=>za('status').textContent=e.message);}
function zaMode(){const custom=["above","below"].includes(za("trigger").value);za("custom").style.display=custom?"grid":"none";za("choices").style.display=custom?"none":"grid";za("zone-help").style.display=custom?"none":"";}
function customPriceOpen(){zaRows=[];za('choices').replaceChildren();za('title').textContent='Custom stock price alert — enter your own target';za('symbol').value='';za('price').value='';za('trigger').value='above';zaMode();za('channel').value='telegram';tgToggle('za');za('consent').checked=false;za('status').textContent='';za('dialog').showModal();tgToggle('za');zaList().catch(e=>za('status').textContent=e.message);}
async function zaSave(){const btn=document.getElementById('za-save');if(btn.disabled)return;const status=za('status');status.setAttribute('role','status');status.style.color='var(--strong-text)';const trigger=za('trigger').value,phone=za('phone').value.trim(),symbol=za('symbol').value.trim().toUpperCase(),price=Number(za('price').value),zones=[...za('choices').querySelectorAll('input:checked')].map(c=>zaRows[Number(c.value)]);if(za('channel').value==='whatsapp'&&!/^[1-9][0-9]{9,14}$/.test(phone.replace(/[ +()-]/g,''))){status.textContent='Enter a valid WhatsApp mobile number.';return;}if(!za('consent').checked){status.textContent='Please tick alert consent.';return;}if(['above','below'].includes(trigger)?(!symbol||!Number.isFinite(price)||price<=0):!zones.length){status.textContent='Select a zone or enter a valid stock and target price.';return;}btn.disabled=true;btn.textContent='Saving alert…';status.textContent='Saving your alert…';try{const d=await zaReq({zones,symbol,price,phone,channel:za('channel').value,consent:true,trigger});status.textContent=d.message||'Alert saved';try{await zaList();}catch(e){status.textContent=(d.message||'Alert saved')+' — list refresh failed: '+e.message;}}catch(e){status.textContent=e.message;status.style.color='var(--red)';}finally{btn.disabled=false;btn.textContent='Create Alert';}}

</script><dialog id="auto-zone-dialog" style="margin:auto;width:min(92vw,520px);max-height:85vh;overflow:auto;background:var(--panel);color:var(--strong-text);border:var(--glass-border);border-radius:16px;padding:24px"><div class="alert-modal-header"><h2>🔔 Automatic Zone Alerts</h2><button type="button" class="alert-modal-x" aria-label="Close alert popup" title="Close" onclick="this.closest('dialog').close()">&times;</button></div><p style="margin:12px 0">Monitor all F&amp;O stocks automatically during market hours. Only the nearest valid demand and supply zone per stock across selected timeframes is monitored. Wick distance is measured from the distal price; broken zones are excluded based on current price. Maximum 20 accepted or pending alerts per day. Failed deliveries can retry during market hours.</p><div style="display:grid;gap:12px"><div id="az-bias"><label><input type="checkbox" value="DEMAND" checked> Demand</label> <label><input type="checkbox" value="SUPPLY" checked> Supply</label></div><div id="az-tfs" style="display:grid;gap:6px"><label><input type="checkbox" value="day" checked> Daily</label><label><input type="checkbox" value="week" checked> Weekly</label><label><input type="checkbox" value="month"> Monthly</label><label><input type="checkbox" value="quarter" checked> Quarterly</label><label><input type="checkbox" value="halfyear"> Half-yearly</label></div><label>Distance<select id="az-distance" class="universe-dropdown"><option>0.25</option><option>0.5</option><option selected>1</option><option>2</option></select> %</label><label>Reference level<select id="az-edge" class="universe-dropdown"><option value="proximal">Proximal (early alert)</option><option value="distal" selected>Distal / wick</option></select></label><label><input type="checkbox" id="az-tested"> Include tested (1×) zones; fresh always included</label><label>Delivery channel<select id="az-channel" class="universe-dropdown"><option value="telegram">Telegram</option><option value="whatsapp">WhatsApp</option></select></label><div class="alert-connection"><button type="button" class="filter-btn" onclick="tgConnect('az')">Connect Telegram</button> <button type="button" class="filter-btn" onclick="tgCheck('az')">Check connection</button> <button type="button" class="filter-btn" onclick="tgTest('az')">Test</button> <button type="button" class="filter-btn" onclick="tgDisconnect('az')">Disconnect</button></div><p id="az-tg-status" role="status"></p><label>WhatsApp number<input id="az-phone" type="tel" class="search-box" placeholder="+91"></label><label><input type="checkbox" id="az-consent"> I consent to alerts on my own account</label><div id="az-status" role="status" aria-live="polite" style="padding:12px;border:1px solid #344b61;border-radius:10px;position:sticky;bottom:0;background:#101b26"></div><div><button type="button" id="az-enable" class="filter-btn" onclick="azSave(true)">Activate / Save</button> <button type="button" id="az-disable" class="filter-btn" onclick="azSave(false)">Disable</button></div></div></dialog>
<script>
const az=id=>document.getElementById('az-'+id);
async function azRequest(data){const r=await fetch('/api/auto-zone-alerts',{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(20000),...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-SFP-Alert':'1'},body:JSON.stringify(data)})});let j;try{j=await r.json()}catch(e){throw Error('Alert service unavailable (HTTP '+r.status+'). Check server and sign in again.')}if(!r.ok)throw Error(j.message||'Request failed');return j;}
function azMessage(msg,color){az('status').textContent=msg;az('status').style.color=color;}
function azStatus(d){const active=d.settings.enabled;azMessage(active?(d.configured?'ACTIVE — settings saved; monitoring after zone scan':'ACTIVE — saved, but delivery is not configured'):'DISABLED',active&&d.configured?'#2ecc71':'#fbbf24');az('enable').textContent=active?'Update active settings':'Activate / Save';az('disable').disabled=!active;}
function azBusy(b){az('enable').disabled=b;az('disable').disabled=b;}
async function azOpen(){document.getElementById('auto-zone-dialog').showModal();azBusy(true);azMessage('Loading saved settings…','#9db3c9');try{const d=await azRequest();const s=d.settings;const phone=s.phone||'';az('channel').value=phone.startsWith('T')||!phone?'telegram':'whatsapp';az('phone').value=phone.startsWith('T')?'':phone;tgToggle('az');az('distance').value=s.distance;az('edge').value=s.edge;az('tested').checked=s.tested;az('consent').checked=!!s.enabled;for(const [id,values] of [['bias',s.biases],['tfs',s.tfs]])az(id).querySelectorAll('input').forEach(x=>x.checked=values.includes(x.value));azBusy(false);azStatus(d);if(az('channel').value==='telegram')tgCheck('az');}catch(e){azBusy(false);azMessage(e.message,'#ff7777');}}
async function azSave(enabled){const selected=id=>Array.from(az(id).querySelectorAll('input:checked'),x=>x.value);const data={enabled,channel:az('channel').value,phone:az('phone').value,biases:selected('bias'),tfs:selected('tfs'),distance:Number(az('distance').value),edge:az('edge').value,tested:az('tested').checked,consent:az('consent').checked};azBusy(true);azMessage('Saving settings…','#9db3c9');try{if(enabled){if(!data.biases.length||!data.tfs.length)throw Error('Select at least one zone type and timeframe');if(!data.consent)throw Error('Tick the consent checkbox first');if(data.channel==='telegram'){const t=await tgReq();if(!t.connected)throw Error('Connect Telegram and press Start first');}}const d=await azRequest(data);azBusy(false);azStatus(d);}catch(e){azBusy(false);azMessage(e.message,'#ff7777');}}
</script>
<script>
async function tgReq(action){const r=await fetch('/api/telegram-link',action?{method:'POST',headers:{'Content-Type':'application/json','X-SFP-Alert':'1'},body:JSON.stringify({action})}:{});let j;try{j=await r.json()}catch(e){throw Error('Telegram service unavailable (HTTP '+r.status+'). Check server version and sign in again.')}if(!r.ok)throw Error(j.message||'Telegram request failed');return j;}
function tgStatus(p,msg){document.getElementById(p+'-tg-status').textContent=msg;}
async function tgConnect(p){try{const d=await tgReq('connect');const a=document.createElement('a');a.href=d.url;a.target='_blank';a.rel='noopener noreferrer';a.textContent='Open Telegram bot and press Start';const el=document.getElementById(p+'-tg-status');el.replaceChildren(a); }catch(e){tgStatus(p,e.message)}}
async function tgCheck(p){try{const d=await tgReq();tgStatus(p,d.connected?(d.configured?'Telegram connected — worker enabled':'Telegram linked — worker disabled; check server settings'):d.configured?'Not connected — open bot and press Start':'Telegram bot not configured');}catch(e){tgStatus(p,e.message)}}
async function tgTest(p){try{tgStatus(p,(await tgReq('test')).message)}catch(e){tgStatus(p,e.message)}}
async function tgDisconnect(p){try{await tgReq('disconnect');tgStatus(p,'Disconnected — Telegram alerts paused')}catch(e){tgStatus(p,e.message)}}
function tgToggle(p){const telegram=document.getElementById(p+'-channel').value==='telegram';document.getElementById(p+'-phone').closest('label').style.display=telegram?'none':'';const status=document.getElementById(p+'-tg-status');status.previousElementSibling.hidden=!telegram;status.hidden=!telegram;}
for(const p of ['za','az']){document.getElementById(p+'-channel').addEventListener('change',()=>tgToggle(p));tgToggle(p);}
</script><dialog id="history-dialog" style="margin:auto;width:min(94vw,820px);max-height:85vh;overflow:auto;background:#101b26;color:#e8f0fa;border:1px solid #304256;border-radius:20px;padding:24px"><div style="display:flex;justify-content:space-between;align-items:center"><h2>Alerts History</h2><button type="button" class="alert-modal-x" aria-label="Close alerts history" title="Close" onclick="this.closest('dialog').close()">&times;</button></div><p style="opacity:.7;margin:12px 0">Manage saved alerts and review notification attempts.</p><div style="display:flex;gap:8px;flex-wrap:wrap"><select id="history-filter" class="universe-dropdown" onchange="historyRender()"><option value="all">All saved alerts</option><option value="armed">Active</option><option value="accepted">Triggered / accepted</option><option value="failed">Failed</option><option value="cancelled">Cancelled</option><option value="delivery">Notification history</option></select><button class="filter-btn" onclick="historyLoad()">Refresh</button></div><p id="history-status" role="status"></p><div id="history-rows" style="display:grid;gap:10px;margin-top:16px"></div></dialog><script>
let historyAlerts=[],historyDeliveries=[];
function historyOpen(){document.getElementById('history-dialog').showModal();historyLoad();}
async function historyLoad(){const st=document.getElementById('history-status');st.textContent='Loading…';try{const a=await zaReq();historyAlerts=a.alerts;historyDeliveries=[];historyRender();const r=await fetch('/api/alert-history');if(!r.ok)throw Error('Notification history unavailable');historyDeliveries=(await r.json()).deliveries;historyRender();st.textContent='';}catch(e){st.textContent=e.message;}}
function historyRender(){const f=document.getElementById('history-filter').value,root=document.getElementById('history-rows');root.replaceChildren();const rows=f==='delivery'?historyDeliveries:historyAlerts.filter(a=>f==='all'||a.status===f);for(const a of rows){const card=document.createElement('div');card.style.cssText='border:1px solid #304256;border-radius:12px;padding:14px;display:grid;gap:8px';const head=document.createElement('strong');head.textContent=(a.symbol||'Notification')+' · '+(a.status==='accepted'?'Accepted by provider':a.status==='armed'?'Active':a.status);const detail=document.createElement('div');detail.textContent=f==='delivery'?[a.timestamp,a.channel,a.kind,a.detail].filter(Boolean).join(' | '):a.tf==='price'?`Target ₹${a.low} · ${a.trigger}`:`${a.tf} · ${a.bias} · ₹${a.low}–₹${a.high}`;card.append(head,detail);if(f!=='delivery'&&a.status==='armed'){const b=document.createElement('button');b.className='filter-btn';b.textContent='Cancel alert';b.onclick=async()=>{try{await zaReq({cancel:a.id});await historyLoad()}catch(e){document.getElementById('history-status').textContent=e.message}};card.append(b);}root.append(card);}if(!rows.length)root.textContent='No alerts in this category.';}
</script><script>fetch('/admin/access-status').then(r=>r.json()).then(d=>{if(d.admin)document.getElementById('adminAccessLink').style.display='flex'}).catch(()=>{});</script>
<style id="sfp-complete-theme">
:root[data-theme="dark"]{color-scheme:dark;--accent-rgb:246,170,42;--surface-alt:#14232c}
:root[data-theme="light"]{color-scheme:light;--accent-rgb:167,100,10;--surface-alt:#eef3f8}
:root[data-theme="ocean"]{color-scheme:dark;--bg:#061a2b;--panel:#10334d;--sidebar-bg:#081f32;--ticker-bg:#081f32;--th-bg:#153b56;--input-bg:#0a263b;--border:#285a77;--text:#c1dcec;--muted:#9abbd0;--strong-text:#edfaff;--primary:#44c9ff;--green:#35dfa0;--red:#ff7182;--bar-bg:#0a263b;--bar-track:#24516c;--hover-bg:#17405a;--accent-rgb:68,201,255;--surface-alt:#153b56;--glass-shadow:0 8px 24px #0003}
:root[data-theme="amoled"]{color-scheme:dark;--bg:#000;--panel:#090909;--sidebar-bg:#000;--ticker-bg:#000;--th-bg:#141414;--input-bg:#101010;--border:#303030;--text:#d0d0d0;--muted:#a5a5a5;--strong-text:#fff;--primary:#bfc5ce;--green:#20cf83;--red:#ff6675;--bar-bg:#101010;--bar-track:#292929;--hover-bg:#191919;--accent-rgb:191,197,206;--surface-alt:#141414;--glass-shadow:none}
:root[data-theme]{--glass-border:1px solid var(--border);--card:var(--panel);--gold-glow:rgba(var(--accent-rgb),.18)}
:root[data-theme] body{background:var(--bg)!important;color:var(--text)}
:root[data-theme] body::before{background-image:linear-gradient(to right,rgba(var(--accent-rgb),.025) 1px,transparent 1px),linear-gradient(to bottom,rgba(var(--accent-rgb),.025) 1px,transparent 1px)}
:root[data-theme] body::after{background:radial-gradient(420px circle at var(--sf-mouse-x,50%) var(--sf-mouse-y,40%),rgba(var(--accent-rgb),.06),transparent 75%)}
:root[data-theme] :is(.panel,.toolbar,.kpi-card,.movers-panel,.table-container){background:var(--panel)!important;border-color:var(--border)!important;box-shadow:var(--glass-shadow)}
:root[data-theme] :is(.sidebar,.bottom-nav){background:var(--sidebar-bg)!important;border-color:var(--border)!important}
:root[data-theme] .market-ticker-container{background:var(--ticker-bg)!important;border-color:var(--border)!important}
:root[data-theme] :is(th,option){background:var(--th-bg)!important;color:var(--strong-text)!important}
:root[data-theme] :is(input:not([type=checkbox]):not([type=radio]),select,textarea,.filter-btn,.toggle-row){background-color:var(--input-bg)!important;color:var(--strong-text);border-color:var(--border);accent-color:var(--primary)}
:root[data-theme] :is(.nav-btn.active,.filter-btn.active,.barchart-row.selected){background:rgba(var(--accent-rgb),.12)!important;color:var(--primary)!important;border-color:var(--primary)!important;box-shadow:none}
:root[data-theme] :is(.brand,.sfp-brand-name>span,.watchlist-btn.starred){color:var(--primary)!important;text-shadow:none}
:root[data-theme] .sfp-brand-mark{background:var(--surface-alt);color:var(--primary);border-color:var(--primary);box-shadow:none}
:root[data-theme] .kpi-card::before{background:linear-gradient(90deg,transparent,var(--primary),transparent)}
:root[data-theme] .sf-line-track{background:var(--bar-track)}
:root[data-theme] .sf-line-track::after{background:linear-gradient(90deg,transparent,var(--primary),transparent);box-shadow:none}
:root[data-theme] .sf-skeleton{background:linear-gradient(90deg,var(--panel),var(--surface-alt),var(--panel));background-size:220% 100%}
:root[data-theme] .radar-beam{background:conic-gradient(from 0deg,rgba(var(--accent-rgb),.4),transparent 60deg)}
:root[data-theme] .radar-container{border-color:rgba(var(--accent-rgb),.3);box-shadow:none}
:root[data-theme] .badge-gold{background:rgba(var(--accent-rgb),.12)}
:root[data-theme] .ticker-item{border-color:var(--border)}
#theme-control{display:flex;align-items:center;flex-shrink:0;height:100%;border-left:1px solid var(--border)}
#theme-swatches{display:flex;align-items:center;justify-content:flex-end;gap:9px;max-width:0;opacity:0;overflow:hidden;padding:0;transition:max-width .28s ease,opacity .2s ease,padding .28s ease;pointer-events:none}
#theme-control.expanded #theme-swatches{max-width:160px;opacity:1;padding:4px 9px;pointer-events:auto}
#theme-swatches .theme-swatch{flex:0 0 24px;width:24px;height:24px;padding:0;border:1px solid #64748b;border-radius:50%;background:var(--swatch-accent);cursor:pointer;position:relative}
#theme-swatches .theme-swatch[data-mode="light"]{background:#fff}
#theme-swatches .theme-swatch[data-mode="amoled"]{background:#000}
#theme-swatches .theme-swatch span{display:none}
#theme-swatches .theme-swatch[aria-pressed="true"]{outline:2px solid var(--primary);outline-offset:2px}
#theme-swatches .theme-swatch:focus-visible,#theme-arrow:focus-visible{outline:2px solid var(--primary);outline-offset:-2px}
#theme-arrow{display:grid;place-items:center;width:38px;height:100%;background:transparent;color:var(--strong-text);border:0;cursor:pointer;flex-shrink:0}
#theme-arrow svg{transition:transform .28s ease}#theme-control.expanded #theme-arrow svg{transform:rotate(180deg)}
@media(prefers-reduced-motion:reduce){#theme-swatches,#theme-arrow svg{transition:none}}
</style>
<style id="sfp-mobile-pro">
@media(max-width:1024px){
 .bottom-nav{display:flex!important;position:fixed!important;bottom:0;left:0;right:0;min-height:64px!important;padding:4px 4px calc(4px + env(safe-area-inset-bottom,0px))!important;background:var(--sidebar-bg)!important;box-shadow:0 -4px 20px #0003;z-index:900!important}
 .main-wrapper{height:100dvh!important;padding-bottom:calc(72px + env(safe-area-inset-bottom,0px))!important}
 .bottom-nav .bnav-btn{font-size:11px!important;min-height:48px!important;gap:4px!important;border-radius:9px}
 .bottom-nav .bnav-btn.active{background:var(--hover-bg);color:var(--primary)!important}
 .sidebar{overflow-y:auto!important;overscroll-behavior:contain}.sidebar .nav-btn{flex-shrink:0}
}
@media(max-width:760px){
 .main-wrapper main{padding:10px 10px 20px!important;overscroll-behavior-y:contain}
 .panel,.toolbar,.table-container,.kpi-card{box-shadow:none!important;backdrop-filter:none!important}
 body::before{animation:none!important}body::after{display:none!important}
 .filter-btn,.toolbar select,.toolbar input,.search-box{min-height:44px!important;font-size:14px!important}
 .filter-wrapper{scrollbar-width:thin!important}.filter-wrapper .filter-btn{flex-shrink:0}
 #view-zones > .panel > div:first-child > div:nth-child(2){display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr));width:100%;gap:8px!important}
 #view-zones select{width:100%!important;min-width:0!important;min-height:44px;font-size:13px!important}
 #zones-search,#tf-buttons-wrapper{grid-column:1/-1;width:100%!important}
 #view-pullback .toolbar{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px!important}
 #view-pullback .toolbar label{min-width:0;display:grid;gap:5px}#view-pullback .toolbar select{width:100%!important;min-width:0}
 :is(#view-scr,#view-zones,#view-pullback,#view-watchlist) .table-container:has(>table>tbody:is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody)){max-height:none!important;min-height:0!important;overflow:visible!important;background:transparent!important;border:0!important}
 table:has(>tbody:is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody)){display:block!important;min-width:0!important;width:100%!important;white-space:normal!important}
 table:has(>tbody:is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody))>thead{display:block!important;overflow-x:auto;margin-bottom:8px;scrollbar-width:thin}
 table:has(>tbody:is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody))>thead>tr{display:flex!important;width:max-content;gap:4px}
 table:has(>tbody:is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody))>thead th{position:static!important;font-size:10px!important;padding:8px!important;border-radius:6px;white-space:nowrap}
 :is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody){display:grid!important;gap:10px;width:100%}
 :is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody)>tr{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 10px;padding:12px!important;background:var(--panel)!important;border:1px solid var(--border);border-radius:12px;min-width:0}
 :is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody)>tr>td{display:flex!important;flex-direction:column;align-items:flex-start;justify-content:center;gap:4px;position:static!important;background:transparent!important;box-shadow:none!important;min-width:0;white-space:normal!important;overflow-wrap:anywhere;text-align:left!important;padding:9px 0!important;font-size:13px!important;border-bottom:1px solid var(--border)}
 :is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody)>tr>td[data-mobile-label]::before{content:attr(data-mobile-label);font-family:'Plus Jakarta Sans',sans-serif;font-size:10px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}
 :is(#tbody,#watchlist-tbody)>tr>td:nth-child(2),:is(#zones-tbody,#pb-tbody)>tr>td:first-child{grid-column:1/-1;order:-2;font-size:16px!important;font-weight:700}
 :is(#tbody,#watchlist-tbody)>tr>td:first-child{order:-1;grid-column:1/-1;padding:0!important;border:0;align-items:flex-end;margin-top:-5px}
 :is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody)>tr>td[colspan]{grid-column:1/-1;display:block!important;text-align:center!important;padding:22px 8px!important;border:0}
 :is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody) .badge{white-space:normal;font-size:10px!important;line-height:1.4}
 :is(#tbody,#zones-tbody,#pb-tbody,#watchlist-tbody) button{min-height:36px;max-width:100%}
 dialog{max-width:calc(100vw - 20px)!important;max-height:calc(100dvh - 30px)!important;padding:16px!important;overflow:auto!important}dialog input,dialog select{max-width:100%;font-size:16px!important}
 #theme-arrow{width:44px!important}.market-ticker-container{min-height:48px!important}
}
@media(max-width:360px){.bottom-nav .bnav-btn{font-size:9px!important}#view-zones > .panel > div:first-child > div:nth-child(2){grid-template-columns:1fr}}
</style>
<script>
(()=>{const ids=['tbody','zones-tbody','pb-tbody','watchlist-tbody'];function labelRows(body){const headers=Array.from(body.closest('table').querySelectorAll('thead th'),h=>h.textContent.trim().replace(/[↕▼↑↓]/g,'').trim());for(const row of body.rows){if(row.cells.length!==headers.length)continue;Array.from(row.cells).forEach((cell,i)=>{if(cell.dataset.mobileLabel!==headers[i])cell.dataset.mobileLabel=headers[i]})}}function init(){for(const id of ids){const body=document.getElementById(id);if(!body)continue;labelRows(body);new MutationObserver(()=>labelRows(body)).observe(body,{childList:true,subtree:true})}}if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init()})();
</script>
</body></html>
