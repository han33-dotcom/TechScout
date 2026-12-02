"""The scout page served by app/scout/server.py: one HTML document with its styles and script."""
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
<p class="disclaimer">Prices are the shops' listed prices, before VAT and delivery.</p>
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
const CONDITIONS={new:['New'],unknown:['Condition not stated','caution'],used:['Used','caution'],refurbished:['Refurbished','caution'],open_box:['Open box','caution']};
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
 for(const x of list){const on=searching()&&x.run_id===live.id;const b=el('button',on?'recent running':'recent',x.text);b.type='button';b.dir='auto';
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
 buy.appendChild(el('div','price',o.price?(o.currency||'')+' '+o.price:'No price'));buy.appendChild(el('div','basis',o.price?'listed price, before VAT and delivery':'the shop shows no price'));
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
