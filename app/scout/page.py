"""The TechScout page served by app/scout/server.py: one HTML document with its styles and script."""
# Colour tokens and brand mark from the retired React workspace (archive/react-ui: frontend/src/styles.css and App.tsx).
PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content">
<meta name="color-scheme" content="light dark">
<title>TechScout</title>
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
.answer-head{display:flex;align-items:center;gap:9px;margin-bottom:11px}
.answer-head .logo{width:28px;height:28px;border-radius:9px}
details.progress{border:1px solid var(--border);border-radius:12px;background:var(--surface);padding:10px 14px;margin-bottom:14px}
details.progress summary{cursor:pointer;font-weight:600;font-size:13px}
.ev{font-size:13px;color:var(--muted);margin:4px 0}.ev b{color:var(--text)}
.msg{white-space:pre-wrap;overflow-wrap:anywhere}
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
.turn{margin-bottom:26px}
.turn .bubble{margin-block:0 6px;margin-inline:auto 0;border-radius:18px;border-end-end-radius:4px}
.reply{margin-top:16px;line-height:1.6}
.reply .msg{margin:0 0 12px}
.reply h2{font-size:16px;letter-spacing:-.3px;margin:16px 0 10px}
.working{display:flex;align-items:center;color:var(--muted)}
.working.running::before{margin-inline-end:10px;width:13px;height:13px;flex:none}
.working .waited{margin-inline-start:6px;font-variant-numeric:tabular-nums}
.card .num{display:inline-block;margin-inline-end:8px;color:var(--muted);font-weight:600}
.content{position:relative}
.composer{padding:8px 9px;padding-inline-start:16px}
.act{min-height:32px;padding:5px 12px;border:1px solid var(--border);border-radius:18px;background:transparent;font-size:12.5px;font-weight:500}
.card.old{background:transparent}
.line{display:flex;align-items:center;flex-wrap:wrap;gap:6px 14px;margin:0 0 12px;padding:12px 15px;border:1px solid var(--border);border-radius:12px;background:var(--surface)}
.line.bad{background:var(--error-bg);color:var(--error-text);border-color:var(--error-border)}
.line .act{background:var(--surface);color:var(--text)}
#talk-note .line{margin:0}
@media(hover:hover) and (pointer:fine){.act:hover{background:var(--active)}}
@container techscout (max-width:640px){
.act{min-height:40px;padding:7px 14px;font-size:13.5px}
.turn{margin-bottom:20px}
}
</style></head><body>
<svg class="icons" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"><defs>
<symbol id="compass" viewBox="0 0 64 64"><circle cx="32" cy="32" r="20" fill="none" stroke="white" stroke-width="2" opacity=".5"/><path d="M32 8V16 M32 48V56 M8 32H16 M48 32H56" stroke="white" stroke-width="2.5" stroke-linecap="round"/><path d="M20 34L44 19L35 43L29 35Z" fill="white"/></symbol>
<symbol id="i-scout" viewBox="0 0 24 24"><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z"/></symbol>
<symbol id="i-history" viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2"/></symbol>
<symbol id="i-shield" viewBox="0 0 24 24"><path d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6Z"/></symbol>
<symbol id="i-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>
<symbol id="i-send" viewBox="0 0 24 24"><path d="M12 19V5m-6 6 6-6 6 6" stroke-width="2"/></symbol>
<symbol id="i-stop" viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/></symbol>
<symbol id="i-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></symbol>
<symbol id="i-moon" viewBox="0 0 24 24"><path d="M21 13a9 9 0 1 1-10-10 7 7 0 0 0 10 10Z"/></symbol>
</defs></svg>
<template id="warn-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 2 20h20Zm0 7v4m0 3v.01"/></svg></template>
<template id="logo-icon"><svg aria-hidden="true"><use href="#compass"/></svg></template>
<a class="skip-link" href="#content">Skip to content</a>
<div class="frame"><div class="app" id="app">
<aside class="side" id="sidebar" aria-label="TechScout sidebar">
<a class="brand" href="/" aria-label="TechScout home"><span class="logo"><svg aria-hidden="true"><use href="#compass"/></svg></span><span>techscout<span class="brand-dot">.</span></span></a>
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
<a class="brand mobile-brand" href="/" aria-label="TechScout home"><span>techscout<span class="brand-dot">.</span></span></a>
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
</section>
<section class="page" id="view-recent" aria-labelledby="recent-title" hidden>
<h1 id="recent-title" tabindex="-1">Recent searches</h1>
<div id="saved-list"><div class="empty">Loading...</div></div>
</section>
</div>
<div class="chat-bottom" id="chat-bottom" hidden>
<div id="talk-note"></div><div class="sr-only" id="talk-status" role="status"></div>
<form id="f2" class="composer" aria-label="Message Scout"><label class="sr-only" for="reply" id="reply-label">Message Scout</label>
<textarea id="reply" dir="auto" rows="1" maxlength="1500" required enterkeyhint="send"></textarea>
<button id="go2" class="send" type="submit" aria-label="Send"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><use href="#i-send"/></svg></button></form>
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
function button(cls,text,run,key){const b=el('button',cls,text);b.type='button';if(key)b.dataset.k=key;b.addEventListener('click',run);return b}
const MAX_RECENT=10;
// chat: the conversation on screen, as the server sent it. waiting: the message being sent. problem: what went wrong.
// live: the conversation of this page that is running, kept apart from the one on screen so another can be opened
// meanwhile. openRun: the id of the conversation on screen.
let chat=null,waiting=null,problem=null,drawn=new Map(),scrolledTo=null,wasOn=false,stopped='',live=null,openRun=null,
 conversations=[],opened=0,ticking=false,reloading=false;
