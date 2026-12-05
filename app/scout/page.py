"""The scout page served by app/scout/server.py: one HTML document with its styles and script.

``TECHSCOUT_CONVERSATION=on`` adds the chat (#579, #590): ``PAGE`` then carries a second style and script that take over
sending, the thread and Recent. With the switch off, the default, ``PAGE`` is exactly the single-search page.
"""
import os

SWITCH = 'TECHSCOUT_CONVERSATION'
# Colour tokens and brand mark from the retired React workspace (archive/react-ui: frontend/src/styles.css and App.tsx).
PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content">
<meta name="color-scheme" content="light dark">
<title>TechScout demo</title>
<style>
:root{color-scheme:light;--bg:#f9f9fb;--side:#f0f1f5;--surface:#ffffff;--text:#161923;--muted:#646b78;--border:#e4e6ec;--accent:#315ef5;--accent-hover:#254bd1;--blue:#315ef5;--active:#e8edff;--avatar:#dce4ff;--warning-bg:#fff1d6;--warning-text:#75500c;--success-bg:#e5f4eb;--success-text:#18633c;--success-border:#b4d9c3;--error-bg:#fff0ef;--error-text:#a12624;--error-border:#edb9b5}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--bg:#14161b;--side:#1a1d24;--surface:#20242d;--text:#f0f1f5;--muted:#a4adbd;--border:#343a46;--blue:#9aafff;--active:#2b3659;--avatar:#293656;--warning-bg:#392c19;--warning-text:#f5cf88;--success-bg:#19382c;--success-text:#a3e2be;--success-border:#365b48;--error-bg:#3b2024;--error-text:#ffb4b2;--error-border:#74434a}}
:root[data-theme=dark]{color-scheme:dark;--bg:#14161b;--side:#1a1d24;--surface:#20242d;--text:#f0f1f5;--muted:#a4adbd;--border:#343a46;--blue:#9aafff;--active:#2b3659;--avatar:#293656;--warning-bg:#392c19;--warning-text:#f5cf88;--success-bg:#19382c;--success-text:#a3e2be;--success-border:#365b48;--error-bg:#3b2024;--error-text:#ffb4b2;--error-border:#74434a}
*,*::before,*::after{box-sizing:border-box}
html,body{margin:0;overscroll-behavior:none}
body{font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg);color:var(--text);-webkit-tap-highlight-color:transparent}
button,input,textarea,select{font:inherit;color:inherit}
button{cursor:pointer;touch-action:manipulation}
button:disabled{opacity:.6;cursor:wait}
:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
[hidden]{display:none!important}
svg{display:block}
a{color:var(--blue)}
.icons{position:absolute;width:0;height:0;overflow:hidden}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}
.skip-link{position:absolute;z-index:2;top:8px;left:8px;padding:9px 15px;background:var(--surface);color:var(--text);transform:translateY(-200%)}
.skip-link:focus{transform:none}
.frame{container:techscout/inline-size}
.app{display:flex;height:100vh;height:100dvh;overflow:hidden}
.side{flex:0 0 220px;display:flex;flex-direction:column;overflow:auto;padding:14px 10px;background:var(--side);border-right:1px solid var(--border)}
.app.side-closed .side{display:none}
.brand{display:flex;align-items:center;gap:9px;margin-bottom:16px;padding:4px 10px;font-size:20px;letter-spacing:-1px;font-weight:750;white-space:nowrap;color:var(--text);text-decoration:none}
.brand-dot{color:var(--blue)}
.logo{display:grid;place-items:center;flex:none;width:28px;height:28px;border-radius:8px;background:var(--accent)}
.logo svg{width:100%;height:100%}
.new{display:flex;align-items:center;gap:10px;min-height:38px;padding:8px 10px;border:0;border-radius:9px;background:transparent;text-align:left;font-weight:500}
.new svg,.nav svg{width:17px;height:17px;flex:none}
.nav{display:flex;align-items:center;gap:11px;padding:10px 12px;min-height:42px;border:0;border-radius:9px;background:transparent;color:var(--muted);text-align:left}
a.nav{text-decoration:none}
.recent-head{display:flex;align-items:center;justify-content:space-between;min-height:30px;margin:22px 0 4px}
.recent-head h2{margin:0;font-size:13px;font-weight:600;color:var(--muted)}
.recent-toggle{display:flex;align-items:center;gap:6px;min-height:30px;padding:4px 10px;border:0;border-radius:8px;background:transparent}
.recent-toggle svg{transition:transform .15s}
.recent-toggle[aria-expanded=false] svg{transform:rotate(-90deg)}
.busy-dot{width:8px;height:8px;border-radius:50%;background:var(--blue)}
.find{display:grid;place-items:center;width:30px;height:30px;border:0;border-radius:8px;background:transparent;color:var(--muted)}
.find[aria-expanded=true]{background:var(--active);color:var(--text)}
.recent-q{width:100%;margin:2px 0 6px;padding:7px 10px;border:1px solid var(--border);border-radius:8px;background:var(--surface);font-size:13px}
#recent{margin-bottom:16px}
.recent{display:block;width:100%;overflow:hidden;padding:8px 10px;border:0;border-radius:8px;background:transparent;text-align:start;text-overflow:ellipsis;white-space:nowrap;font-size:13.5px}
span.recent{color:var(--muted)}
button.recent[aria-current=true]{background:var(--active);font-weight:600}
.running::before{content:"";display:inline-block;width:9px;height:9px;margin-inline-end:8px;vertical-align:-1px;border:2px solid var(--border);border-top-color:var(--blue);border-radius:50%;animation:spin 1s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.running::before{animation:none}.recent-toggle svg{transition:none}}
.side-nav{margin-top:auto;padding-top:10px}
.main{flex:1;min-width:0;display:flex;flex-direction:column}
.top{height:65px;flex:none;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--border);padding:0 24px}
.top-left{display:flex;gap:8px}
.top-right{display:flex;align-items:center;gap:12px;margin-inline-start:auto}
.icon-btn{display:grid;place-items:center;width:34px;height:34px;padding:0;border:1px solid var(--border);border-radius:8px;background:var(--surface)}
.icon-btn svg{width:17px;height:17px}
.content{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}
.mobile-brand,.mobile-nav,#phone-new{display:none}
.home{display:flex;flex-direction:column;justify-content:center;min-height:100%;width:min(100%,760px);margin:0 auto;padding:30px 26px 22px}
.hero{margin-top:auto;text-align:center}
.hero .logo{width:54px;height:54px;margin:0 auto 16px;border-radius:16px;box-shadow:0 8px 24px #315ef52b}
.hero h1{margin:8px 0;font-size:clamp(26px,4vw,36px);font-weight:680;line-height:1.16;letter-spacing:-1.4px}
.hero p{margin:0 0 24px;color:var(--muted);line-height:1.6}
.composer{display:flex;align-items:flex-end;gap:8px;border:1px solid var(--border);border-radius:17px;padding:8px 9px 8px 16px;background:var(--surface);box-shadow:0 4px 16px #00000006}
.composer:focus-within{border-color:var(--blue)}
.composer textarea{flex:1;min-width:0;min-height:44px;max-height:160px;padding:11px 0;border:0;background:transparent;outline:none;resize:none;line-height:1.45}
textarea::placeholder{color:var(--muted);opacity:1;white-space:nowrap}
.send{display:grid;place-items:center;flex:none;width:40px;height:40px;border:0;border-radius:11px;color:#fff;background:var(--accent)}
.send svg{width:19px;height:19px}
.state{min-height:20px;margin:6px 4px 0;font-size:13px;color:var(--muted)}
.chip{min-height:32px;padding:6px 13px;border:1px solid var(--border);border-radius:20px;background:var(--surface);font-size:12px}
.disclaimer{margin:auto 0 0;padding-top:22px;text-align:center;color:var(--muted);font-size:11px;line-height:1.6}
.page{width:min(100%,900px);margin:0 auto;padding:28px}
.page h1{font-size:29px;line-height:1.2;letter-spacing:-1px;margin:0 0 18px}
.saved-row{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:10px 0;padding:14px 18px;border:1px solid var(--border);border-radius:12px;background:var(--surface)}
.saved-row>span{min-width:0;overflow-wrap:anywhere}
.empty{padding:45px 15px;text-align:center;color:var(--muted);line-height:1.7}
.chat{width:min(100%,820px);margin:0 auto;padding:24px 26px}
.bubble{width:fit-content;max-width:85%;margin:0 0 10px auto;padding:12px 15px;border-radius:18px 18px 4px 18px;background:var(--accent);color:#fff;overflow-wrap:anywhere;white-space:pre-wrap}
.asked{width:fit-content;max-width:85%;margin:0 0 10px;padding:12px 15px;border-radius:18px 18px 18px 4px;background:var(--side);overflow-wrap:anywhere;white-space:pre-wrap}
.asked .who{display:block;font-size:11px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;color:var(--muted)}
.answer{margin:22px 0 28px;line-height:1.6}
.answer-head{display:flex;align-items:center;gap:9px;margin-bottom:11px}
.answer-head .logo{width:28px;height:28px;border-radius:9px}
.pill{display:inline-block;padding:2px 9px;border:1px solid var(--border);border-radius:20px;color:var(--muted);font-size:11px}
details.progress{border:1px solid var(--border);border-radius:12px;background:var(--surface);padding:10px 14px;margin-bottom:14px}
details.progress summary{cursor:pointer;font-weight:600;font-size:13px}
.ev{font-size:13px;color:var(--muted);margin:4px 0}.ev b{color:var(--text)}
.msg{white-space:pre-wrap;overflow-wrap:anywhere}
.note{margin:14px 0;padding:12px 15px;border:1px solid var(--border);border-radius:12px;background:var(--surface)}
.bad-panel{background:var(--error-bg);color:var(--error-text);border-color:var(--error-border)}
.answer h2{font-size:16px;letter-spacing:-.3px;margin:22px 0 10px}
.cards{display:grid;gap:12px}
.card{display:flex;align-items:center;gap:18px;min-width:0;padding:14px;border:1px solid var(--border);border-radius:14px;background:var(--surface);overflow-wrap:anywhere}
.card .info{flex:1;min-width:0}
.card .buy{flex:0 0 190px;text-align:end}
.card .shop{font-weight:700;font-size:14px}
.card .title{color:var(--muted);font-size:13px;line-height:1.4;margin-top:2px}
.price{font-size:21px;letter-spacing:-1px;font-weight:700}
.basis{font-size:11px;color:var(--muted)}
.facts{margin-top:8px;color:var(--muted);font-size:13px}
.facts span+span::before{content:"·";margin:0 7px;color:var(--muted);font-weight:400}
.caution{color:var(--warning-text);font-weight:600}
.stop{color:var(--error-text);font-weight:600}
.seller-note{display:flex;align-items:center;gap:6px;margin-top:4px;font-size:13px}
.seller-note svg{flex:none;width:15px;height:15px}
ul.gaps{margin:6px 0 0 18px;padding:0;font-size:12px;color:var(--warning-text)}
.meta{font-size:11px;color:var(--muted);margin-top:8px}
.view{display:block;margin-top:8px;padding:9px;border-radius:8px;background:var(--side);color:var(--text);text-align:center;text-decoration:none;font-weight:600;font-size:13px}
.chat-bottom{flex:none;padding:12px 24px;border-top:1px solid var(--border)}
.chat-bottom>*{width:min(100%,770px);margin-left:auto;margin-right:auto}
@media(hover:hover) and (pointer:fine){.new:hover,.nav:hover,.find:hover,button.recent:hover,.recent-toggle:hover,.icon-btn:hover,.view:hover{background:var(--active)}.chip:hover{border-color:var(--blue)}.send:hover{background:var(--accent-hover)}}
@container techscout (max-width:640px){
.side,.top-left{display:none}
.top{height:calc(56px + env(safe-area-inset-top,0px));padding:env(safe-area-inset-top,0px) 16px 0}
.icon-btn{width:44px;height:44px}
.mobile-brand{display:flex;margin:0;padding:0;font-size:19px;letter-spacing:-.8px}
#phone-new{display:grid}
.home{padding:22px 16px 20px}
.hero .logo{width:46px;height:46px;margin-bottom:12px;border-radius:14px}
.hero h1{font-size:29px}
.composer textarea{font-size:16px}
.send{width:44px;height:44px}
.chip{min-height:38px}
.mobile-nav{display:flex;flex:none;justify-content:space-around;border-top:1px solid var(--border);background:var(--surface);padding:4px 3px calc(7px + env(safe-area-inset-bottom,0px))}
.mobile-nav button{display:flex;align-items:center;justify-content:center;flex-direction:column;gap:3px;width:48%;min-height:46px;padding:4px;background:none;color:var(--muted);border:0;border-radius:9px;font-size:11px}
.mobile-nav button[aria-current=page]{color:var(--blue);font-weight:700}
.mobile-nav svg{width:21px;height:21px}
.page{padding:22px 16px}
.chat{padding:18px 16px}
.card{flex-direction:column;align-items:stretch;gap:10px}
.card .buy{flex:none;text-align:start}
.chat-bottom{padding:8px 12px}
.bubble,.asked{max-width:100%}
}
</style></head><body>
<svg class="icons" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"><defs>
<symbol id="compass" viewBox="0 0 64 64"><circle cx="32" cy="32" r="20" fill="none" stroke="white" stroke-width="2" opacity=".5"/><path d="M32 8V16 M32 48V56 M8 32H16 M48 32H56" stroke="white" stroke-width="2.5" stroke-linecap="round"/><path d="M20 34L44 19L35 43L29 35Z" fill="white"/></symbol>
<symbol id="i-scout" viewBox="0 0 24 24"><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z"/></symbol>
<symbol id="i-history" viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2"/></symbol>
<symbol id="i-shield" viewBox="0 0 24 24"><path d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6Z"/></symbol>
<symbol id="i-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>
<symbol id="i-send" viewBox="0 0 24 24"><path d="M12 19V5m-6 6 6-6 6 6" stroke-width="2"/></symbol>
<symbol id="i-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></symbol>
<symbol id="i-moon" viewBox="0 0 24 24"><path d="M21 13a9 9 0 1 1-10-10 7 7 0 0 0 10 10Z"/></symbol>
</defs></svg>
<template id="warn-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 2 20h20Zm0 7v4m0 3v.01"/></svg></template>
<a class="skip-link" href="#content">Skip to content</a>
<div class="frame"><div class="app" id="app">
<aside class="side" id="sidebar" aria-label="TechScout sidebar">
<a class="brand" href="/" aria-label="TechScout demo home"><span class="logo"><svg aria-hidden="true"><use href="#compass"/></svg></span><span>techscout<span class="brand-dot">.</span></span></a>
<button class="new" type="button" data-new><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-plus"/></svg>New search</button>
<div class="recent-head"><h2><button class="recent-toggle" id="recent-toggle" type="button" aria-expanded="true" aria-controls="recent-body"><span>Recent searches</span><span class="busy-dot" id="busy-dot" hidden><span class="sr-only">Search running</span></span><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></h2>
<button class="find" id="recent-find" type="button" aria-label="Filter recent searches" aria-expanded="false" aria-controls="recent-q"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/></svg></button></div>
<div id="recent-body"><input id="recent-q" class="recent-q" type="search" placeholder="Search recent searches" aria-label="Search recent searches" hidden>
<div id="recent"><span class="recent">No searches yet</span></div></div>
<nav class="side-nav" id="team-nav" aria-label="Team" hidden>
<a class="nav" id="team-link" href="/admin" hidden><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><use href="#i-shield"/></svg>Team console</a>
</nav>
</aside>
<main class="main">
<header class="top">
<div class="top-left">
<button class="icon-btn" id="side-toggle" type="button" aria-controls="sidebar" aria-expanded="true" aria-label="Close sidebar" title="Close sidebar"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M9.5 4.5v15"/></svg></button>
<button class="icon-btn" id="top-new" type="button" data-new aria-label="New search" title="New search" hidden><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-plus"/></svg></button>
</div>
<a class="brand mobile-brand" href="/" aria-label="TechScout demo home"><span>techscout<span class="brand-dot">.</span></span></a>
<div class="top-right">
<button class="icon-btn" id="phone-new" type="button" data-new aria-label="New search" hidden><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-plus"/></svg></button>
<button class="icon-btn" id="theme-toggle" type="button" aria-label="Switch to dark mode"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-moon"/></svg></button>
<form method="post" action="/logout" id="log-out" hidden><button class="icon-btn" aria-label="Log out" title="Log out"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h8M10 12h10M16.5 8.5 20 12l-3.5 3.5"/></svg></button></form>
</div>
</header>
<div class="content" id="content" tabindex="-1">
<section class="home" id="view-home" aria-labelledby="home-title">
<div class="hero"><span class="logo"><svg aria-hidden="true"><use href="#compass"/></svg></span>
<h1 id="home-title" tabindex="-1">Find better tech.</h1>
<p>Meet Scout, your AI shopping assistant.<br>Compare checked prices from Lebanese retailers.</p></div>
<form id="f" class="composer" aria-label="Your search"><label class="sr-only" for="text">What are you looking for?</label>
<textarea id="text" dir="auto" rows="1" placeholder="Find me the cheapest iPhone 17 under $1,000" required maxlength="1500" enterkeyhint="send"></textarea>
<button id="go" class="send" type="submit" aria-label="Search"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><use href="#i-send"/></svg></button></form>
<div id="state" class="state" role="status"></div>
<p class="disclaimer">Prices are the shops' listed prices as shown. We don't check VAT or delivery.</p>
</section>
<section class="chat" id="view-chat" aria-labelledby="chat-title" hidden>
<h1 id="chat-title" class="sr-only" tabindex="-1">Scout conversation</h1>
<div id="conv" aria-label="Conversation"></div>
<article class="answer" aria-label="Scout reply">
<div class="answer-head"><span class="logo"><svg aria-hidden="true"><use href="#compass"/></svg></span><strong>Scout</strong><span class="pill" id="which" hidden>Replay</span></div>
<details class="progress" id="progress-box" open><summary id="progress-sum">Starting...</summary><div id="progress"></div></details>
<div id="answer"></div>
</article>
</section>
<section class="page" id="view-recent" aria-labelledby="recent-title" hidden>
<h1 id="recent-title" tabindex="-1">Recent searches</h1>
<div id="saved-list"><div class="empty">Loading...</div></div>
</section>
</div>
<div class="chat-bottom" id="chat-bottom" hidden>
<form id="f2" class="composer" aria-label="Message Scout"><label class="sr-only" for="reply" id="reply-label">New search</label>
<textarea id="reply" dir="auto" rows="1" maxlength="1500" required enterkeyhint="send"></textarea>
<button id="go2" class="send" type="submit" aria-label="Send"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><use href="#i-send"/></svg></button></form>
<div id="state2" class="state" role="status"></div>
</div>
<nav class="mobile-nav" aria-label="Pages">
<button type="button" data-page="scout"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><use href="#i-scout"/></svg>Scout</button>
<button type="button" data-page="recent"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><use href="#i-history"/></svg>Recent</button>
</nav>
</main></div></div>
<script>
const $=id=>document.getElementById(id);
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined&&text!==null)e.textContent=String(text);return e}
function link(url,label){if(!/^https:\/\//.test(url||''))return el('span','',label);const a=el('a','',label);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a}
function fact(text,kind){return el('span',kind||'',text)}
const CONDITIONS={new:['New'],unknown:['Condition not confirmed','caution'],used:['Used','caution'],refurbished:['Refurbished','caution'],open_box:['Open box','caution']};
const STAGES={plan:'Read the request',search:'Searched the shops',choose:'Chose listings to open',open:'Opened listings',verify:'Checked listings',review:'Reviewed the checked offers',second_round:'Searching again'};
const NEW_PLACEHOLDER='Start a new search...';
const MAX_ALTERNATIVES=3,MAX_RECENT=10;
// live: this page's latest search {id,text,turns,status,events,result,error}, kept apart from the answer on screen
// so that a past search can be opened while it runs. openRun: the run id of the answer on screen.
let timer=null,seen=0,follows=null,live=null,openRun=null,saved=[];
// Appearance: System follows the device; the header button picks light or dark outright.
const dark=matchMedia('(prefers-color-scheme: dark)');
function isDark(t){return t==='dark'||(t!=='light'&&dark.matches)}
function applyTheme(t){theme=t;if(t==='light'||t==='dark')document.documentElement.dataset.theme=t;else delete document.documentElement.dataset.theme;
 const next=isDark(t)?'light':'dark';const b=$('theme-toggle');b.setAttribute('aria-label','Switch to '+next+' mode');b.title='Switch to '+next+' mode';
 b.querySelector('use').setAttribute('href',isDark(t)?'#i-sun':'#i-moon')}
function setTheme(t){applyTheme(t);try{localStorage.setItem('techscout-theme',t)}catch(e){}}
let theme='system';try{theme=localStorage.getItem('techscout-theme')||'system'}catch(e){}
if(theme!=='light'&&theme!=='dark')theme='system';applyTheme(theme);
// The team console marks a browser after a team member signs in there (app/scout/admin.py). Only those browsers
// show its link; the sign-in, not this marker, decides who gets in.
let team=false;try{team=localStorage.getItem('techscout-team')==='1'}catch(e){}
if(team){$('team-nav').hidden=false;$('team-link').hidden=false}
// Log out shows only in a browser signed in with the login page's cookie, which scripts cannot read: the server says so
// by sending such a browser home from /login (app/scout/login.py).
fetch('/login',{redirect:'manual'}).then(r=>{if(r.type==='opaqueredirect')$('log-out').hidden=false}).catch(()=>{});
$('theme-toggle').addEventListener('click',()=>setTheme(isDark(theme)?'light':'dark'));
dark.addEventListener('change',()=>applyTheme(theme));
function show(view,focus){for(const v of ['home','chat','recent'])$('view-'+v).hidden=v!==view;
 const page=view==='home'||view==='chat'?'scout':view;
 for(const b of document.querySelectorAll('[data-page]')){if(b.dataset.page===page)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')}
 $('chat-bottom').hidden=view!=='chat';$('phone-new').hidden=view!=='chat';
 $('content').scrollTop=0;if(view==='recent')loadSaved();
 const t=focus===false?null:document.querySelector('#view-'+view+' h1');if(t)t.focus({preventScroll:true})}
function grow(t){t.style.height='auto';t.style.height=Math.min(t.scrollHeight,160)+'px'}
for(const t of [$('text'),$('reply')]){t.addEventListener('input',()=>grow(t));
 t.addEventListener('keydown',ev=>{if(ev.key==='Enter'&&!ev.shiftKey&&!ev.isComposing){ev.preventDefault();t.form.requestSubmit()}})}
try{const q=new URLSearchParams(location.hash.slice(1)).get('q');if(q){$('text').value=q.slice(0,1500);history.replaceState(null,'',location.pathname)}}catch(e){}
function detail(j){const d=j&&j.detail;return typeof d==='string'?d:Array.isArray(d)?'Check your text: 1 to 1500 characters.':''}
function replyMode(runId){follows=runId;const r=$('reply');
 if(runId){r.placeholder='';$('reply-label').textContent='Your answer';$('go2').setAttribute('aria-label','Answer and search again')}
 else{r.placeholder=NEW_PLACEHOLDER;$('reply-label').textContent='New search';$('go2').setAttribute('aria-label','Search')}}
function conversation(turns){const box=$('conv');box.textContent='';
 for(const t of turns||[]){if(t.role==='buyer'){const d=el('div','bubble');d.dir='auto';d.appendChild(el('span','sr-only','You: '));d.appendChild(document.createTextNode(t.text));box.appendChild(d)}
  else{const d=el('div','asked');d.dir='auto';d.appendChild(el('span','who','TechScout asked'));d.appendChild(el('div','msg',t.text));box.appendChild(d)}}}
function clearAnswer(){$('answer').textContent='';$('progress').textContent='';seen=0}
// Sidebar and recent searches, open or closed: remembered in this browser only.
function stored(k){try{return localStorage.getItem(k)}catch(e){return null}}
function store(k,v){try{localStorage.setItem(k,v)}catch(e){}}
function setSide(open){$('app').classList.toggle('side-closed',!open);$('top-new').hidden=open;const b=$('side-toggle');b.setAttribute('aria-expanded',String(open));
 b.title=open?'Close sidebar':'Open sidebar';b.setAttribute('aria-label',b.title);store('techscout-side',open?'open':'closed')}
function setRecent(open){$('recent-body').hidden=!open;$('recent-find').hidden=!open;$('recent-toggle').setAttribute('aria-expanded',String(open));store('techscout-recent',open?'open':'closed')}
$('side-toggle').addEventListener('click',()=>setSide($('app').classList.contains('side-closed')));
$('recent-toggle').addEventListener('click',()=>setRecent($('recent-body').hidden));
$('recent-find').addEventListener('click',()=>{const q=$('recent-q'),open=q.hidden;q.hidden=!open;$('recent-find').setAttribute('aria-expanded',String(open));if(open)q.focus();else{q.value='';renderRecent()}});
$('recent-q').addEventListener('input',renderRecent);
$('recent-q').addEventListener('keydown',ev=>{if(ev.key==='Escape'){$('recent-find').click();$('recent-find').focus()}});
function fitHint(){$('text').placeholder=$('app').clientWidth<=640?'Cheapest iPhone 17 under $1,000':'Find me the cheapest iPhone 17 under $1,000'}
fitHint();addEventListener('resize',fitHint);
setSide(stored('techscout-side')!=='closed');setRecent(stored('techscout-recent')!=='closed');
function searching(){return !!live&&(live.status==='queued'||live.status==='running')}
// The running search comes first; one that failed stays there, because the server keeps no record of it to replay.
function rows(){return (live&&live.status!=='done'?[{run_id:live.id,text:live.text}]:[]).concat(saved)}
function openRow(x){if(live&&x.run_id===live.id)showLive();else replay(x.index)}
function renderRecent(){$('busy-dot').hidden=!searching();const box=$('recent');box.textContent='';const q=$('recent-q').value.trim().toLowerCase();
 const match=x=>!q||(x.text||'').toLowerCase().includes(q),all=rows();
 const list=all.filter(x=>x.index===undefined&&match(x)).concat(all.filter(x=>x.index!==undefined&&match(x)).slice(0,MAX_RECENT));
 if(!list.length)box.appendChild(el('span','recent',q?'No matching searches':'No searches yet'));
 for(const x of list){const on=searching()&&x.run_id===live.id||x.running===true;const b=el('button',on?'recent running':'recent',x.text);b.type='button';b.dir='auto';
  b.title=(on?'Searching now: ':'')+x.text;if(x.run_id&&x.run_id===openRun)b.setAttribute('aria-current','true');b.addEventListener('click',()=>openRow(x));box.appendChild(b)}
 renderSaved(all)}
function renderSaved(list){const box=$('saved-list');box.textContent='';
 if(!list.length){box.appendChild(el('div','empty','Finished searches will appear here.'));return}
 for(const x of list){const row=el('div','saved-row');const s=el('span');const t=el('strong',searching()&&x.run_id===live.id?'running':'',x.text);t.dir='auto';s.appendChild(t);
  const b=el('button','chip','Open');b.type='button';b.setAttribute('aria-label','Open '+x.text);b.addEventListener('click',()=>openRow(x));row.appendChild(s);row.appendChild(b);box.appendChild(row)}}
async function loadSaved(){let list=[];try{list=await (await fetch('/api/saved')).json()}catch(e){}
 saved=list;renderRecent()}
async function replay(index){let j;try{j=await (await fetch('/api/saved/'+index)).json()}catch(e){return}
 openRun=j.run_id;renderRecent();replyMode(null);clearAnswer();$('progress-box').hidden=true;$('which').hidden=false;
 conversation(j.conversation||[{role:'buyer',text:(j.request||{}).text||''}]);show('chat');
 $('answer').appendChild(el('div','note','Past search. Prices and stock may have changed since.'));render(j,{live:false})}
function showLive(focus){openRun=live.id;renderRecent();replyMode(null);clearAnswer();$('which').hidden=true;$('progress-box').hidden=true;conversation(live.turns);show('chat',focus);drawLive()}
// Progress shows only while the search runs; the answer then takes its place.
function drawLive(){const box=$('progress-box');if(searching()){if(box.hidden)box.open=true;box.hidden=false;
  for(const e of live.events.slice(seen))$('progress').appendChild(eventLine(e));seen=live.events.length;
  $('progress-sum').textContent=live.status==='running'?'Searching... '+seen+' updates':'Starting...';return}
 box.hidden=true;if(live.error)$('answer').appendChild(el('div','note bad-panel',live.error));else render(live.result,{live:true,runId:live.id})}
function busy(on){$('go').disabled=on;$('go2').disabled=on}
async function start(body,refused){
 busy(true);let r,j;
 try{r=await fetch('/api/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});j=await r.json()}
 catch(e){busy(false);refused('Could not reach the demo server.');return}
 if(!r.ok){busy(false);refused(detail(j)||'Could not start the search.');return}
 $('reply').value='';$('state').textContent='';$('state2').textContent='';
 live={id:j.run_id,text:(j.turns[0]||{}).text||body.text,turns:j.turns,status:'queued',events:[],result:null,error:null};
 showLive(false);grow($('reply'));timer=setInterval(()=>poll(j.run_id),1500)}
$('f').addEventListener('submit',ev=>{ev.preventDefault();$('state').textContent='Starting...';start({text:$('text').value},m=>{$('state').textContent=m})});
$('f2').addEventListener('submit',ev=>{ev.preventDefault();const v=$('reply').value;if(!v.trim())return;$('state2').textContent='Starting...';
 // #628 item 34: no text when the server refuses a bare "yes"; the conversation (#579) ends that refusal.
 start(follows?{text:v,follows:follows}:{text:v},m=>{$('state2').textContent=m.startsWith('Answer in words')?'':m;$('reply').focus()})});
document.addEventListener('click',ev=>{const b=ev.target.closest('button');if(!b)return;
 if(b.hasAttribute('data-new')){openRun=null;renderRecent();replyMode(null);$('text').value='';grow($('text'));$('state').textContent='';show('home',false);$('text').focus()}
 else if(b.dataset.page)show(b.dataset.page==='scout'?($('conv').childElementCount?'chat':'home'):b.dataset.page);});
function stageText(e){
 if(e.stage==='plan')return [e.status,e.brief?'brief: '+e.brief:'',(e.requirements||[]).length?'requirements: '+e.requirements.join(', '):'',(e.queries||[]).length?'queries: '+e.queries.join(', '):''].filter(Boolean).join('; ');
 if(e.stage==='search')return e.queries+' searches, '+e.leads+' leads from '+(e.shops_with_leads||0)+' shops';
 if(e.stage==='choose')return e.chosen+' listings from '+e.shops+' shops, picked by '+(e.by==='search_agent'?'the search agent':'code');
 if(e.stage==='open')return e.opened+' of '+e.asked+' listings read'+(e.slowed?', '+e.slowed+' shops asked us to slow down':'');
 if(e.stage==='verify')return e.judged+' listings judged in '+e.calls+' verifier calls';
 if(e.stage==='review')return e.action||'no decision';
 if(e.stage==='second_round')return (e.queries||[]).join(', ');
 return ''}
function eventLine(e){const d=el('div','ev');
 if(e.kind==='turn'){d.appendChild(el('b','','Step '+e.turn+' ('+e.at_s+' s): '));d.appendChild(document.createTextNode(e.notes||''))}
 else if(e.kind==='results'){d.textContent=e.results.map(x=>x.error?(x.tool+' '+(x.target||'')+': '+x.error):x.tool==='search'?('search "'+x.target+'": '+x.hits+' leads from '+x.shops+' shops'):x.tool==='open'?('opened '+(x.shop||'')+': '+(x.target||'')+(x.price?' ($'+x.price+')':'')):(x.tool+' '+(x.target||''))).join(' | ')}
 else if(e.kind==='stage'){d.appendChild(el('b','',(STAGES[e.stage]||e.stage)+' ('+e.at_s+' s)'));const t=stageText(e);if(t)d.appendChild(document.createTextNode(': '+t))}
 return d}
async function poll(id){let j;try{const r=await fetch('/api/runs/'+id);
  if(r.status===404)j={status:'error',events:[],error:'The search was lost before it finished, because the demo server restarted. Please search again.'};
  else if(!r.ok)return;else j=await r.json()}catch(e){return}
 if(!live||live.id!==id||!searching())return;
 live.status=j.status;live.events=j.events;live.result=j.result;live.error=j.error;
 if(!searching()){clearInterval(timer);timer=null;busy(false);loadSaved()}
 if(openRun===id)drawLive()}
function pageKey(u){try{const x=new URL(u);return x.hostname.replace(/^www\./,'')+x.pathname.replace(/\/+$/,'')}catch(e){return null}}
// The buyer's own link, when the checker excluded it. Other excluded and out-of-stock offers are not listed.
function buyersLink(o,r){if(o.outside_directory)return true;const key=pageKey(o.url);
 return key!==null&&(((r.request||{}).text||'').match(/https?:\/\/[^\s<>"']+/g)||[]).some(u=>pageKey(u.replace(/[).,;!?]+$/,''))===key)}
function shown(o,r){return ['best','alternative','buyer_listing'].includes(o.tier)||(o.tier==='rejected'&&buyersLink(o,r))}
function showVariant(o){const v=(o.variant||'').trim();return v&&v!=='Default Title'&&!(o.title||'').toLowerCase().includes(v.toLowerCase())}
function card(o){const c=el('article','card'),info=el('div','info'),buy=el('div','buy');c.appendChild(info);c.appendChild(buy);
 info.appendChild(el('div','shop',o.shop));info.appendChild(el('div','title',o.title+(showVariant(o)?' - '+o.variant:'')));
 buy.appendChild(el('div','price',o.price?(o.currency||'')+' '+o.price:'No price'));buy.appendChild(el('div','basis',o.price?'listed price; VAT and delivery not checked':'the shop shows no price'));
 const f=el('div','facts');f.appendChild(o.in_stock===true?fact('In stock'):o.in_stock===false?fact('Out of stock','stop'):fact('Stock not published','caution'));
 f.appendChild(fact(...(CONDITIONS[o.condition]||[o.condition,'caution'])));
 if(!(o.tier==='alternative'&&o.identity==='near'))f.appendChild(o.identity==='exact'?fact('Exact match'):o.identity==='near'?fact('Similar model'):fact('Different product','caution'));info.appendChild(f);
 if(o.outside_directory){const w=el('div','seller-note caution');w.appendChild($('warn-icon').content.cloneNode(true));w.appendChild(el('span','','Seller not reviewed by TechScout'));info.appendChild(w)}
 if(o.identity_reason&&o.identity!=='exact')info.appendChild(el('div','title',"Scout's note, not checked: "+o.identity_reason));
 const gaps=(o.gaps||[]).filter(g=>!(o.condition==='unknown'&&g==='new condition is not stated by the shop'));
 if(gaps.length){const ul=el('ul','gaps');for(const g of gaps)ul.appendChild(el('li','',g));info.appendChild(ul)}
 if((o.downgrades||[]).length)info.appendChild(el('div','meta','Checks: '+o.downgrades.join('; ')));
 const go=link(o.url,'Open at '+o.shop);go.classList.add('view');buy.appendChild(go);return c}
// A search that stopped early or could not reach shops says so: "couldn't find" alone would read as a full search.
function stoppedLine(r){const w=(r.warnings||[]).join(' ');const why=/spending limit/.test(w)?" because TechScout's spending limit for AI calls was reached":/replies could not be used/.test(w)?" because the AI's replies could not be used":/model service failed/.test(w)?' because the AI service failed':/did not finish in time/.test(w)?' because it ran out of time':'';
 return 'Scout stopped before finishing this search'+why+', so it may have missed offers.'}
function noOfferLines(r){const s=r.searches||[],failed=s.some(x=>Object.keys(x.failed||{}).length),reached=s.some(x=>x.shops_answered),out=[];
 if((r.offers||[]).some(o=>o.tier==='unavailable'))out.push('The matching offers Scout found were out of stock.');
 else if(failed&&!reached)return ["Scout couldn't search the shops this time."];
 else if(!r.fallback)out.push("Scout couldn't find a matching offer.");
 if(failed)out.push("Some shops couldn't be searched, so this was not a full search.");return out}
// Lines code adds to the answer, in the buyer's language, that the cards cannot say: why the buyer's link could not be
// read, and what is not covered or declined (always the last lines of the message).
function contractLines(r){const lines=(r.message||'').split('\n').filter(x=>x.trim()),out=[];
 for(const b of r.buyer_links||[]){const x=b.host&&lines.filter(l=>l.includes('('+b.host+')')).pop();if(x&&!out.includes(x))out.push(x)}
 const g=r.scope||{},n=((g.excluded||[]).length?1:0)+((g.declined||[]).length?1:0);if(n)out.push(...lines.slice(-n));return out}
// Notes about the summary make no sense without it, and excluded offers are not listed.
function notes(r,summary){return (r.warnings||[]).filter(w=>!/^(The model did not finish|Offers outside TechScout categories)/.test(w)&&(summary||!/^The model summary/.test(w)))}
function render(r,ctx){const box=$('answer');const p=el('div');box.appendChild(p);const offers=r.offers||[],clarify=r.status==='clarify';
 const cards=offers.some(o=>shown(o,r)&&o.tier!=='rejected'),none=!cards&&!clarify&&(r.fallback||r.status==='no_match'||r.status==='checked_unavailable'),summary=!cards&&!none;
 const say=(cls,text)=>{const m=el('div',cls,text);m.dir='auto';p.appendChild(m)};
 if(r.fallback&&!clarify)say('note',stoppedLine(r));
 if(none)for(const x of noOfferLines(r))say('msg',x);
 if(summary){if(!clarify&&r.status!=='out_of_scope'&&!(r.warnings||[]).some(w=>w.includes('not verified')))p.appendChild(el('div','ev',"Scout's note, not checked:"));say('msg',r.message)}
 else{if(r.status==='impossible')say('msg',"The exact product you asked for doesn't seem to exist.");for(const x of contractLines(r))say('msg',x)}
 if(r.question&&!clarify)p.appendChild(el('p','','Question: '+r.question));
 for(const w of notes(r,summary))p.appendChild(el('p','ev','Note: '+w));
 if(clarify){if(ctx.live){if(r.question&&(r.question!==r.message||!summary)){const q=el('p','',r.question);q.dir='auto';q.style.fontWeight='700';box.appendChild(q)}replyMode(ctx.runId);if(!$('view-chat').hidden)setTimeout(()=>$('reply').focus(),0)}
  else box.appendChild(el('div','note ev','The scout asked: '+(r.question||r.message)+' (answers are taken in live searches only)'))}
 const groups=[['best','Best matches'],['alternative','Close alternatives'],['buyer_listing','Your link: a seller TechScout has not reviewed'],['rejected','Your link: checked and excluded']];
 for(const [tier,label] of groups){const items=offers.filter(o=>o.tier===tier&&shown(o,r)).slice(0,tier==='alternative'?MAX_ALTERNATIVES:undefined);if(!items.length)continue;box.appendChild(el('h2','',label));
  if(tier==='buyer_listing')box.appendChild(el('p','ev','Not a recommendation. This seller is outside the shop directory: its merchant, location and stock have not been checked. Its price and stock are as read from the page in this search.'));const cards=el('div','cards');
  for(const o of items)cards.appendChild(card(o));
  box.appendChild(cards)}}
replyMode(null);show('home',false);loadSaved();
</script></body></html>"""

# ---------------------------------------------------------------- the chat, only when the switch is on (#590)
TALK_STYLE = r"""#view-chat.talk>.answer{display:none}
.turn{margin-bottom:26px}
.turn .bubble{margin-block:0 6px;margin-inline:auto 0;border-radius:18px;border-end-end-radius:4px}
.changes{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:2px 12px;font-size:12.5px;color:var(--muted)}
.textbtn{min-height:28px;padding:2px 4px;border:0;border-radius:6px;background:transparent;color:var(--blue);font-size:inherit;font-weight:600}
.reply{margin-top:16px;line-height:1.6}
.reply .msg{margin:0 0 12px}
.reply h2{font-size:16px;letter-spacing:-.3px;margin:16px 0 10px}
.working{display:flex;align-items:center;color:var(--muted)}
.working.running::before{margin-inline-end:10px;width:13px;height:13px;flex:none}
.working .waited{margin-inline-start:6px;font-variant-numeric:tabular-nums}
.steps{margin:6px 0 14px;padding:0;list-style:none;font-size:13px;color:var(--muted)}
.card .num{display:inline-block;margin-inline-end:8px;color:var(--muted);font-weight:600}
.content{position:relative}
.composer{padding:8px 9px;padding-inline-start:16px}
.act{min-height:32px;padding:5px 12px;border:1px solid var(--border);border-radius:18px;background:transparent;font-size:12.5px;font-weight:500}
.card.old{background:transparent}
.card.slim{padding:9px 14px;gap:10px;background:transparent;color:var(--muted);font-size:13px}
.quick{display:flex;flex-wrap:wrap;gap:8px;margin-top:4px}
.quick .chip{min-height:38px;padding:7px 15px;font-size:13.5px;text-align:start}
.line{display:flex;align-items:center;flex-wrap:wrap;gap:6px 14px;margin:0 0 12px;padding:12px 15px;border:1px solid var(--border);border-radius:12px;background:var(--surface)}
.line.bad{background:var(--error-bg);color:var(--error-text);border-color:var(--error-border)}
.line .act{background:var(--surface);color:var(--text)}
#talk-note .line{margin:0}
@media(hover:hover) and (pointer:fine){.act:hover{background:var(--active)}.textbtn:hover{text-decoration:underline}}
@container techscout (max-width:640px){
.act{min-height:40px;padding:7px 14px;font-size:13.5px}
.textbtn{min-height:36px}
.card.slim{flex-direction:row;align-items:center}
.turn{margin-bottom:20px}
}
"""

TALK_SCRIPT = r"""
// The conversation (#579, #590). Runs after the page's own script and takes over sending, the thread and Recent.
// Every string from the server is drawn with textContent; links go through link(), which only opens https.
const WORDS={
en:{you:'You: ',undo:'Undo',open:'Open at ',rejected:'Not this one',
 best:'Best matches',alternative:'Close alternatives',notMatch:'Checked, but not a match',buyer_listing:'Your link: a seller TechScout has not reviewed',rejected_link:'Your link: checked and excluded',chosen:'Your pick',
 basis:'listed price; VAT and delivery not checked',noPrice:'No price',noPriceBasis:'the shop shows no price',inStock:'In stock',out:'Out of stock',noStock:'Stock not published',
 cond:{new:'New',unknown:'Condition not confirmed',not_stated:'Condition not stated',used:'Used',refurbished:'Refurbished',open_box:'Open box'},exact:'Exact match',near:'Similar model',different:'Different product',
 unreviewed:'Seller not reviewed by TechScout',note:"Scout's note, not checked: ",
 listing:'Not a recommendation. This seller is outside the shop directory: its merchant, location and stock have not been checked. Its price and stock are as read from the page in this search.',
 asOf:'As read at ',unconfirmed:'not confirmed: ',checks:'Checks: ',gaps:{'new condition is not stated by the shop':'new condition not confirmed on the shop page','no current price published':'no current price published','currency is not published':'currency is not published','stock is not published':'stock is not published','seller location not established':'seller location not established'},unchecked:"Couldn't re-check this one just now",gone:'No longer available',recheck:{failed:"Couldn't re-check this one just now",unmatched:'The listing changed',out_of_stock:'Out of stock now',over_max:'Over your maximum now',not_suitable:'No longer fits your list'},
 reading:'Reading your message...',rechecking:'Checking prices again...',searching:'Searching the shops...',writing:'Writing the answer...',
 wait1:'Waiting for another search to finish...',waitA:'Waiting. You are number ',waitB:' in line...',
 stop:'Stop',send:'Send',again:'Try again',fresh:'New search',cut:'Scout was interrupted before it finished.',stopped:'Stopped.',limit:'This conversation has reached its limit.',
 daily:'Scout has reached its limit for today. Please come back tomorrow.',readonly:'This conversation was started in another browser.',
 offline:'Could not reach TechScout.',failed:'Something went wrong.',changed:'This conversation changed in another tab.',message:'Message Scout',show:'Just show me options',replied:'Scout replied.',full:'Scout is busy. Try again in a moment.',gone404:'This conversation is no longer available.',unverified:"Scout's note, not checked:",
 excluded:'Checked, not an option:',why:{over_max:'over your maximum',different:'a different model',not_new:'not new',unmet:'does not meet what you need',out_of_stock:'out of stock',other:"did not pass TechScout's checks"},
 slow:'This is taking longer than usual. You can wait, or stop and try again.'},
ar:{you:'أنت: ',undo:'تراجع',open:'افتح لدى ',rejected:'ليس هذا',
 best:'أفضل النتائج',alternative:'بدائل قريبة',notMatch:'تمّ التحقق منها بس مش مطابقة',buyer_listing:'رابطك: بائع لم تراجعه TechScout',rejected_link:'رابطك: تم فحصه واستبعاده',chosen:'اختيارك',
 basis:'السعر المعلن، من دون التحقق من الضريبة والتوصيل',noPrice:'لا سعر',noPriceBasis:'المتجر لا يعرض السعر',inStock:'متوفر',out:'غير متوفر',noStock:'التوفر غير مذكور',
 cond:{new:'جديد',unknown:'الحالة غير مؤكدة',not_stated:'الحالة غير مذكورة',used:'مستعمل',refurbished:'مجدد',open_box:'علبة مفتوحة'},exact:'مطابق تماماً',near:'طراز مشابه',different:'منتج مختلف',
 unreviewed:'بائع لم تراجعه TechScout',note:'ملاحظة من Scout، غير مؤكدة: ',
 listing:'ليست توصية. هذا البائع خارج قائمة المتاجر: لم يتم التحقق من هويته أو موقعه أو مخزونه. السعر والتوفر كما وردا في الصفحة خلال هذا البحث.',
 asOf:'كما قُرئ عند ',unconfirmed:'غير مؤكد: ',checks:'الفحوصات: ',gaps:{'new condition is not stated by the shop':'لم نتأكد من صفحة المتجر أنه جديد','no current price published':'لا سعر حالي معلن','currency is not published':'العملة غير مذكورة','stock is not published':'التوفر غير مذكور','seller location not established':'موقع البائع غير مؤكد'},unchecked:'تعذر التحقق منه الآن',gone:'لم يعد متوفراً',recheck:{failed:'تعذر التحقق منه الآن',unmatched:'تغيرت الصفحة',out_of_stock:'نفد من المتجر الآن',over_max:'فوق الحد الأقصى الآن',not_suitable:'لم يعد مناسباً لطلبك'},
 reading:'أقرأ رسالتك...',rechecking:'أتحقق من الأسعار مجدداً...',searching:'أبحث في المتاجر...',writing:'أكتب الجواب...',
 wait1:'بانتظار انتهاء بحث آخر...',waitA:'بالانتظار. رقمك ',waitB:' في الدور...',
 stop:'إيقاف',send:'إرسال',again:'حاول مجدداً',fresh:'بحث جديد',cut:'انقطع Scout قبل أن ينتهي.',stopped:'تم الإيقاف.',limit:'وصلت هذه المحادثة إلى حدها الأقصى.',
 daily:'وصل Scout إلى حده اليومي. عد غداً من فضلك.',readonly:'بدأت هذه المحادثة في متصفح آخر.',
 offline:'تعذر الوصول إلى TechScout.',failed:'حدث خطأ ما.',changed:'تغيرت هذه المحادثة في نافذة أخرى.',message:'اكتب إلى Scout',show:'أرني الخيارات',replied:'أجاب Scout.',full:'Scout مشغول. حاول بعد قليل.',gone404:'لم تعد هذه المحادثة متاحة.',unverified:'ملاحظة من Scout، غير مؤكدة:',
 excluded:'تم فحصها وليست خياراً:',why:{over_max:'فوق الحد الأقصى',different:'طراز مختلف',not_new:'ليس جديداً',unmet:'لا يلبي ما تحتاجه',out_of_stock:'غير متوفر',other:'لم يجتز فحوصات TechScout'},
 slow:'يستغرق هذا وقتاً أطول من المعتاد. يمكنك الانتظار، أو الإيقاف والمحاولة مجدداً.'},
// Lebanese Arabic in Latin letters (#665): the labels of a conversation Scout answers in Arabizi. Left to right.
arabizi:{you:'Enta: ',undo:'Rajje3',open:'Efta7 3and ',rejected:'Mesh hayda',
 best:'A7san el khiyarat',alternative:'Badayel 2aribe',notMatch:'Checked, bas mesh matching',buyer_listing:'El link taba3ak: baye3 ma raja3o TechScout',rejected_link:'El link taba3ak: nfa7as w nshel',chosen:'Ekhtiyarak',
 basis:'el se3er el ma3roud, bala ma net2akkad men el TVA wel delivery',noPrice:'Ma fi se3er',noPriceBasis:'el mahal ma 3am ye3rod se3er',inStock:'Mawjoud',out:'Mesh mawjoud',noStock:'El stock mesh mazkour',
 cond:{new:'Jdid',unknown:'El 7ale mesh m2akkade',not_stated:'El 7ale mesh mazkoura',used:'Mosta3mal',refurbished:'Mjadded',open_box:'3elbe maftou7a'},exact:'Nafs el model',near:'Model 2arib',different:'Product ghayr',
 unreviewed:'Baye3 ma raja3o TechScout',note:'Mla7aza men Scout, mesh m2akkade: ',
 listing:'Mesh tawsiye. Hal baye3 barrat list el mahallet: ma t2akkadna men el tejer, el makan aw el stock. El se3er wel stock metel ma n2aro men el page b hal ba7s.',
 asOf:'Metel ma n2ara 3al ',unconfirmed:'mesh m2akkad: ',checks:'El fu7usat: ',gaps:{'new condition is not stated by the shop':'ma t2akkadna men safhet el mahal enno jdid','no current price published':'ma fi se3er ma3roud','currency is not published':'el 3emle mesh mazkoura','stock is not published':'el stock mesh mazkour','seller location not established':'makan el baye3 mesh m2akkad'},unchecked:'Ma 2derna nerja3 nefa7so halla2',gone:'Ma 3ad mawjoud',recheck:{failed:'Ma 2derna nerja3 nefa7so halla2',unmatched:'El listing tghayyar',out_of_stock:'Khalas men el mahal halla2',over_max:'Sar fo2 el max taba3ak',not_suitable:'Ma 3ad byenseb el list taba3ak'},
 reading:'3am be2ra risaltak...',rechecking:'3am erja3 efa7es el as3ar...',searching:'3am dawwer bel mahallet...',writing:'3am ektob el jaweb...',
 wait1:'Natir ba7s tene ta yekhlas...',waitA:'Natir. Ra2mak ',waitB:' bel dor...',
 stop:'Stop',send:'Send',again:'Jarreb kamen marra',fresh:'Ba7s jdid',cut:'Scout t2ata3 abel ma yekhlas.',stopped:'Wa2af.',limit:'Hal conversation woslet lal 7ad taba3a.',
 daily:'Scout wosel lal 7ad taba3 el yom. Rja3 bukra iza betrid.',readonly:'Hal conversation ballashet b browser tene.',
 offline:'Ma 2derna nousal la TechScout.',failed:'Sar fi ghalat.',changed:'Hal conversation tghayyaret b tab tene.',message:'Ktob la Scout',show:'Warjine el options',replied:'Scout jeweb.',full:'Scout mashghoul. Jarreb ba3d shway.',gone404:'Hal conversation ma 3adet mawjoude.',unverified:'Mla7aza men Scout, mesh m2akkade:',
 excluded:'Nfa7aso, bas mesh options:',why:{over_max:'fo2 el max taba3ak',different:'model ghayr',not_new:'mesh jdid',unmet:'ma byilabbi li baddak yeh',out_of_stock:'mesh mawjoud',other:'ma mere2 b fu7usat TechScout'},
 slow:'3am tekhod wa2t aktar men el 3ade. Fik tentor, aw twa22ef w tjarreb kamen marra.'}};
// chat: the conversation on screen, as the server sent it. waiting: the message being sent. problem: what went wrong.
let chat=null,waiting=null,problem=null,drawn=new Map(),scrolledTo=null,wasOn=false,stopped='';
function working(){return !!waiting&&!waiting.failed||!!chat&&(chat.status==='queued'||chat.status==='running')}
function running(){return !!chat&&(chat.status==='queued'||chat.status==='running')}
// A limit is reached as soon as its last turn is accepted: that turn still runs and can be stopped.
function writable(){return !chat||chat.can_write!==false&&!chat.error&&(running()||chat.status!=='limit'&&!(chat.limits||{}).reached)}
// Arabic letters select Arabic, clear Latin words switch back, a short reply keeps what was there (design section 5).
function language(text,before){if(/[؀-ۿ]/.test(text))return 'ar';return (text.match(/[A-Za-z]{2,}/g)||[]).length>2?'en':before}
// The server names the conversation's language (Arabizi cannot be told from English here); a message being sent in
// Arabic letters switches at once.
function talkLanguage(){let l='en';for(const m of (chat&&chat.messages)||[])if(m.role==='buyer')l=language(m.text||'',l);
 if(chat&&WORDS[chat.language])l=chat.language;
 if(waiting&&waiting.text)l=WORDS[chat&&chat.language]?(/[\u0600-\u06ff]/.test(waiting.text)?'ar':l):language(waiting.text,l);return l}
function clock(iso){const d=new Date(iso);if(!iso||isNaN(d))return '';const t=d.toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit'});
 return d.toDateString()===new Date().toDateString()?t:d.toLocaleDateString('en-GB',{day:'numeric',month:'short'})+', '+t}
function button(cls,text,run,key){const b=el('button',cls,text);b.type='button';if(key)b.dataset.k=key;b.addEventListener('click',run);return b}
function stamp(m){return m.read_at||m.at}
function older(rec,m){const a=Date.parse(rec.read_at),b=Date.parse(stamp(m));return !(b-a<120000)}
// The final card of a confirmed choice holds only what was read in that turn, so it wins over the stored offer.
function picked(id,m){const c=m.card;if(!c||c.offer!==id)return null;const x={};for(const k of ['title','shop','price','currency','condition','url','in_stock'])if(k in c)x[k]=c[k];return x}
// The checker writes its notes in English: the ones buyers see most are shown in the conversation's language (#665).
// Which group a card is in already says that it is another option.
const INNER=['not among the three picks for your needs: listed as another option','no reason tied to your stated use: listed as another option'];
function gapText(g,w){const p='not confirmed: ';return g.startsWith(p)?w.unconfirmed+g.slice(p.length):(w.gaps||{})[g]||g}
function offerCard(id,rec,m,w,newest){const pick=picked(id,m),current=newest&&(rec.state==='current'||rec.state==='buyer_link'),o=pick?{...rec.offer,...pick}:(m.cards||{})[id]||rec.offer||{},n=rec.number,name=(o.shop||'')+', '+(o.title||'');
 const slim=text=>{const c=el('article','card slim'),i=el('div','info');if(n)i.appendChild(el('span','num',n));i.appendChild(el('bdi','',name));i.appendChild(document.createTextNode(' · '));i.appendChild(text);c.appendChild(i);return c};
 if(rec.state==='rejected'){const c=slim(el('span','',w.rejected));if(newest&&writable()){const b=button('textbtn',w.undo,()=>act({type:'undo_reject',offer:id}),'back-'+id);b.setAttribute('aria-label',w.undo+': '+name);b.disabled=working();c.appendChild(b)}return c}
 // A card a later search read again and excluded (its tier is now 'rejected') no longer fits the list; it was checked.
 if(!pick&&(rec.state==='unchecked'||rec.state==='unavailable')){const why=(rec.recheck||{}).outcome;return slim(el('span','caution',w.recheck[why]||(rec.state==='unchecked'?((rec.offer||{}).tier==='rejected'?w.recheck.not_suitable:w.unchecked):w.gone)))}
 const c=el('article',current?'card':'card old'),info=el('div','info'),buy=el('div','buy');c.setAttribute('aria-label',(n?n+', ':'')+name);c.appendChild(info);c.appendChild(buy);
 const s=el('div','shop');if(n)s.appendChild(el('span','num',n));s.appendChild(el('bdi','',o.shop));info.appendChild(s);
 const t=el('div','title');t.appendChild(el('bdi','',(o.title||'')+(showVariant(o)?' - '+o.variant:'')));info.appendChild(t);
 const p=el('div','price');p.appendChild(el('bdi','',o.price?(o.currency||'')+' '+o.price:w.noPrice));buy.appendChild(p);buy.appendChild(el('div','basis',o.price?(o.engine==='agentic'&&o.price_note||w.basis):w.noPriceBasis));
 const f=el('div','facts');f.appendChild(o.in_stock===true?fact(w.inStock):o.in_stock===false?fact(w.out,'stop'):fact(w.noStock,'caution'));
 f.appendChild(fact(w.cond[o.condition]||o.condition,o.condition==='new'?'':'caution'));
 // "Exact match" says the listing is the model the buyer named; with no model named it says nothing (#665).
 if(o.engine!=='agentic'&&!(o.tier==='alternative'&&o.identity==='near')&&!(o.identity==='exact'&&chat&&chat.named_model===false))f.appendChild(o.identity==='exact'?fact(w.exact):o.identity==='near'?fact(w.near):fact(w.different,'caution'));info.appendChild(f);
 if(!current||older(rec,m)||pick)info.appendChild(el('div','meta',w.asOf+clock(pick?m.card.read_at||stamp(m):(m.cards||{})[id]?stamp(m):rec.read_at||stamp(m))));
 if(o.outside_directory){const x=el('div','seller-note caution');x.appendChild($('warn-icon').content.cloneNode(true));x.appendChild(el('span','',w.unreviewed));info.appendChild(x)}
 if(o.identity_reason&&o.identity!=='exact'){const r=el('div','title',w.note+o.identity_reason);r.dir='auto';info.appendChild(r)}
 const gaps=(o.gaps||[]).filter(g=>!(o.condition==='unknown'&&g==='new condition is not stated by the shop'));
 if(gaps.length){const ul=el('ul','gaps');for(const g of gaps){const li=el('li','',gapText(g,w));li.dir='auto';ul.appendChild(li)}info.appendChild(ul)}
 const downs=(o.downgrades||[]).filter(x=>!INNER.includes(x));if(downs.length){const d=el('div','meta',w.checks+downs.join('; '));d.dir='auto';info.appendChild(d)}
 const go=link(o.url,w.open+o.shop);go.classList.add('view');buy.appendChild(go);return c}
function cardGroups(ids,m,w,current){const box=el('div'),rows=ids.map(id=>[id,((chat&&chat.offers)||{})[id]]).filter(x=>x[1]&&(x[1].offer||(m.cards||{})[x[0]]));
 // Only the buyer's own link belongs under "Your link: checked and excluded": an option of an earlier turn that a later
 // search excluded stays in its place, as a card that no longer fits (#665).
 const tier=([id,r])=>{const t=picked(id,m)?'chosen':((m.cards||{})[id]||{}).tier||(m.tiers||{})[id]||(r.offer||{}).tier;return t==='rejected'&&r.state!=='buyer_link'?'best':t};
 for(const t of ['chosen','best','alternative','buyer_listing','rejected']){const list=rows.filter(r=>tier(r)===t);if(!list.length)continue;
  const agentic=list.every(([,r])=>(r.offer||{}).engine==='agentic');
  if(!(agentic&&t==='best'))box.appendChild(el('h2','',t==='rejected'?w.rejected_link:agentic&&t==='alternative'?w.notMatch:w[t]));if(t==='buyer_listing')box.appendChild(el('p','ev',w.listing));
  const g=el('div','cards');for(const [id,rec] of list)g.appendChild(offerCard(id,rec,m,w,current));box.appendChild(g)}
 return box}
// Offers the search read and the checker excluded, under an answer that shows no option (#665): what it is, why it
// is not an option, and its page. Never one the buyer rejected.
function excludedBox(list,w){const box=el('div'),g=el('div','cards');
 for(const x of list){const rec=((chat&&chat.offers)||{})[x&&x.offer];if(!rec||!rec.offer||rec.state==='rejected')continue;
  const o=rec.offer,c=el('article','card slim'),i=el('div','info');if(rec.number)i.appendChild(el('span','num',rec.number));
  i.appendChild(el('bdi','',(o.shop||'')+', '+(o.title||'')));i.appendChild(document.createTextNode(' · '+(o.price?(o.currency||'')+' '+o.price+' · ':'')));
  i.appendChild(el('span','caution',w.why[x.why]||w.why.other));i.appendChild(document.createTextNode(' · '));i.appendChild(link(o.url,w.open+o.shop));c.appendChild(i);g.appendChild(c)}
 if(g.childElementCount){box.appendChild(el('h2','',w.excluded));box.appendChild(g)}return box}
function head(){const h=el('div','answer-head'),l=el('span','logo');l.appendChild($('logo-icon').content.cloneNode(true));h.appendChild(l);h.appendChild(el('strong','','Scout'));return h}
function lineBox(text,bad,action,key){const d=el('div',bad?'line bad':'line'),s=el('span','',text);s.dir='auto';d.appendChild(s);if(action)d.appendChild(button('act',action[0],action[1],key||'line'));return d}
function progressText(w){const p=(chat&&chat.progress)||{};if(chat&&(p.queue>0||chat.status==='queued'))return p.queue>1?w.waitA+p.queue+w.waitB:w.wait1;return w[p.kind]||w.reading}
// What the turn has done so far: plain lines, then the cards that code has already checked. A dropped card goes away.
// Since when the newest turn has been waiting: the server's time of the buyer's message when this page's clock agrees
// with it (a reload in the middle of a search), else when this page first saw the turn working.
let began=0,beganFor='',waitNode=null,slowNode=null,slowText='';
// Each turn has its own start: the conversation on screen and how many buyer inputs it has, the one being sent included.
function since(){const said=((chat&&chat.messages)||[]).filter(x=>x.role==='buyer'),m=said[said.length-1],t=Date.parse(m&&m.at||''),key=opened+'/'+(said.length+(waiting?1:0));
 if(!began||beganFor!==key){began=Date.now();beganFor=key}
 return !waiting&&!isNaN(t)&&began-t>=0&&began-t<600000?t:began}
function waitedText(){const s=Math.max(0,Math.floor((Date.now()-since())/1000));return ' '+Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}
function updateWait(){if(!working()){began=0;waitNode=slowNode=null;return}if(waitNode)waitNode.textContent=waitedText();
 if(slowNode&&!slowNode.textContent&&Date.now()-since()>=75000)slowNode.textContent=slowText}
function progressBox(w){const box=el('div'),events=(((chat&&chat.progress)||{}).events||[]).filter(e=>!e.turn||e.turn===lastTurn()),found=new Map();
 const line=el('div','working running',progressText(w));waitNode=el('span','waited',waitedText());line.appendChild(waitNode);box.appendChild(line);
 slowText=w.slow;slowNode=el('div','meta','');box.appendChild(slowNode);updateWait();
 const ul=el('ul','steps');for(const x of events){const n=x.entry||{},e={kind:x.type||x.kind,offer:x.id||x.offer,card:x.card||n.offer,read_at:x.read_at||n.read_at,number:x.number||n.number,text:x.text};if(e.kind==='offer'||e.kind==='card')found.set(e.offer,e);if(e.kind==='drop')found.delete(e.offer);if(e.text){const li=el('li','',e.text);li.dir='auto';ul.appendChild(li)}}
 if(ul.childElementCount)box.appendChild(ul);
 if(found.size){const g=el('div','cards');for(const e of found.values()){const r=((chat&&chat.offers)||{})[e.offer]||{},o=e.card||r.offer,at=e.read_at||r.read_at;if(o)g.appendChild(offerCard(e.offer,{number:e.number||r.number,state:'current',offer:o,read_at:at},{read_at:at},w,true))}if(g.childElementCount)box.appendChild(g)}
 return box}
// Scout's reply is plain text: the marks of a bold phrase (**like this**) are not drawn, the words stay (#665).
function plainText(t){return typeof t==='string'?t.replace(/\*\*([^\s*](?:[^*\n]*[^\s*])?)\*\*/g,'$1'):t}
function messageLines(m,w){if(Array.isArray(m.lines))return m.lines;const cards=(m.offers||[]).length;
 let t=(m.text||'').split('\n');
 // A refine lists the cards again as numbered lines: the ones with a card below go; answers and gone offers stay.
 if(cards&&m.kind==='options'&&!m.run_id){const on=new Set((m.offers||[]).map(o=>((chat&&chat.offers)||{})[o]).filter(r=>r&&r.state==='current').map(r=>String(r.number)));
  t=t.filter(x=>!on.has((/^(\d+)\. /.exec(x)||[])[1]))}
 t=t.join('\n').trim();
 return !t?[]:m.run_id&&!cards&&m.kind==='answer'?[w.unverified,t]:[t]}
// "Just show me options" is always there until the first options; a yes/no question needs its own two answers.
function answers(m,w){const list=m.quick_replies||[];
 return list.length||((chat&&chat.messages)||[]).some(x=>(x.offers||[]).length)||!((chat&&chat.chips)||[]).some(c=>c.key!=='condition')?list:[{text:w.show,action:{type:'show_options'}}]}
// A tapped answer reads as the buyer's reply; other clicks have no words.
function buyerText(m,w){const a=m.action;if(m.text||!a)return m.text||'';if(a.type==='show_options')return w.show;if(a.type!=='answer')return '';
 for(const x of (chat&&chat.messages)||[])for(const q of x.quick_replies||[])if(q.action&&q.action.question===a.question&&q.action.value===a.value)return q.text;
 return a.value||''}
// Only the newest change of each thing can be undone; the server refuses the older ones.
function undoable(){const last=new Map();for(const m of (chat&&chat.messages)||[])for(const x of m.changes||[])last.set(x.field+'/'+JSON.stringify(x.item===undefined?null:x.item&&x.item.offer||x.item),x.id);return new Set(last.values())}
function turnBox(list,w,lang,last,latest){const t=el('section','turn');t.dir=lang==='ar'?'rtl':'ltr';t.lang=lang==='arabizi'?'ar-Latn':lang;
 for(const m of list.filter(x=>x.role==='buyer')){const text=buyerText(m,w);if(!text)continue;const b=el('div','bubble');b.dir='auto';b.appendChild(el('span','sr-only',w.you));b.appendChild(document.createTextNode(text));t.appendChild(b)}
 const did=list.flatMap(m=>m.changes||[]).filter(x=>x.text);
 if(did.length&&list[0].turn!==1){const c=el('div','changes');for(const x of did){const s=el('span');s.appendChild(el('bdi','',x.text));
  if(writable()&&x.undo&&undoable().has(x.id)){s.appendChild(document.createTextNode(' · '));const b=button('textbtn',w.undo,()=>act(x.undo),'undo-'+x.id);b.setAttribute('aria-label',w.undo+': '+x.text);b.disabled=working();s.appendChild(b)}
  c.appendChild(s)}t.appendChild(c)}
 const said=list.filter(x=>x.role==='scout'),busyHere=last&&working(),cut=last&&chat&&chat.status==='interrupted';
 if(!said.length&&!busyHere&&!cut&&!(last&&problem))return t;
 const r=el('article','reply');r.setAttribute('aria-label','Scout');r.appendChild(head());t.appendChild(r);
 for(const m of said){for(const x of messageLines(m,w)){const p=el('div','msg',plainText(x));p.dir='auto';r.appendChild(p)}
  if((m.offers||[]).length)r.appendChild(cardGroups(m.offers,m,w,m===latest));
  if((m.excluded||[]).length)r.appendChild(excludedBox(m.excluded,w));
  if(last&&!working()&&writable()&&m.kind==='question'&&answers(m,w).length){const q=el('div','quick');
   answers(m,w).forEach((x,i)=>{const b=button('chip',x.text,()=>act(x.action,x.text),'quick-'+i);q.appendChild(b)});r.appendChild(q)}}
 if(busyHere)r.appendChild(progressBox(w));
 // A turn that failed or ran out of time (the server marks its message) can be sent again: the same words; after a
 // click, the same click when the turn changed nothing, else a search with the list as it stands (retry 'list').
 const mark=said.length&&said[said.length-1].retry,input=mark&&retryInput(mark,said.some(x=>(x.changes||[]).length));
 if(last&&!busyHere&&!cut&&!problem&&writable()&&input)r.appendChild(lineBox('',false,[w.again,()=>{if(!working())send({...input,client_id:clientId(),expects:chat.version})}],'again'));
 if(cut)r.appendChild(lineBox(stopped===chat.id+'/'+lastTurn()?w.stopped:w.cut,false,writable()&&lastText()?[w.again,tryAgain]:null));
 if(last&&problem)r.appendChild(lineBox(problem.text,true,problem.again?[problem.label||w.again,problem.again]:null));
 return t}
function drawChat(){const box=$('conv'),turns=new Map(),langs=new Map();let lang='en';
 const all=((chat&&chat.messages)||[]).concat(waiting?[{turn:'new',role:'buyer',text:waiting.text||'',action:waiting.action}]:[]);
 for(const m of all){if(!m||!['buyer','scout'].includes(m.role))continue;if(!turns.has(m.turn))turns.set(m.turn,[]);turns.get(m.turn).push(m);if(m.role==='buyer')lang=language(m.text||'',lang);langs.set(m.turn,lang)}
 for(const [k,list] of turns){const s=list.find(x=>x.role==='scout'&&WORDS[x.lang]);if(s)langs.set(k,s.lang)}
 const ids=[...turns.keys()],shownOffers=all.filter(m=>m.role==='scout'&&(m.offers||[]).length),latest=shownOffers[shownOffers.length-1];
 for(const k of [...drawn.keys()])if(!turns.has(k)){drawn.get(k).node.remove();drawn.delete(k)}
 const c=$('content'),still=scrolledTo!==null&&Math.abs(c.scrollTop-scrolledTo)<4,f=document.activeElement,key=f&&f.dataset?f.dataset.k:null;let added=false;
 ids.forEach((id,i)=>{const list=turns.get(id),last=i===ids.length-1;
  const sig=JSON.stringify([list,last,working(),writable(),list.map(m=>(m.offers||[]).map(o=>((chat&&chat.offers)||{})[o])),list.includes(latest),list.some(m=>(m.changes||[]).length)?[...undoable()]:0,last?[chat&&chat.status,chat&&chat.progress,problem&&problem.text]:0]);
  const was=drawn.get(id);if(was&&was.sig===sig)return;
  const node=turnBox(list,WORDS[langs.get(id)],langs.get(id),last,latest);if(was)was.node.replaceWith(node);else{box.appendChild(node);added=true}drawn.set(id,{node,sig})});
 drawBottom();
 if(key){const back=[...document.querySelectorAll('[data-k]')].find(x=>x.dataset.k===key);if(back)back.focus({preventScroll:true})}
 // A new turn starts at the top of the view, so its first card is seen first; a buyer who scrolled away is left alone.
 if(added||still){const n=ids.length?drawn.get(ids[ids.length-1]).node:null;if(n){c.scrollTop=Math.max(0,n.offsetTop-16);scrolledTo=c.scrollTop}}}
function drawBottom(){const lang=talkLanguage(),w=WORDS[lang],on=working(),go=$('go2'),n=$('talk-note'),closed=!writable();
 $('chat-bottom').dir=lang==='ar'?'rtl':'ltr';$('reply').placeholder=w.message;$('reply').dir=$('reply').value?'auto':lang==='ar'?'rtl':'ltr';$('reply-label').textContent=w.message;
 go.type=on?'button':'submit';go.disabled=!!waiting&&!waiting.failed;go.setAttribute('aria-label',on?w.stop:w.send);go.title=on?w.stop:'';go.querySelector('use').setAttribute('href',on?'#i-stop':'#i-send');
 n.textContent='';$('f2').hidden=closed;
 if(closed)n.appendChild(chat.can_write===false?lineBox(w.readonly,false,[w.fresh,fresh]):chat.error?lineBox(chat.error,true,[w.fresh,fresh]):(chat.limits||{}).reached==='daily'?lineBox(w.daily):lineBox(w.limit,false,[w.fresh,fresh]));
 const say=on?progressText(w):wasOn?w.replied:$('talk-status').textContent;wasOn=on;if($('talk-status').textContent!==say)$('talk-status').textContent=say}
// Talking to the server. A browser keeps the key of each conversation it started; the server decides who may write.
let conversations=[],opened=0,ticking=false;
function keys(){try{const k=JSON.parse(stored('techscout-keys')||'{}');return k&&typeof k==='object'?k:{}}catch(e){return {}}}
function keep(id,key){const k=keys();delete k[id];k[id]=key;store('techscout-keys',JSON.stringify(Object.fromEntries(Object.entries(k).slice(-100))))}
function headers(id){const h={'Content-Type':'application/json'},k=id&&keys()[id];if(k)h['X-Conversation-Key']=k;return h}
async function ask(path,id,body){const o={headers:headers(id)};if(body){o.method='POST';o.body=JSON.stringify(body)}
 const r=await fetch(path,o);let j={};try{j=await r.json()}catch(e){if(r.ok)throw e}return {ok:r.ok,status:r.status,j:j||{}}}
function path(id){return '/api/conversations/'+encodeURIComponent(id)}
function lastTurn(){return ((chat&&chat.messages)||[]).reduce((a,m)=>Math.max(a,m.turn||0),chat&&chat.turn||0)}
function lastText(){const m=((chat&&chat.messages)||[]).filter(x=>x.role==='buyer').pop();return m&&m.text||''}
// What Try again sends. The turn changed nothing (retry true): the same words or the same click. The list was saved
// before the search failed (retry 'list'): the same words when they changed nothing in the list (a question), else a
// search with the list as it stands, so a change ("$30 cheaper", a tapped Yes) is never applied twice.
function retryInput(mark,changed){const b=((chat&&chat.messages)||[]).filter(x=>x.role==='buyer').pop();if(!b)return null;
 if(mark==='list'&&(changed||!b.text))return {action:{type:'show_options'}};
 return b.text?{text:b.text}:b.action?{action:b.action}:{action:{type:'show_options'}}}
function clientId(){const c=globalThis.crypto;return c&&c.randomUUID?c.randomUUID():Date.now().toString(36)+Math.random().toString(36).slice(2)}
function talkView(){$('view-chat').classList.add('talk');$('which').hidden=true;$('progress-box').hidden=true;clearAnswer();if($('view-chat').hidden)show('chat',false)}
function wipe(){chat=waiting=problem=null;drawn=new Map();scrolledTo=null;$('conv').textContent='';$('talk-note').textContent='';$('f2').hidden=false}
// The newest state wins: an answer that was on its way while a newer one arrived is dropped.
function remember(id){try{history.replaceState(null,'',location.pathname+(id?'#c='+encodeURIComponent(id):''))}catch(e){}}
function take(j,at){if(at!==opened||!j||!j.id)return;if(chat&&chat.id===j.id&&(chat.version||0)>(j.version||0))return;
 chat=j;openRun=j.id;remember(j.id);mark(j);drawChat()}
function mark(j){const on=j.status==='queued'||j.status==='running';
 if(on)live={id:j.id,text:((j.messages||[]).find(m=>m.role==='buyer')||{}).text||'',status:j.status};
 else if(live&&live.id===j.id){live=null;loadSaved();return}
 renderRecent();if(on)tick()}
async function refresh(id,at){try{const r=await ask(path(id),id);if(r.ok)take(r.j,at);else if(r.status===404&&at===opened){if(live&&live.id===id)live=null;chat.status='idle';chat.can_write=false;problem={text:words().gone404,again:fresh,label:words().fresh};drawChat();renderRecent()}return r.ok}catch(e){return false}}
function words(){return WORDS[talkLanguage()]}
function tick(){if(ticking)return;ticking=true;setTimeout(async()=>{ticking=false;updateWait();const on=chat&&(chat.status==='queued'||chat.status==='running')?chat.id:null;
 if(on)await refresh(on,opened);
 if(live&&live.id!==on){const id=live.id;try{const r=await ask(path(id),id);if(r.ok)mark(r.j);else if(r.status===404){live=null;renderRecent()}}catch(e){}}
 if(live||chat&&(chat.status==='queued'||chat.status==='running'))tick()},1000)}
async function send(w){const at=opened,id=chat&&chat.id,first=!id;problem=null;w.failed=false;waiting=w;talkView();drawChat();
 const body=first?{text:w.text,client_id:w.client_id}:{client_id:w.client_id,expects:w.expects,...(w.action?{action:w.action}:{text:w.text})};
 let r=null;try{r=await ask(first?'/api/conversations':path(id)+'/messages',id,body)}catch(e){}
 if(r&&r.ok&&first&&r.j.key)keep(r.j.conversation,r.j.key);
 if(at!==opened){if(r&&r.ok){live={id:first?r.j.conversation:id,text:w.text||'',status:'queued'};renderRecent();tick()}return}
 if(!r||r.status>=500){w.failed=true;problem={text:r?detail(r.j)||words().failed:words().offline,again:()=>send(w)};drawChat();if(r&&chat)await refresh(chat.id,at);return}
 waiting=null;
 if(r.ok){const turn=r.j.turn||lastTurn()+1;
  if(first){chat={id:r.j.conversation,version:0,status:'queued',can_write:true,messages:[],offers:{}};remember(chat.id)}
  else chat={...chat,status:'queued',progress:null};
  chat.turn=turn;chat.messages=chat.messages.concat([{turn,role:'buyer',text:w.text||'',action:w.action}]);openRun=chat.id;mark(chat);drawChat();await refresh(chat.id,at);return}
 const said=detail(r.j)||(r.status===429?words().full:words().failed);
 if(first){const t=w.text;wipe();show('home',false);$('text').value=t;grow($('text'));$('state').textContent=said;$('text').focus();return}
 if(w.text&&!$('reply').value){$('reply').value=w.text;grow($('reply'))}
 if(r.status===403)chat.can_write=false;else problem={text:r.status===409?words().changed:said};
 if(r.status===404){chat.can_write=false;problem={text:words().gone404,again:fresh,label:words().fresh}}
 drawChat();if(r.status===409||r.status===429)await refresh(id,at)}
function start(body){$('state').textContent='';$('state2').textContent='';const text=(body.text||'').trim();if(!text||working()||!writable())return;
 if(!chat||!$('view-home').hidden)wipe();
 $('text').value='';$('reply').value='';
 if(!chat)openRun=null;send({text,client_id:clientId(),expects:chat?chat.version:undefined});
 $('text').style.height='auto';grow($('reply'))}
function act(action){if(!action||!chat||working()||!writable())return;send({action,client_id:clientId(),expects:chat.version})}
function tryAgain(){const text=lastText();if(text&&!working())send({text,client_id:clientId(),expects:chat.version})}
async function stop(){if(!chat||waiting)return;const id=chat.id,at=opened,turn=lastTurn();stopped=id+'/'+turn;
 try{await ask(path(id)+'/stop',id,{turn})}catch(e){}await refresh(id,at)}
function fresh(){$('top-new').click()}
function replyMode(){follows=null}
$('go2').addEventListener('click',ev=>{if(chat&&(chat.status==='queued'||chat.status==='running')){ev.preventDefault();stop()}});
document.addEventListener('click',ev=>{const b=ev.target.closest('button');if(b&&b.hasAttribute('data-new')){opened++;wipe();remember(null);$('reply').value='';drawBottom()}});
// Recent: conversations first, then the searches saved before there were conversations.
function rows(){const list=conversations.map(c=>({index:'talk-'+c.id,run_id:c.id,text:c.first||'',talk:c.id,running:c.status==='queued'||c.status==='running'}));
 return (live&&!list.some(x=>x.talk===live.id)?[{index:'talk-'+live.id,run_id:live.id,text:live.text,talk:live.id}]:[]).concat(list,saved)}
async function loadSaved(){let a=[],b=[];try{const r=await ask('/api/conversations');if(r.ok)a=Array.isArray(r.j)?r.j:r.j.conversations||[]}catch(e){}
 try{const r=await ask('/api/saved');if(r.ok&&Array.isArray(r.j))b=r.j}catch(e){}conversations=a;saved=b;renderRecent();
 if(!reloading&&a.some(c=>(c.status==='queued'||c.status==='running')&&!(live&&live.id===c.id))){reloading=true;setTimeout(()=>{reloading=false;loadSaved()},5000)}}
let reloading=false;
async function openTalk(id){const at=++opened;let r;try{r=await ask(path(id),id)}catch(e){return}if(!r.ok&&at===opened&&r.status===404)remember(null);if(!r.ok||at!==opened)return;
 wipe();$('reply').value='';openRun=id;show('chat');talkView();grow($('reply'));take(r.j,at)}
function openRow(x){if(x.talk)return openTalk(x.talk);opened++;wipe();remember(null);drawBottom();$('view-chat').classList.toggle('talk',false);return replay(x.index)}
drawBottom();loadSaved();
// A reload in the middle of a conversation comes back to it (#665): its id is kept in the address.
try{const c=new URLSearchParams(location.hash.slice(1)).get('c');if(c&&/^[A-Za-z0-9_-]{1,64}$/.test(c))openTalk(c)}catch(e){}
"""

STOP_ICON = ('<symbol id="i-stop" viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" '
             'stroke="none"/></symbol>')


def conversation_on(value: str | None) -> bool:
    return (value or '').strip().lower() == 'on'   # the same rule as conversation_api.switched_on


def conversation_page(page: str) -> str:
    """The single-search page with the chat added. Every insertion point must be there exactly once."""
    for mark, text in (('</style></head>', TALK_STYLE + '</style></head>'),
                       ('<symbol id="i-sun"', STOP_ICON + '<symbol id="i-sun"'),
                       ('<a class="skip-link"', '<template id="logo-icon"><svg aria-hidden="true"><use href="#compass"/></svg>'
                                                '</template><a class="skip-link"'),
                       ('<form id="f2"', '<div id="talk-note"></div><div class="sr-only" id="talk-status" role="status"></div>'
                                         '<form id="f2"'),
                       ('</script></body>', '</script><script>' + TALK_SCRIPT + '</script></body>')):
        if page.count(mark) != 1:
            raise ValueError(f'the page has {page.count(mark)} of {mark}')
        page = page.replace(mark, text)
    return page


SEARCH_PAGE = PAGE
if conversation_on(os.environ.get(SWITCH)):
    PAGE = conversation_page(SEARCH_PAGE)
