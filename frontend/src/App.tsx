import { useState, useEffect, useRef, type FormEvent, type ReactNode } from 'react';
import { BuyerApi, type RunSnapshot, type ComparisonWorkspace, type AccountSummary, type DestinationSeller, type SavedLocation } from './api';
import { categories, demoLink, demoPage, domesticScope, examples, initialDraft, specLabels, toRequest, fromRequest, type Draft } from './request';
import { active, useWorkspace, type Transport } from './useWorkspace';
import './styles.css';
import Comparison, { requestDescription } from './Comparison';
import History, { type HistoryTransport } from './History';
import Account, { type AccountTransport } from './Account';
import Locations, { type LocationTransport } from './Locations';
import Destination, { type DestinationTransport } from './Destination';
const api = new BuyerApi();
export type AccountApi = AccountTransport & LocationTransport & DestinationTransport & Pick<BuyerApi, 'session' | 'selectDestination'>;
type View = 'search' | 'account' | 'locations';
type Choice = { runId: string; sellers: DestinationSeller[]; recipients: string[] };
/** The chat and the open page live in the URL, so a reload or the back button returns to the same chat. */
function readLocation(): { chat?: string; view: View } {
  const params = new URLSearchParams(window.location.search), view = params.get('view');
  return { chat: params.get('chat') || undefined, view: view === 'account' || view === 'locations' ? view : 'search' };
}
function writeLocation(chat: string | undefined, view: View, push = false) {
  const params = new URLSearchParams();
  if (chat) params.set('chat', chat);
  if (view !== 'search') params.set('view', view);
  const query = params.toString(), url = query ? `?${query}` : window.location.pathname;
  if (`?${query}` === window.location.search || (!query && !window.location.search)) return;
  if (push) window.history.pushState(null, '', url); else window.history.replaceState(null, '', url);
}
const phases = { interpret: 'Understanding your requirements', discover: 'Finding relevant retailers', research: 'Checking products and evidence', evaluate: 'Comparing eligible offers', verify: 'Rechecking price and availability', write: 'Preparing your comparison' };
const endings = { complete: 'Your search is complete', partial: 'Some checks could not finish', abstained: 'No verified recommendation yet', cancelled: 'Search cancelled', error: 'Search could not finish' };
/** Shown while no search worker serves this workspace: the scout runs on its own demo page (#313). */
export function DemoNotice() {
  return <p className="notice demo-notice" role="note">Live searches run on the scout demo page while the scout is being connected to this workspace. Start it with <code>python -m app.scout.server</code> and open <a href={demoPage} target="_blank" rel="noopener noreferrer">{new URL(demoPage).host}</a>. Your saved searches and account stay here.</p>;
}
/**
 * While searches run on the demo page, only the buyer's words reach it (demoLink), so the category,
 * budget, condition, specification, fulfillment, city and payment controls are hidden rather than
 * silently dropped, and the buyer is asked to write those requirements in the search box.
 */