// Appearance: System follows the device; the header button picks light or dark outright.
const dark=matchMedia('(prefers-color-scheme: dark)');
function isDark(t){return t==='dark'||(t!=='light'&&dark.matches)}
function applyTheme(t){theme=t;if(t==='light'||t==='dark')document.documentElement.dataset.theme=t;else delete document.documentElement.dataset.theme;
 const next=isDark(t)?'light':'dark';const b=$('theme-toggle');b.setAttribute('aria-label','Switch to '+next+' mode');b.title='Switch to '+next+' mode';
 b.querySelector('use').setAttribute('href',isDark(t)?'#i-sun':'#i-moon')}
function setTheme(t){applyTheme(t);store('techscout-theme',t)}
let theme=stored('techscout-theme')||'system';if(theme!=='light'&&theme!=='dark')theme='system';applyTheme(theme);
// The team console marks a browser after a team member signs in there (app/scout/admin.py). Only those browsers
// show its link; the sign-in, not this marker, decides who gets in.
if(stored('techscout-team')==='1'){$('team-nav').hidden=false;$('team-link').hidden=false}
// Log out shows only in a browser signed in with the login page's cookie, which scripts cannot read: the server says so
// by sending such a browser home from /login (app/scout/login.py).
fetch('/login',{redirect:'manual'}).then(r=>{if(r.type==='opaqueredirect')$('log-out').hidden=false}).catch(()=>{});
$('theme-toggle').addEventListener('click',()=>setTheme(isDark(theme)?'light':'dark'));
dark.addEventListener('change',()=>applyTheme(theme));
function show(view,focus){for(const v of ['home','chat','recent'])$('view-'+v).hidden=v!==view;
 const page=view==='home'||view==='chat'?'scout':view;
 for(const b of document.querySelectorAll('[data-page]')){if(b.dataset.page===page)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')}
 $('chat-bottom').hidden=view!=='chat';$('phone-new').hidden=view!=='chat';
 $('content').scrollTop=0;if(view==='recent')loadRecent();
 const t=focus===false?null:document.querySelector('#view-'+view+' h1');if(t)t.focus({preventScroll:true})}
function grow(t){t.style.height='auto';t.style.height=Math.min(t.scrollHeight,160)+'px'}
for(const t of [$('text'),$('reply')]){t.addEventListener('input',()=>grow(t));
 t.addEventListener('keydown',ev=>{if(ev.key==='Enter'&&!ev.shiftKey&&!ev.isComposing){ev.preventDefault();t.form.requestSubmit()}})}
try{const q=new URLSearchParams(location.hash.slice(1)).get('q');if(q){$('text').value=q.slice(0,1500);history.replaceState(null,'',location.pathname)}}catch(e){}
function detail(j){const d=j&&j.detail;return typeof d==='string'?d:Array.isArray(d)?'Check your text: 1 to 1500 characters.':''}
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
// Recent: this page's running conversation first while the server's list does not have it yet.
function rows(){const list=conversations.map(c=>({id:c.id,text:c.first||'',running:active(c)}));
 return (live&&!list.some(x=>x.id===live.id)?[{id:live.id,text:live.text}]:[]).concat(list)}
function renderRecent(){$('busy-dot').hidden=!active(live);const box=$('recent');box.textContent='';const q=$('recent-q').value.trim().toLowerCase();
 const all=rows(),list=all.filter(x=>!q||x.text.toLowerCase().includes(q)).slice(0,MAX_RECENT);
 if(!list.length)box.appendChild(el('span','recent',q?'No matching searches':'No searches yet'));
 for(const x of list){const on=active(live)&&x.id===live.id||x.running===true;const b=button(on?'recent running':'recent',x.text,()=>openTalk(x.id));b.dir='auto';
  b.title=(on?'Searching now: ':'')+x.text;if(x.id===openRun)b.setAttribute('aria-current','true');box.appendChild(b)}
 const page=$('saved-list');page.textContent='';
 if(!all.length)page.appendChild(el('div','empty','Your searches will appear here.'));
 for(const x of all){const row=el('div','saved-row'),s=el('span'),t=el('strong',active(live)&&x.id===live.id?'running':'',x.text);t.dir='auto';s.appendChild(t);
  const b=button('chip','Open',()=>openTalk(x.id));b.setAttribute('aria-label','Open '+x.text);row.appendChild(s);row.appendChild(b);page.appendChild(row)}}
async function loadRecent(){let a=[];try{const r=await ask('/api/conversations');if(r.ok&&Array.isArray(r.j))a=r.j}catch(e){}
 conversations=a;renderRecent();
 if(!reloading&&a.some(c=>active(c)&&!(live&&live.id===c.id))){reloading=true;setTimeout(()=>{reloading=false;loadRecent()},5000)}}
$('f').addEventListener('submit',ev=>{ev.preventDefault();start($('text').value)});
$('f2').addEventListener('submit',ev=>{ev.preventDefault();start($('reply').value)});
$('go2').addEventListener('click',ev=>{if(active(chat)){ev.preventDefault();stop()}});
document.addEventListener('click',ev=>{const b=ev.target.closest('button');if(!b)return;
 if(b.hasAttribute('data-new')){opened++;wipe();remember(null);openRun=null;renderRecent();$('text').value='';$('reply').value='';grow($('text'));$('state').textContent='';drawBottom();show('home',false);$('text').focus()}
 else if(b.dataset.page)show(b.dataset.page==='scout'?($('conv').childElementCount?'chat':'home'):b.dataset.page)});
// The words of a conversation, in the language Scout answers it in. Every string from the server is drawn with
// textContent; links go through link(), which only opens https.
const WORDS={
en:{you:'You: ',open:'Open at ',notMatch:'Checked, but not a match',basis:'listed price; VAT and delivery not checked',inStock:'In stock',
 noStock:'Stock not published',cond:{new:'New',not_stated:'Condition not stated',used:'Used',refurbished:'Refurbished',open_box:'Open box'},
 unreviewed:'Seller not reviewed by TechScout',asOf:'As read at ',reading:'Reading your message...',searching:'Searching the shops...',
 writing:'Writing the answer...',wait1:'Waiting for another search to finish...',waitA:'Waiting. You are number ',waitB:' in line...',stop:'Stop',
 send:'Send',again:'Try again',fresh:'New search',cut:'Scout was interrupted before it finished.',stopping:'Stopping...',stopped:'Stopped.',
 limit:'This conversation has reached its limit.',daily:'Scout has reached its limit for today. Please come back tomorrow.',
 readonly:'This conversation was started in another browser.',offline:'Could not reach TechScout.',failed:'Something went wrong.',
 changed:'This conversation changed in another tab.',message:'Message Scout',replied:'Scout replied.',full:'Scout is busy. Try again in a moment.',
 gone404:'This conversation is no longer available.',slow:'This is taking longer than usual. You can wait, or stop and try again.'},
ar:{you:'أنت: ',open:'افتح لدى ',notMatch:'تمّ التحقق منها بس مش مطابقة',basis:'السعر المعلن، من دون التحقق من الضريبة والتوصيل',inStock:'متوفر',
 noStock:'التوفر غير مذكور',cond:{new:'جديد',not_stated:'الحالة غير مذكورة',used:'مستعمل',refurbished:'مجدد',open_box:'علبة مفتوحة'},
 unreviewed:'بائع لم تراجعه TechScout',asOf:'كما قُرئ عند ',reading:'أقرأ رسالتك...',searching:'أبحث في المتاجر...',writing:'أكتب الجواب...',
 wait1:'بانتظار انتهاء بحث آخر...',waitA:'بالانتظار. رقمك ',waitB:' في الدور...',stop:'إيقاف',send:'إرسال',again:'حاول مجدداً',fresh:'بحث جديد',
 cut:'انقطع Scout قبل أن ينتهي.',stopping:'جارٍ الإيقاف...',stopped:'تم الإيقاف.',limit:'وصلت هذه المحادثة إلى حدها الأقصى.',daily:'وصل Scout إلى حده اليومي. عد غداً من فضلك.',
 readonly:'بدأت هذه المحادثة في متصفح آخر.',offline:'تعذر الوصول إلى TechScout.',failed:'حدث خطأ ما.',changed:'تغيرت هذه المحادثة في نافذة أخرى.',
 message:'اكتب إلى Scout',replied:'أجاب Scout.',full:'Scout مشغول. حاول بعد قليل.',gone404:'لم تعد هذه المحادثة متاحة.',
 slow:'يستغرق هذا وقتاً أطول من المعتاد. يمكنك الانتظار، أو الإيقاف والمحاولة مجدداً.'},
// Lebanese Arabic in Latin letters. Left to right.
arabizi:{you:'Enta: ',open:'Efta7 3and ',notMatch:'Checked, bas mesh matching',basis:'el se3er el ma3roud, bala ma net2akkad men el TVA wel delivery',
 inStock:'Mawjoud',noStock:'El stock mesh mazkour',
 cond:{new:'Jdid',not_stated:'El 7ale mesh mazkoura',used:'Mosta3mal',refurbished:'Mjadded',open_box:'3elbe maftou7a'},
 unreviewed:'Baye3 ma raja3o TechScout',asOf:'Metel ma n2ara 3al ',reading:'3am be2ra risaltak...',searching:'3am dawwer bel mahallet...',
 writing:'3am ektob el jaweb...',wait1:'Natir ba7s tene ta yekhlas...',waitA:'Natir. Ra2mak ',waitB:' bel dor...',stop:'Stop',send:'Send',
 again:'Jarreb kamen marra',fresh:'Ba7s jdid',cut:'Scout t2ata3 abel ma yekhlas.',stopping:'3am wa22ef...',stopped:'Wa2af.',limit:'Hal conversation woslet lal 7ad taba3a.',
 daily:'Scout wosel lal 7ad taba3 el yom. Rja3 bukra iza betrid.',readonly:'Hal conversation ballashet b browser tene.',
 offline:'Ma 2derna nousal la TechScout.',failed:'Sar fi ghalat.',changed:'Hal conversation tghayyaret b tab tene.',message:'Ktob la Scout',
 replied:'Scout jeweb.',full:'Scout mashghoul. Jarreb ba3d shway.',gone404:'Hal conversation ma 3adet mawjoude.',
 slow:'3am tekhod wa2t aktar men el 3ade. Fik tentor, aw twa22ef w tjarreb kamen marra.'}};
function active(c){return !!c&&(c.status==='queued'||c.status==='running')}
function working(){return !!waiting&&!waiting.failed||active(chat)}
// A limit is reached as soon as its last turn is accepted: that turn still runs and can be stopped.
function writable(){return !chat||chat.can_write!==false&&!chat.error&&(active(chat)||chat.status!=='limit'&&!(chat.limits||{}).reached)}
// Arabic letters select Arabic, clear Latin words switch back, a short reply keeps what was there.
function language(text,before){if(/[؀-ۿ]/.test(text))return 'ar';return (text.match(/[A-Za-z]{2,}/g)||[]).length>2?'en':before}
// The server names the conversation's language (Arabizi cannot be told from English here); a message being sent in
// Arabic letters switches at once.
function talkLanguage(){let l='en';for(const m of (chat&&chat.messages)||[])if(m.role==='buyer')l=language(m.text||'',l);
 if(chat&&WORDS[chat.language])l=chat.language;
 if(waiting&&waiting.text)l=WORDS[chat&&chat.language]?(/[؀-ۿ]/.test(waiting.text)?'ar':l):language(waiting.text,l);return l}
function words(){return WORDS[talkLanguage()]}
function clock(iso){const d=new Date(iso);if(!iso||isNaN(d))return '';const t=d.toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit'});
 return d.toDateString()===new Date().toDateString()?t:d.toLocaleDateString('en-GB',{day:'numeric',month:'short'})+', '+t}
function older(rec,m){const a=Date.parse(rec.read_at),b=Date.parse(m.at);return !(b-a<120000)}
function offerCard(rec,m,w,newest){const o=rec.offer||{},n=rec.number,current=newest&&rec.state==='current';
 const c=el('article',current?'card':'card old'),info=el('div','info'),buy=el('div','buy');c.setAttribute('aria-label',(n?n+', ':'')+(o.shop||'')+', '+(o.title||''));c.appendChild(info);c.appendChild(buy);
 const s=el('div','shop');if(n)s.appendChild(el('span','num',n));s.appendChild(el('bdi','',o.shop));info.appendChild(s);
 const t=el('div','title');t.appendChild(el('bdi','',o.title));info.appendChild(t);
 const p=el('div','price');p.appendChild(el('bdi','',(o.currency||'')+' '+o.price));buy.appendChild(p);buy.appendChild(el('div','basis',o.price_note||w.basis));
 const f=el('div','facts');f.appendChild(o.in_stock===true?fact(w.inStock):fact(w.noStock,'caution'));
 f.appendChild(fact(w.cond[o.condition]||o.condition,o.condition==='new'?'':'caution'));info.appendChild(f);
 if(!current||older(rec,m))info.appendChild(el('div','meta',w.asOf+clock(rec.read_at)));
 if(o.outside_directory){const x=el('div','seller-note caution');x.appendChild($('warn-icon').content.cloneNode(true));x.appendChild(el('span','',w.unreviewed));info.appendChild(x)}
 if((o.gaps||[]).length){const ul=el('ul','gaps');for(const g of o.gaps){const li=el('li','',g);li.dir='auto';ul.appendChild(li)}info.appendChild(ul)}
 const go=link(o.url,w.open+o.shop);go.classList.add('view');buy.appendChild(go);return c}
// The offers of one reply: what Scout recommends, then what it checked that does not fit.
function cardGroups(m,w,current){const box=el('div'),recs=m.offers.map(id=>((chat&&chat.offers)||{})[id]).filter(r=>r&&r.offer);
 for(const [tier,title] of [['best',''],['alternative',w.notMatch]]){const list=recs.filter(r=>(r.offer.tier==='alternative')===(tier==='alternative'));if(!list.length)continue;
  if(title)box.appendChild(el('h2','',title));
  const g=el('div','cards');for(const r of list)g.appendChild(offerCard(r,m,w,current));box.appendChild(g)}
 return box}
function head(){const h=el('div','answer-head'),l=el('span','logo');l.appendChild($('logo-icon').content.cloneNode(true));h.appendChild(l);h.appendChild(el('strong','','Scout'));return h}
function lineBox(text,bad,action,key){const d=el('div',bad?'line bad':'line'),s=el('span','',text);s.dir='auto';d.appendChild(s);if(action)d.appendChild(button('act',action[0],action[1],key||'line'));return d}
function progressText(w){const p=(chat&&chat.progress)||{};if(chat&&!waiting&&stopped===chat.id+'/'+lastTurn())return w.stopping;if(chat&&(p.queue>0||chat.status==='queued'))return p.queue>1?w.waitA+p.queue+w.waitB:w.wait1;return w[p.kind]||w.reading}
// Since when the newest turn has been waiting: the server's time of the buyer's message when this page's clock agrees
// with it (a reload in the middle of a search), else when this page first saw the turn working.
let began=0,beganFor='',waitNode=null,slowNode=null,slowText='';
// Each turn has its own start: the conversation on screen and how many buyer messages it has, the one being sent included.
function since(){const said=((chat&&chat.messages)||[]).filter(x=>x.role==='buyer'),m=said[said.length-1],t=Date.parse(m&&m.at||''),key=opened+'/'+(said.length+(waiting?1:0));
 if(!began||beganFor!==key){began=Date.now();beganFor=key}
 return !waiting&&!isNaN(t)&&began-t>=0&&began-t<600000?t:began}
function waitedText(){const s=Math.max(0,Math.floor((Date.now()-since())/1000));return ' '+Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}
function updateWait(){if(!working()){began=0;waitNode=slowNode=null;return}if(waitNode)waitNode.textContent=waitedText();
 if(slowNode&&!slowNode.textContent&&Date.now()-since()>=75000)slowNode.textContent=slowText}
function progressBox(w){const box=el('div'),line=el('div','working running',progressText(w));waitNode=el('span','waited',waitedText());line.appendChild(waitNode);box.appendChild(line);
 slowText=w.slow;slowNode=el('div','meta','');box.appendChild(slowNode);updateWait();return box}
// Scout's reply is plain text: the marks of a bold phrase (**like this**) are not drawn, the words stay (#665).
function plainText(t){return typeof t==='string'?t.replace(/\*\*([^\s*](?:[^*\n]*[^\s*])?)\*\*/g,'$1'):t}
function turnBox(list,w,lang,last,latest){const t=el('section','turn');t.dir=lang==='ar'?'rtl':'ltr';t.lang=lang==='arabizi'?'ar-Latn':lang;
 for(const m of list.filter(x=>x.role==='buyer'&&x.text)){const b=el('div','bubble');b.dir='auto';b.appendChild(el('span','sr-only',w.you));b.appendChild(document.createTextNode(m.text));t.appendChild(b)}
 const said=list.filter(x=>x.role==='scout'),busyHere=last&&working(),cut=last&&chat&&chat.status==='interrupted';
 if(!said.length&&!busyHere&&!cut&&!(last&&problem))return t;
 const r=el('article','reply');r.setAttribute('aria-label','Scout');r.appendChild(head());t.appendChild(r);
 for(const m of said){for(const x of Array.isArray(m.lines)?m.lines:m.text?[m.text]:[]){const p=el('div','msg',plainText(x));p.dir='auto';r.appendChild(p)}
  if((m.offers||[]).length)r.appendChild(cardGroups(m,w,m===latest))}
 if(busyHere)r.appendChild(progressBox(w));
 // A turn that failed (the server marks its message) can be sent again with the same words.
 if(last&&!busyHere&&!cut&&!problem&&writable()&&said.length&&said[said.length-1].retry&&lastText())r.appendChild(lineBox('',false,[w.again,tryAgain],'again'));
 if(cut)r.appendChild(lineBox(stopped===chat.id+'/'+lastTurn()?w.stopped:w.cut,false,writable()&&lastText()?[w.again,tryAgain]:null));
 if(last&&problem)r.appendChild(lineBox(problem.text,true,problem.again?[problem.label||w.again,problem.again]:null));
 return t}
function drawChat(){const box=$('conv'),turns=new Map(),langs=new Map();let lang='en';
 const all=((chat&&chat.messages)||[]).concat(waiting?[{turn:'new',role:'buyer',text:waiting.text}]:[]);
 for(const m of all){if(!m||!['buyer','scout'].includes(m.role))continue;if(!turns.has(m.turn))turns.set(m.turn,[]);turns.get(m.turn).push(m);if(m.role==='buyer')lang=language(m.text||'',lang);langs.set(m.turn,lang)}
 for(const [k,list] of turns){const s=list.find(x=>x.role==='scout'&&WORDS[x.lang]);if(s)langs.set(k,s.lang)}
 const ids=[...turns.keys()],withOffers=all.filter(m=>m.role==='scout'&&(m.offers||[]).length),latest=withOffers[withOffers.length-1];
 for(const k of [...drawn.keys()])if(!turns.has(k)){drawn.get(k).node.remove();drawn.delete(k)}
 const c=$('content'),still=scrolledTo!==null&&Math.abs(c.scrollTop-scrolledTo)<4,f=document.activeElement,key=f&&f.dataset?f.dataset.k:null;let added=false;
 ids.forEach((id,i)=>{const list=turns.get(id),last=i===ids.length-1;
  const sig=JSON.stringify([list,last,working(),writable(),list.map(m=>(m.offers||[]).map(o=>((chat&&chat.offers)||{})[o])),list.includes(latest),last?[chat&&chat.status,chat&&chat.progress,problem&&problem.text,stopped]:0]);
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
function keys(){try{const k=JSON.parse(stored('techscout-keys')||'{}');return k&&typeof k==='object'?k:{}}catch(e){return {}}}
function keep(id,key){const k=keys();delete k[id];k[id]=key;store('techscout-keys',JSON.stringify(Object.fromEntries(Object.entries(k).slice(-100))))}
function headers(id){const h={'Content-Type':'application/json'},k=id&&keys()[id];if(k)h['X-Conversation-Key']=k;return h}
async function ask(path,id,body){const o={headers:headers(id)};if(body){o.method='POST';o.body=JSON.stringify(body)}
 const r=await fetch(path,o);let j={};try{j=await r.json()}catch(e){if(r.ok)throw e}return {ok:r.ok,status:r.status,j:j||{}}}
function path(id){return '/api/conversations/'+encodeURIComponent(id)}
function lastTurn(){return ((chat&&chat.messages)||[]).reduce((a,m)=>Math.max(a,m.turn||0),chat&&chat.turn||0)}
function lastText(){const m=((chat&&chat.messages)||[]).filter(x=>x.role==='buyer').pop();return m&&m.text||''}
function clientId(){const c=globalThis.crypto;return c&&c.randomUUID?c.randomUUID():Date.now().toString(36)+Math.random().toString(36).slice(2)}
function wipe(){chat=waiting=problem=null;drawn=new Map();scrolledTo=null;$('conv').textContent='';$('talk-note').textContent='';$('f2').hidden=false}
function remember(id){try{history.replaceState(null,'',location.pathname+(id?'#c='+encodeURIComponent(id):''))}catch(e){}}
// The newest state wins: an answer that was on its way while a newer one arrived is dropped.
function take(j,at){if(at!==opened||!j||!j.id)return;if(chat&&chat.id===j.id&&(chat.version||0)>(j.version||0))return;
 chat=j;openRun=j.id;remember(j.id);mark(j);drawChat()}
function mark(j){const on=active(j);
 if(on)live={id:j.id,text:((j.messages||[]).find(m=>m.role==='buyer')||{}).text||'',status:j.status};
 else if(live&&live.id===j.id){live=null;loadRecent();return}
 renderRecent();if(on)tick()}
function lost(){chat.can_write=false;problem={text:words().gone404,again:fresh,label:words().fresh}}
async function refresh(id,at){try{const r=await ask(path(id),id);if(r.ok)take(r.j,at);else if(r.status===404&&at===opened){if(live&&live.id===id)live=null;chat.status='idle';lost();drawChat();renderRecent()}return r.ok}catch(e){return false}}
function tick(){if(ticking)return;ticking=true;setTimeout(async()=>{ticking=false;updateWait();const on=active(chat)?chat.id:null;
 if(on)await refresh(on,opened);
 if(live&&live.id!==on){const id=live.id;try{const r=await ask(path(id),id);if(r.ok)mark(r.j);else if(r.status===404){live=null;renderRecent()}}catch(e){}}
 if(live||active(chat))tick()},1000)}
async function send(w){const at=opened,id=chat&&chat.id,first=!id;problem=null;w.failed=false;waiting=w;if($('view-chat').hidden)show('chat',false);drawChat();
 const body=first?{text:w.text,client_id:w.client_id}:{text:w.text,client_id:w.client_id,expects:w.expects};
 let r=null;try{r=await ask(first?'/api/conversations':path(id)+'/messages',id,body)}catch(e){}
 if(r&&r.ok&&first&&r.j.key)keep(r.j.conversation,r.j.key);
 if(at!==opened){if(r&&r.ok){live={id:first?r.j.conversation:id,text:w.text,status:'queued'};renderRecent();tick()}return}
 if(!r||r.status>=500){w.failed=true;problem={text:r?detail(r.j)||words().failed:words().offline,again:()=>send(w)};drawChat();if(r&&chat)await refresh(chat.id,at);return}
 waiting=null;
 if(r.ok){const turn=r.j.turn||lastTurn()+1;
  if(first){chat={id:r.j.conversation,version:0,status:'queued',can_write:true,messages:[],offers:{}};remember(chat.id)}
  else chat={...chat,status:'queued',progress:null};
  chat.turn=turn;chat.messages=chat.messages.concat([{turn,role:'buyer',text:w.text}]);openRun=chat.id;mark(chat);drawChat();await refresh(chat.id,at);return}
 const said=detail(r.j)||(r.status===429?words().full:words().failed);
 if(first){wipe();show('home',false);$('text').value=w.text;grow($('text'));$('state').textContent=said;$('text').focus();return}
 if(!$('reply').value){$('reply').value=w.text;grow($('reply'))}
 if(r.status===403)chat.can_write=false;else problem={text:r.status===409?words().changed:said};
 if(r.status===404)lost();
 drawChat();if(r.status===409||r.status===429)await refresh(id,at)}
function start(value){$('state').textContent='';const text=(value||'').trim();if(!text||working()||!writable())return;
 if(!chat||!$('view-home').hidden)wipe();
 $('text').value='';$('reply').value='';if(!chat)openRun=null;
 send({text,client_id:clientId(),expects:chat?chat.version:undefined});
 $('text').style.height='auto';grow($('reply'))}
function tryAgain(){const text=lastText();if(text&&!working())send({text,client_id:clientId(),expects:chat.version})}
async function stop(){if(!chat||waiting)return;const id=chat.id,at=opened,turn=lastTurn();stopped=id+'/'+turn;drawChat();
 let r=null;try{r=await ask(path(id)+'/stop',id,{turn})}catch(e){}if(!r||!r.ok)stopped='';await refresh(id,at)}
function fresh(){$('top-new').click()}
async function openTalk(id){const at=++opened;let r;try{r=await ask(path(id),id)}catch(e){return}if(!r.ok&&at===opened&&r.status===404)remember(null);if(!r.ok||at!==opened)return;
 wipe();$('reply').value='';openRun=id;show('chat');grow($('reply'));take(r.j,at)}
show('home',false);drawBottom();loadRecent();
// A reload in the middle of a conversation comes back to it (#665): its id is kept in the address.
try{const c=new URLSearchParams(location.hash.slice(1)).get('c');if(c&&/^[A-Za-z0-9_-]{1,64}$/.test(c))openTalk(c)}catch(e){}
</script></body></html>"""