export function RequestForm({ draft, setDraft, onSubmit, busy, refining, searchEnabled = true }: { draft: Draft; setDraft: (d: Draft) => void; onSubmit: (e: FormEvent) => void; busy: boolean; refining: boolean; searchEnabled?: boolean }) {
  const field = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft({ ...draft, [key]: value });
  return <form onSubmit={onSubmit} className="request-form">
    {searchEnabled && <div className="category-row" aria-label="Product category">{Object.entries(categories).map(([key, label]) => <button key={key} type="button" aria-pressed={draft.category === key} onClick={() => setDraft({ ...draft, category: key as Draft['category'], spec: '' })}>{label}</button>)}</div>}
    <label className="input-label" htmlFor="request">What are you looking for?</label>
    <div className="search-box"><textarea id="request" dir="auto" maxLength={4000} required value={draft.text} onChange={e => field('text', e.target.value)} aria-describedby={searchEnabled ? undefined : 'request-hint'} placeholder={searchEnabled ? 'A light laptop for university, around $1,000…' : 'Sony WH-CH520, under $60, new…'} />{searchEnabled
      ? <button className="primary" disabled={busy} type="submit">{busy ? 'Updating…' : refining ? 'Update search' : 'Find my options'} <span aria-hidden="true">↗</span></button>
      : <a className="primary demo-link" href={demoLink(draft.text)} target="_blank" rel="noopener noreferrer">Search on the demo page <span aria-hidden="true">↗</span></a>}</div>
    {!searchEnabled && <><p className="demo-hint" id="request-hint">Write your budget, condition and must-have specs in your own words, for example “Sony WH-CH520, under $60, new”. “Under” or “up to” sets a hard price ceiling.</p><DemoNotice /></>}
    {searchEnabled && <><div className="form-options"><label>Search for <select value={draft.kind} onChange={e => field('kind', e.target.value as Draft['kind'])}><option value="needs">My needs</option><option value="exact_model">An exact model</option></select></label><span className="muted">Product links are recognized automatically.</span></div>
    <details className="filters" open><summary>Your requirements <span>Editable at any time</span></summary><div className="filter-grid">
      <label>Target budget · {draft.currency}<input inputMode="decimal" placeholder="Around…" value={draft.target} onChange={e => field('target', e.target.value)} /></label>
      <label>Hard maximum · {draft.currency}<input inputMode="decimal" placeholder="Optional ceiling" value={draft.maximum} onChange={e => field('maximum', e.target.value)} /></label>
      <label>Budget currency<select value={draft.currency} onChange={e=>field("currency",e.target.value)}>{[...new Set(["USD","LBP","EUR","AED",draft.currency])].map(c=><option key={c}>{c}</option>)}</select></label>
      <label>City in Lebanon<input value={draft.city} placeholder="Any city" onChange={e => field('city', e.target.value)} /></label>
      {specLabels[draft.category] && <label>{specLabels[draft.category]}<input inputMode="numeric" value={draft.spec} placeholder="No requirement" onChange={e => field('spec', e.target.value)} /></label>}
      <label>Condition<select value={draft.condition} onChange={e => field('condition', e.target.value as Draft['condition'])}><option value="new">New only</option><option value="used">Used only</option><option value="refurbished">Refurbished only</option></select></label>
      <label>Fulfillment<select value={draft.mode} onChange={e => setDraft({ ...draft, mode: e.target.value as Draft['mode'], branch: '' })}><option value="any">Delivery or pickup</option><option value="delivery">Delivery</option><option value="pickup">Pickup</option></select></label>
      {draft.mode === 'pickup' && <label>Pickup branch code (optional)<input value={draft.branch} placeholder="Branch code from the retailer" onChange={e => field('branch', e.target.value)} /></label>}
      <label>Payment<select value={draft.payment} onChange={e => field('payment', e.target.value as Draft['payment'])}><option value="">No preference</option><option value="cash">Cash</option><option value="card">Card</option></select></label>
    </div><p className="muted">A target is a preference. Only a hard maximum is a price ceiling. Your original wording is kept for interpretation.</p></details></>}
  </form>;
}
export function Progress({ snapshot, busy, cancel, clarify, searchEnabled = true }: { snapshot: RunSnapshot; busy: boolean; cancel: () => void; clarify: (answer: string) => void; searchEnabled?: boolean }) {
  const [answer, setAnswer] = useState('');
  const title = snapshot.status === 'queued' ? 'Waiting to start' : snapshot.status === 'clarification' ? 'One detail to clarify' : snapshot.status === 'running' ? phases[snapshot.phase] : endings[snapshot.status];
  return <section className="progress panel" aria-label="Search progress"><div className="section-heading"><div><span className="eyebrow">SEARCH · REVISION {snapshot.request.revision}</span><h2 role="status">{title}</h2></div>{active(snapshot) && <button type="button" disabled={busy} onClick={cancel}>Cancel search</button>}</div>
    {snapshot.request.intent.kind !== 'product_link' && <p><strong>Searching for </strong>{requestDescription(snapshot.request)}</p>}
    {snapshot.stop_reason && <p>{snapshot.stop_reason}</p>}
    {snapshot.explanation && <div className="explanation" aria-label="Explanation of these results"><h3>About these results{snapshot.explanation.source === 'fallback' && <span className="badge">Standard summary</span>}</h3><p>{snapshot.explanation.text}</p><small className="muted">{snapshot.explanation.source === 'fallback' ? 'A standard summary of every checked fact, in a fixed order.' : 'Written only from facts checked by the rules above; the model chooses which checked facts to show, never new ones.'}</small></div>}
    {snapshot.status === 'queued' && (searchEnabled
      ? <p className="muted">Your request is saved. Results will appear when a research worker starts.</p>
      : <p className="muted">No research worker is connected to this workspace yet, so this search will not start. Cancel it and search on the scout demo page instead.</p>)}
    {snapshot.clarification && <form onSubmit={e => { e.preventDefault(); if (answer.trim()) clarify(answer.trim()); }}><label>{snapshot.clarification.question}<input value={answer} onChange={e => setAnswer(e.target.value)} maxLength={4000} required /></label><p className="muted">{snapshot.clarification.material_reason}</p><button className="primary" disabled={busy}>Continue search</button></form>}
    <div className="coverage">{[['Discovered',snapshot.coverage?.discovered],['Attempted',snapshot.coverage?.attempted],['Retrieved',snapshot.coverage?.retrieved],['Qualifying',snapshot.coverage?.qualifying]].map(([label,count]) => <span key={String(label)}><strong>{count ?? 0}</strong>{label} retailers</span>)}</div>
    {snapshot.provisional.length > 0 && <div className="provisional"><h3>Early candidates <span className="badge">Checking · not verified</span></h3>{snapshot.provisional.map(candidate => <article key={candidate.offer.offer_id}><strong>{candidate.offer.variant.product.manufacturer} {candidate.offer.variant.product.model}</strong><p>{candidate.offer.seller.name} · Originally observed {new Date(candidate.observed_at).toLocaleString()}</p><small>Price, stock and eligibility still need checks for this search.</small></article>)}</div>}
  </section>;
}
/**
 * searchEnabled: false until a search worker serves this API. The scout runs standalone (#313), so the
 * form links to the scout demo page instead of queuing searches nobody picks up; history, saved
 * comparisons and accounts keep working. Tests of the search flow pass true.
 */
export default function App({ transport = api, historyTransport = api, accountTransport = api, renderResults, searchEnabled = false }: { transport?: Transport; historyTransport?: HistoryTransport; accountTransport?: AccountApi; renderResults?: (workspace: ComparisonWorkspace) => ReactNode; searchEnabled?: boolean }) {
  const [draft, setDraft] = useState<Draft>(initialDraft), [validation, setValidation] = useState('');
  const state = useWorkspace(transport);
  const [account, setAccount] = useState<AccountSummary | null>(), [view, setView] = useState<View>(() => readLocation().view);
  const [choice, setChoice] = useState<Choice>(), [destinationRefresh, setDestinationRefresh] = useState(0);
  const resumed = useRef(false);
  const chatId = state.workspace?.current.run.run_id;
  useEffect(() => {
    let live = true;
    accountTransport.session().then(info => { if (live) setAccount(info.account ?? null); }).catch(() => { if (live) setAccount(null); });
    return () => { live = false; };
  }, [accountTransport]);
  useEffect(() => {
    // Once: reopen the chat named in the address bar, or forget a chat this session no longer owns.
    if (resumed.current) return;
    resumed.current = true;
    const { chat } = readLocation();
    if (chat) void state.resume(chat).then(found => { if (!found) writeLocation(undefined, readLocation().view); });
  });
  useEffect(() => { if (chatId) writeLocation(chatId, readLocation().view); }, [chatId]);
  useEffect(() => {
    const back = () => { const next = readLocation(); setView(next.view); if (next.view === 'search') setChoice(undefined); };
    window.addEventListener('popstate', back);
    return () => window.removeEventListener('popstate', back);
  }, []);
  const go = (next: View) => { setView(next); writeLocation(chatId, next, true); };
  const backToChat = () => { setChoice(undefined); go('search'); };
  const chooseAddress = (sellers: DestinationSeller[], recipients: string[]) => {
    if (!chatId) return;
    setChoice({ runId: chatId, sellers, recipients });
    go(account ? 'locations' : 'account');
  };
  const selectLocation = async (location: SavedLocation) => {
    if (!choice) return;
    await accountTransport.selectDestination(choice.runId, location.location_id, choice.recipients);
    setDestinationRefresh(value => value + 1);
    backToChat();
  };
  const [followup,setFollowup] = useState('');
  const [dirty, setDirty] = useState(false);
  const edit = (next: Draft) => { setDirty(true); setDraft(next); };
  useEffect(() => { if (state.workspace && !dirty && !state.busy && !state.error) setDraft(fromRequest(state.workspace.current.request)); }, [state.workspace, dirty, state.busy, state.error]);
  const submit = (e: FormEvent) => { e.preventDefault(); setValidation(''); if (!searchEnabled) return; try { const request = toRequest(draft, state.workspace?.current.request); setDirty(false); void state.submit(request); } catch (error) { setValidation(error instanceof Error ? error.message : 'Check your requirements.'); } };
  const [theme, setTheme] = useState<'system' | 'light' | 'dark'>(() => { try { const value = localStorage.getItem('techscout-theme'); return value === 'light' || value === 'dark' ? value : 'system'; } catch { return 'system'; } });
  useEffect(() => { if (theme === 'system') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = theme; try { localStorage.setItem('techscout-theme', theme); } catch { /* storage unavailable */ } }, [theme]);
  const mobileNav = <nav className="mobile-nav" aria-label="Mobile navigation">
    <button type="button" aria-current={view === 'search' ? 'page' : undefined} onClick={backToChat}><span aria-hidden="true">⌕</span>Scout</button>
    <button type="button" aria-current={view === 'locations' ? 'page' : undefined} onClick={() => go('locations')}><span aria-hidden="true">⌖</span>Locations</button>
    <button type="button" aria-current={view === 'account' ? 'page' : undefined} onClick={() => go('account')}><span aria-hidden="true">◎</span>Account</button>
  </nav>;
  const header = <header className="topbar"><a className="brand" href="/" aria-label="TechScout home"><span className="brand-mark"><svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="20" fill="none" stroke="white" strokeWidth="2" opacity=".5"/><path d="M32 8V16 M32 48V56 M8 32H16 M48 32H56" stroke="white" strokeWidth="2.5" strokeLinecap="round"/><path d="M20 34L44 19L35 43L29 35Z" fill="white"/></svg></span>techscout<span className="brand-dot">.</span></a>
    <nav className="account-nav" aria-label="Account">{account ? <><span className="muted">Signed in as <strong>{account.username}</strong></span><button type="button" onClick={() => go('locations')}>Saved locations</button><button type="button" onClick={() => go('account')}>Account</button></>
      : <button type="button" disabled={account === undefined} onClick={() => go('account')}>Sign in or create account</button>}
      <label className="theme-control">Appearance<select value={theme} onChange={e => setTheme(e.target.value as typeof theme)}><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option></select></label><span className="location">LB <span>Built for buying in Lebanon</span></span></nav></header>;
  if (view === 'account') return <>{header}<main>
    <Account api={accountTransport} account={account} onBack={backToChat}
      purpose={choice ? 'Sign in or create an account to choose a saved address. You will come back to this same comparison.' : undefined}
      onSignedIn={signedIn => { setAccount(signedIn); if (choice) go('locations'); else backToChat(); }}
      onSignedOut={() => { setAccount(null); setChoice(undefined); state.reset(); setView('search'); writeLocation(undefined, 'search'); }} />
  </main>{mobileNav}</>;
  if (view === 'locations') return <>{header}<main>
    {account ? <Locations api={accountTransport} onBack={backToChat} choosing={choice?.sellers.filter(seller => choice.recipients.includes(seller.retailer_id))} onChoose={choice ? selectLocation : undefined} />
      : <section className="panel"><h2>Saved locations</h2><p>{account === undefined ? 'Checking your account…' : 'Sign in to manage saved locations.'}</p>{account === null && <button className="primary" onClick={() => go('account')}>Sign in or create account</button>}</section>}
  </main>{mobileNav}</>;
  return <>{header}
    <main><section className="hero"><span className="eyebrow">LESS GUESSWORK. BETTER CHOICES.</span><h1>Find the right tech.<br/><span>Compare verified prices from Lebanese retailers.</span></h1><p>Tell us what matters. Prices are the shops’ listed prices, before VAT and delivery, each checked against the shop’s own page.</p></section>
      <History api={historyTransport} onDeleted={state.forget} onRecheck={searchEnabled ? request=>{setDirty(false);setValidation('');void state.startFresh({...request,market_scope:domesticScope,request_id:crypto.randomUUID(),revision:1});} : undefined}/>
      <section className="panel request-panel" aria-label="Your search"><RequestForm draft={draft} setDraft={edit} onSubmit={submit} busy={state.busy} refining={!!state.workspace} searchEnabled={searchEnabled} />{validation && <p role="alert" className="error">{validation}</p>}</section>
      {!state.workspace && <div className="examples"><span>Try an example</span>{examples.map(example => <button key={example.label} onClick={() => edit(example.draft)}>{example.label} ↗</button>)}<small>{searchEnabled ? 'These examples have preset requirements. General language interpretation happens during research.' : 'Examples fill in the search box. Only the words in the box reach the demo page.'}</small></div>}
      {state.error && <div role="alert" className="error panel"><p>{state.error}</p>{state.workspace && <button disabled={state.busy} onClick={() => void state.recover()}>Check latest status</button>}</div>}
      {state.workspace && <><Progress snapshot={state.workspace.current} busy={state.busy} cancel={() => void state.cancel()} clarify={answer => void state.clarify(answer)} searchEnabled={searchEnabled} />{renderResults ? renderResults(state.workspace) : <Comparison workspace={state.workspace}/>}
        <Destination api={accountTransport} runId={state.workspace.current.run.run_id} status={state.workspace.current.status} refresh={destinationRefresh} onChoose={chooseAddress} />
        {searchEnabled && <form className="panel refinement" onSubmit={e=>{e.preventDefault();setValidation('');try {const request=toRequest(draft,state.workspace!.current.request);request.refinement_note=[request.refinement_note,followup.trim()].filter(Boolean).join('\n');if(!followup.trim())return;void state.submit(request);}catch(error){setValidation(error instanceof Error?error.message:'Check your refinement.')}}}>
          <label htmlFor="followup">What would you like to change?</label><div className="search-box"><input id="followup" value={followup} maxLength={4000} required onChange={e=>setFollowup(e.target.value)} placeholder="Tell us what matters more, or clarify a requirement..."/><button className="primary" disabled={state.busy}>Refine comparison</button></div><p className="muted">Adds to this request. Existing filters remain in force until you explicitly edit them above. Previous results stay labelled while new evidence is checked.</p>{state.workspace.current.request.refinement_note && <p>Refinement sent: {state.workspace.current.request.refinement_note}</p>}
        </form>}{state.workspace.previous && <details className="panel previous"><summary>Previous search · revision {state.workspace.previous.request.revision}</summary><p>These results belong to earlier requirements and are not verified for your current search.</p><Comparison workspace={{schema_version:2,current:state.workspace.previous}} historical/></details>}</>}
      {!state.workspace && <section className="promise-grid"><article><span>01 / FIT</span><h2>The exact configuration</h2><p>Storage, specifications and regional differences stay visible.</p></article><article><span>02 / PRICE</span><h2>Prices as listed</h2><p>What Lebanese shops list today, before VAT and delivery, read from each shop’s page in the same search.</p></article><article><span>03 / EVIDENCE</span><h2>Checked, then explained</h2><p>Verified recommendations stay separate from promising leads.</p></article></section>}
    </main><footer><span>TECHSCOUT / BUY WITH CONTEXT</span><span>Compare here. Buy directly from the retailer.</span></footer>{mobileNav}</>;
}
