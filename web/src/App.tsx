import {t, useLocale, setLocale, supportedLocales, useLocaleLoading} from './i18n'
import {API_VERSION} from '../../packages/typescript-sdk/src/events.ts'
import { useEffect, useRef, useState, lazy, Suspense } from 'react'
import { ApiClient, ApiError, browserAuth, normalizeBaseUrl, type BrowserSession, type Organization, type Agent, type Connection, type Task, type CurrentIdentity, type Page } from './api'
import AuthPanel from './AuthPanel'
import {handoffHash, initialHandoff, parseHandoff, rememberLoginHandoff} from './agentHandoff'
import {AgentShare, SharedAgentTask} from './SharedAgent'
import FirstTaskGuide from './FirstTaskGuide'
import SupplierPilot from './SupplierPilot'
import OrganizationMembers from './OrganizationMembers'
import OrganizationSecurity from './OrganizationSecurity'
const OrganizationConfiguration=lazy(()=>import('./OrganizationConfiguration'))
const ProductCapabilities=lazy(()=>import('./ProductCapabilities'))
import {canAdminSecurity} from './security'
import {canAdminMembers} from './members'
import {DraftVault,sameIdentity,type DraftScope} from './draftVault'
import { AgentForm, ConnectionForm, TaskForm } from './forms'
import { dateTime, money, number, terminalStatuses } from './format'
import TaskDetails from './TaskDetails'
import DecisionQueue from './DecisionQueue'
import {decisionTab, type DecisionTab} from './taskAttention'
import { BudgetBar, EmptyState, ErrorNotice, Icon, Loading, Modal, Status } from './ui'

type View = 'tasks' | 'agents' | 'connection' | 'members' | 'security' | 'configuration' | 'capabilities'
const organizationStorageKey = 'agent-platform.organization'
function savedOrganization() { try { return localStorage.getItem(organizationStorageKey) ?? '' } catch { return '' } }
function uniqueById<T extends { id: string }>(items: T[]) { return [...new Map(items.map(item => [item.id, item])).values()] }

async function readLoadedPages<T extends {id: string}>(read: (cursor?: string) => Promise<Page<T>>, count: number) {
  let page = await read()
  const items = [...page.data]
  for (let index = 1; index < count && page.next_cursor; index++) {
    page = await read(page.next_cursor)
    items.push(...page.data)
  }
  return {data: uniqueById(items), next_cursor: page.next_cursor}
}

export default function App() {
  const locale = useLocale()
  const {busy: languageBusy, error: languageError} = useLocaleLoading()
  const [handoff, setHandoff] = useState(initialHandoff)
  const [justPublished, setJustPublished] = useState<Agent | null>(null)
  const [view, setView] = useState<View>(handoff ? 'connection' : 'tasks')
  const [mobileNav, setMobileNav] = useState(false)
  const [oidcEnabled, setOidcEnabled] = useState<boolean | null>(null)
  const [session, setSession] = useState<BrowserSession | null>(null)
  const [organizations, setOrganizations] = useState<Organization[]>([])
  const [organizationCursor, setOrganizationCursor] = useState<string | undefined>()
  const [authError, setAuthError] = useState<unknown>(null)
  const [authRefresh, setAuthRefresh] = useState(0)
  const [authBusy, setAuthBusy] = useState(false)
  const [connection, setConnection] = useState<Connection | null>(null)
  const vault=useRef(new DraftVault()).current
  const [draftScope,setDraftScope]=useState<DraftScope|null>(null)
  const [api, setApi] = useState<ApiClient | null>(null)
  const [identity,setIdentity]=useState<CurrentIdentity|null>(null)
  const [connecting, setConnecting] = useState(false)
  const [connectError, setConnectError] = useState<unknown>(null)
  const [agents, setAgents] = useState<Agent[]>([])
  const [tasks, setTasks] = useState<Task[]>([])
  const [taskCursor, setTaskCursor] = useState<string | undefined>()
  const [attentionPage, setAttentionPage] = useState<Page<Task> | null>(null)
  const [attentionError, setAttentionError] = useState<unknown>(null)
  const [agentCursor, setAgentCursor] = useState<string | undefined>()
  const [loadingMore, setLoadingMore] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [refresh, setRefresh] = useState(0)
  const [selectedTask, setSelectedTask] = useState<{ id: string; tab: DecisionTab } | null>(null)
  const [modal, setModal] = useState<'task' | 'supplier' | 'agent' | 'first-agent' | null>(null)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [announcement, setAnnouncement] = useState('')
  const activeClient = useRef<ApiClient | null>(null)
  const connectAttempt = useRef(0)
  const taskPages = useRef(1)
  const attentionPages = useRef(1)
  const agentPages = useRef(1)
  const nativeAPI = new URL('/api/v1', window.location.origin).href
  const canShare = draftScope?.server === nativeAPI
  const linkMatches = Boolean(handoff && canShare && draftScope?.organization === handoff.organization && identity?.organization_id === handoff.organization)
  const reviewLink = handoff && 'task' in handoff && linkMatches ? handoff : null
  const shownTask = reviewLink ? {id:reviewLink.task, tab:'result' as const} : selectedTask
  const inboxView = view === 'tasks' && (filter === 'attention' || filter === 'assigned_review') ? filter : undefined
  const inboxTaskOpen = Boolean(inboxView && selectedTask)

  useEffect(() => {
    // OIDC returns to the workspace root. Restore only the validated same-tab link.
    const link = initialHandoff()
    if (link && !window.location.hash) window.history.replaceState(window.history.state, '', handoffHash(link))
    rememberLoginHandoff(null)
    function onHashChange() {
      const next = parseHandoff(window.location.hash)
      setHandoff(next)
      if (next) {
        setSelectedTask(null)
        setModal(null)
        setView(activeClient.current ? 'tasks' : 'connection')
      }
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  function closeHandoff() {
    setHandoff(null)
    rememberLoginHandoff(null)
    if (parseHandoff(window.location.hash)) {
      window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search)
    }
  }

  useEffect(()=>{const handler=(event:BeforeUnloadEvent)=>{if(vault.size){event.preventDefault();event.returnValue=''}};window.addEventListener('beforeunload',handler);return()=>window.removeEventListener('beforeunload',handler)},[vault])

  useEffect(() => {
    let stopped = false
    async function initialize() {
      setAuthBusy(true); setAuthError(null)
      try {
        const config = await browserAuth.config()
        if (stopped) return
        setOidcEnabled(config.oidc_enabled)
        if (!config.oidc_enabled) return
        const current = await browserAuth.session()
        const page = await browserAuth.organizations()
        if (stopped) return
        setSession(current); setOrganizations(page.data); setOrganizationCursor(page.next_cursor)
        const link = parseHandoff(window.location.hash)
        const choice = link ? page.data.find(org => org.id === link.organization)
          : page.data.find(org => org.id === savedOrganization()) ?? (page.data.length === 1 && !page.next_cursor ? page.data[0] : undefined)
        if (choice) await connect({ baseUrl: '/api/v1', organizationId: choice.id, token: '', mode: 'session', csrfToken: current.csrf_token })
        else setView('connection')
      } catch (cause) {
        if (stopped) return
        if (cause instanceof ApiError && cause.code === 'unauthenticated') { disconnect(); setSession(null); setOrganizations([]); setOrganizationCursor(undefined); setView('connection') }
        else setAuthError(cause)
      } finally { if (!stopped) setAuthBusy(false) }
    }
    void initialize()
    return () => { stopped = true }
  }, [authRefresh])

  useEffect(() => {
    if (!api) return
    const controller = new AbortController()
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined
    async function load() {
      try {
        const identity=await api!.currentIdentity(controller.signal)
        if(!draftScope||!sameIdentity(draftScope,identity))throw new ApiError(t('Учётная запись изменилась. Подключите пространство заново.'),'unauthenticated')
        if (linkMatches) {
          setIdentity(identity)
          return
        }
        const readAgents = () => readLoadedPages(cursor => api!.agents(cursor, controller.signal), agentPages.current)
        if (inboxView) {
          // A queue refresh reads its own pages. The catalogue is needed when
          // showing task details, and task creation loads it on demand.
          const [inbox, agentPage] = await Promise.all([
            readLoadedPages(cursor => api!.taskInbox(inboxView, cursor, controller.signal), attentionPages.current)
              .then(page => ({page, error: null})).catch((error: unknown) => ({page: null, error})),
            inboxTaskOpen ? readAgents() : null,
          ])
          if (stopped || activeClient.current !== api) return
          if (inbox.error instanceof ApiError && ['unauthenticated', 'forbidden'].includes(inbox.error.code)) throw inbox.error
          setAttentionPage(inbox.page)
          setAttentionError(inbox.error)
          if (agentPage) {
            setAgents(agentPage.data)
            setAgentCursor(agentPage.next_cursor)
          }
        } else {
          const [taskPage, agentPage] = await Promise.all([
            readLoadedPages(cursor => api!.tasks(cursor, controller.signal), taskPages.current),
            readAgents(),
          ])
          if (stopped || activeClient.current !== api) return
          setTasks(taskPage.data)
          setTaskCursor(taskPage.next_cursor)
          setAgents(agentPage.data)
          setAgentCursor(agentPage.next_cursor)
        }
        setIdentity(identity);setView(current=>(current==='members'&&!canAdminMembers(identity))||(current==='security'&&!canAdminSecurity(identity))?'tasks':current)
        setError(null)
      } catch (cause) {
        if (stopped || controller.signal.aborted || activeClient.current !== api) return
        setError(cause)
        if (inboxView) setAttentionPage(null)
        if (cause instanceof ApiError && ['unauthenticated', 'forbidden'].includes(cause.code)) {
          setTasks([]); setAgents([]); setTaskCursor(undefined); setAgentCursor(undefined); disconnect();setView('connection')
        }
      } finally {
        if (!stopped && activeClient.current === api) {
          setLoading(false)
          timer = setTimeout(load, 15000)
        }
      }
    }
    void load()
    return () => { stopped = true; controller.abort(); clearTimeout(timer) }
  }, [api, draftScope, refresh, inboxView, inboxTaskOpen, linkMatches])

  async function connect(next: Connection) {
    const attempt = ++connectAttempt.current
    setJustPublished(null)
    setTaskCursor(undefined); setAgentCursor(undefined)
    setConnecting(true); setConnectError(null); setApi(null); setConnection(null); setIdentity(null)
    activeClient.current = null; taskPages.current = 1; agentPages.current = 1
    resetAttention()
    setTasks([]); setAgents([]); setSelectedTask(null); setModal(null); setError(null); setLoading(false)
    try {
      const client = new ApiClient(next)
      const identity=await client.currentIdentity()
      const scope={server:new URL(normalizeBaseUrl(next.baseUrl),window.location.origin).toString().replace(/\/+$/,''),principal:identity.principal_id,organization:identity.organization_id}
      const handoff = parseHandoff(window.location.hash)
      if (scope.server !== nativeAPI || handoff?.organization !== scope.organization) {
        const [taskPage, agentPage] = await Promise.all([client.tasks(), client.agents()])
        if (attempt !== connectAttempt.current) return
        setTasks(taskPage.data); setTaskCursor(taskPage.next_cursor)
        setAgents(agentPage.data); setAgentCursor(agentPage.next_cursor)
      }
      if (attempt !== connectAttempt.current) return
      activeClient.current = client; setConnection(next); setDraftScope(scope); setApi(client); setIdentity(identity)
      try { localStorage.setItem(organizationStorageKey, next.organizationId) } catch { /* Storage is optional. */ }
      setView('tasks'); setAnnouncement('Рабочее пространство подключено.')
    } catch (cause) { if (attempt === connectAttempt.current) setConnectError(cause) } finally { if (attempt === connectAttempt.current) setConnecting(false) }
  }

  function disconnect(explicit=false) {
    if(explicit&&vault.size&&!window.confirm(t("В памяти есть несохранённые правки. Удалить их и отключиться?")))return
    setJustPublished(null)
    if(explicit)vault.clear()
    setDraftScope(null);setIdentity(null)
    connectAttempt.current += 1
    activeClient.current = null; taskPages.current = 1; agentPages.current = 1
    resetAttention()
    setApi(null); setConnection(null); setTasks([]); setAgents([]); setSelectedTask(null); setModal(null)
    setTaskCursor(undefined); setAgentCursor(undefined); setError(null); setConnectError(null); setLoading(false)
    setView('tasks'); setAnnouncement('Подключение закрыто. Токен удалён из состояния приложения.')
  }

  async function endSession() {
    if (!session) { disconnect(true); return }
    if(vault.size&&!window.confirm(t("В памяти есть несохранённые правки. Удалить их и выйти?")))return
    setAuthBusy(true); setAuthError(null)
    try { await browserAuth.logout(session.csrf_token); vault.clear(); disconnect(); setSession(null); setOrganizations([]); setOrganizationCursor(undefined); setView('connection') }
    catch (cause) { setAuthError(cause) } finally { setAuthBusy(false) }
  }
  async function rotateSession() {
    if (!session) return
    setAuthBusy(true); setAuthError(null)
    try {
      const next = await browserAuth.rotate(session.csrf_token)
      setSession(next)
      if (connection?.mode === 'session') await connect({ ...connection, csrfToken: next.csrf_token })
    } catch (cause) { setAuthError(cause) } finally { setAuthBusy(false) }
  }
  async function moreOrganizations() {
    if (!organizationCursor) return
    setAuthBusy(true)
    try { const page = await browserAuth.organizations(organizationCursor); setOrganizations(current => uniqueById([...current, ...page.data])); setOrganizationCursor(page.next_cursor); setAuthError(null) }
    catch (cause) { setAuthError(cause) } finally { setAuthBusy(false) }
  }

  function navigate(next: View) { if (handoff && next !== 'connection') closeHandoff(); setJustPublished(null); setView(next); setSelectedTask(null); setMobileNav(false) }
  function openTask(id: string, tab: DecisionTab = 'result') { if (handoff) closeHandoff(); setSelectedTask({id, tab}) }
  function reload() { setLoading(true); setRefresh(value => value + 1) }
  function taskCreated(id: string) {
    setJustPublished(null)
    setModal(null)
    openTask(id)
    reload()
    setAnnouncement('Задача создана.')
  }
  function resetAttention() {
    attentionPages.current = 1
    setAttentionPage(null)
    setAttentionError(null)
  }
  function selectTaskFilter(next: string) {
    if (next !== filter) {
      resetAttention()
      if (inboxView && next !== 'attention' && next !== 'assigned_review') {
        setTasks([])
        setTaskCursor(undefined)
        setLoading(true)
      }
    }
    setFilter(next)
  }

  async function loadMore(kind: 'tasks' | 'agents') {
    if (!api) return
    const activeApi = api
    setLoadingMore(true)
    try {
      if (kind === 'tasks') {
        const page = await activeApi.tasks(taskCursor)
        if (activeClient.current !== activeApi) return
        taskPages.current += 1
        setTasks(previous => uniqueById([...previous, ...page.data])); setTaskCursor(page.next_cursor)
      } else {
        const page = await activeApi.agents(agentCursor)
        if (activeClient.current !== activeApi) return
        agentPages.current += 1
        setAgents(previous => uniqueById([...previous, ...page.data])); setAgentCursor(page.next_cursor)
      }
      setError(null)
    } catch (cause) { if (activeClient.current === activeApi) setError(cause) } finally { setLoadingMore(false) }
  }

  const allAttention = inboxView === 'attention' ? attentionPage : null
  const attention = allAttention?.data.length ?? (inboxView ? 0 : tasks.filter(task => decisionTab(task) !== null).length)
  const attentionCount = number(attention) + (allAttention?.next_cursor ? '+' : '')
  const active = tasks.filter(task => ['queued', 'running'].includes(task.status)).length
  const completed = tasks.filter(task => task.status === 'succeeded').length
  const showFirstTaskGuide = !inboxView && !loading && !error && tasks.length === 0 && !taskCursor && Boolean(identity?.permissions.includes('tasks.create'))
  const publishedAgents = agents.filter(agent => agent.published)
  const visibleTasks = inboxView ? attentionPage?.data ?? [] : tasks
  const visibleCursor = inboxView ? attentionPage?.next_cursor : taskCursor
  const filteredTasks = visibleTasks.filter(task => {
    const matchesFilter = inboxView || filter === 'all' || (filter === 'active' && !terminalStatuses.has(task.status)) || (filter === 'completed' && terminalStatuses.has(task.status))
    return matchesFilter && `${task.goal} ${task.id}`.toLocaleLowerCase(locale).includes(search.toLocaleLowerCase(locale))
  })
  const title = view === 'tasks' ? t("Задачи") : view === 'agents' ? t("Агенты") : view === 'members' ? t("Участники") : view === 'security' ? t("Безопасность") : view === 'configuration' ? t("Настройки подключений") : view === 'capabilities' ? t("Возможности") : t("Подключение")

  return <div className="app-shell">
    <a href="#main" className="skip-link">{t("К содержимому")}</a>
    {mobileNav && <button className="nav-scrim" aria-label={t("Закрыть навигацию")} onClick={() => setMobileNav(false)} />}
    <aside className={`sidebar ${mobileNav ? 'is-open' : ''}`} aria-label={t("Основная навигация")}>
      <a className="brand" href="#" onClick={event => { event.preventDefault(); navigate('tasks') }}><span className="brand-mark"><span /><span /><span /></span><div>RunVerge<small>Workspace</small></div></a>
      <div className="workspace-switch"><span className="workspace-avatar">W</span><div><strong>{t("Рабочее пространство")}</strong><small>{organizations.find(org => org.id === connection?.organizationId)?.name ?? (connection ? t("Организация подключена") : t("Выберите организацию"))}</small></div></div>
      <div className="nav-caption">{t("РАБОТА")}</div>
      <nav><button className={`nav-item ${view === 'tasks' ? 'active' : ''}`} onClick={() => navigate('tasks')} aria-current={view === 'tasks' ? 'page' : undefined}><Icon name="tasks" />{t("Задачи")}{attention > 0 && <span className="nav-count">{attentionCount}</span>}</button><button className={`nav-item ${view === 'agents' ? 'active' : ''}`} onClick={() => navigate('agents')} aria-current={view === 'agents' ? 'page' : undefined}><Icon name="agents" />{t("Агенты")}</button></nav>
      <div className="sidebar-bottom">{api&&identity&&<button className={`nav-item ${view==='capabilities'?'active':''}`} onClick={()=>navigate('capabilities')} aria-current={view==='capabilities'?'page':undefined}><Icon name="file"/>{t("Возможности")}</button>}{api&&identity&&<button className={`nav-item ${view==='configuration'?'active':''}`} onClick={()=>navigate('configuration')} aria-current={view==='configuration'?'page':undefined}><Icon name="settings"/>{t("Настройки подключений")}</button>}{canAdminSecurity(identity)&&<button className={`nav-item ${view === 'security' ? 'active' : ''}`} onClick={()=>navigate('security')} aria-current={view === 'security' ? 'page' : undefined}><Icon name="shield"/>{t("Безопасность")}</button>}{canAdminMembers(identity)&&<button className={`nav-item ${view === 'members' ? 'active' : ''}`} onClick={() => navigate('members')} aria-current={view === 'members' ? 'page' : undefined}><Icon name="shield"/>{t("Участники")}</button>}<div className="sidebar-note"><Icon name="shield" /><p>{t("Права, расходы и ход работы — под контролем сервера.")}</p></div><button className={`nav-item ${view === 'connection' ? 'active' : ''}`} onClick={() => navigate('connection')} aria-current={view === 'connection' ? 'page' : undefined}><Icon name="settings" />{t("Подключение")}</button><div className="org-footer"><span className={`connection-dot ${api ? 'connected' : ''}`} /><div><strong>{api ? t("Подключено") : t("Нет подключения")}</strong><small title={connection?.organizationId}>{connection?.organizationId ?? t("Добавьте организацию")}</small></div></div></div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div className="breadcrumb"><button className="icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label={t("Открыть навигацию")}><Icon name="menu" /></button><span>Workspace</span><span className="breadcrumb-divider">/</span><strong>{title}</strong></div><div className="topbar-right"><label><span className="sr-only">{t("Язык интерфейса")}</span><select aria-label="Interface language" value={locale} disabled={languageBusy} aria-busy={languageBusy} onChange={event => void setLocale(event.target.value)} style={{maxWidth:110, padding:"5px", borderRadius:6, border:"1px solid #dbe3df", background:"#fff", color:"#344b40"}}>{supportedLocales.map(item => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label><span className={`connection-indicator ${api ? 'connected' : ''}`}><span />{api ? t("API подключён") : authBusy ? t("Проверяем вход") : t("Не подключено")}</span><span className="version-pill">{t("Версия ·")} {API_VERSION}</span></div></header>
      <main id="main" tabIndex={-1}>
        <div className="sr-only" role="status">{t(announcement)}</div>
        {handoff && !linkMatches && <div className="notice notice-info">
          <div><strong>{'task' in handoff ? t('Ссылка на черновик') : t('Ссылка на агента')}</strong><p>{'task' in handoff ? t('Войдите в организацию {organization}, чтобы открыть этот черновик.', {organization:handoff.organization}) : t('Войдите в организацию {organization}, чтобы поручить задачу этому агенту.', {organization: handoff.organization})}</p></div>
          {view !== 'connection' && <button className="button button-small button-secondary" onClick={() => navigate('connection')}>{t('Подключение')}</button>}
          <button className="button button-small button-secondary" onClick={closeHandoff}>{t('Закрыть')}</button>
        </div>}
        {languageError && <ErrorNotice error={new Error(t("Не удалось загрузить язык. Проверьте подключение и выберите язык ещё раз."))} />}
        {view !== 'connection' && <ErrorNotice error={authError} onRetry={() => setAuthRefresh(value => value + 1)} />}
        {view === 'connection' ? <>
          <div className="page-heading"><div><div className="eyebrow">{t("РАБОЧЕЕ ПРОСТРАНСТВО")}</div><h1>{t("Подключение")}</h1><p>{t("Подключитесь к серверу своей организации.")}</p></div>{api && !oidcEnabled && <button className="button button-secondary" onClick={()=>disconnect(true)}>{t("Отключиться")}</button>}</div>
          {oidcEnabled === null ? <section className="panel connection-panel"><p>{t("Проверяем способ входа…")}</p><ErrorNotice error={authError} onRetry={() => setAuthRefresh(value => value + 1)} /></section> : oidcEnabled ? <AuthPanel onSignIn={() => rememberLoginHandoff(handoff)} session={session} organizations={organizations} selected={connection?.organizationId} busy={authBusy || connecting} error={authError || connectError} more={Boolean(organizationCursor)} onRefresh={() => setAuthRefresh(value => value + 1)} onSelect={id => { if (session) void connect({ baseUrl: '/api/v1', organizationId: id, token: '', mode: 'session', csrfToken: session.csrf_token }) }} onMore={() => void moreOrganizations()} onRotate={() => void rotateSession()} onLogout={() => void endSession()} /> : <>
          <div className="settings-grid"><section className="panel connection-panel"><div className="panel-title"><h2>{t("Доступ к платформе")}</h2><Icon name="link" /></div><ConnectionForm key={handoff ? handoffHash(handoff) : 'manual'} initial={handoff ? {baseUrl: '/api/v1', organizationId: handoff.organization, token: ''} : connection ?? { baseUrl: '/api/v1', organizationId: savedOrganization(), token: '' }} busy={connecting} error={connectError} onConnect={next => void connect(next)} /></section><aside className="connection-guide"><span className="guide-icon"><Icon name="shield" /></span><h2>{t("Ваше рабочее пространство")}</h2><p>{t("Используйте идентификатор организации и токен, выданные при настройке сервера.")}</p><ul><li>{t("Доступ к задачам определяет сервер.")}</li><li>{t("Токен не записывается в локальное хранилище.")}</li><li>{t("Организация запоминается на этом устройстве.")}</li></ul><p className="muted">{t("В этой версии вход выполняется по токену. Экран не предоставляет дополнительных полномочий.")}</p></aside></div></>}

        </> : view === 'capabilities' && api && identity ? <Suspense fallback={<Loading/>}><ProductCapabilities key={`${identity.organization_id}:${identity.principal_id}`} api={api} identity={identity} onIdentity={next=>{if(activeClient.current===api)setIdentity(next)}} onUnauthenticated={()=>{if(activeClient.current!==api)return;disconnect();setView('connection')}}/></Suspense> : view === 'configuration' && api && identity ? <Suspense fallback={<Loading/>}><OrganizationConfiguration key={`${identity.organization_id}:${identity.principal_id}`} api={api} identity={identity} onIdentity={next=>{if(activeClient.current===api)setIdentity(next)}} onUnauthenticated={()=>{if(activeClient.current!==api)return;disconnect();setView('connection')}} onOpenTask={id=>{openTask(id);setView('tasks')}}/></Suspense> : view === 'security' && api && identity ? <OrganizationSecurity key={`${identity.organization_id}:${identity.principal_id}`} api={api} identity={identity} onIdentity={next=>{if(activeClient.current!==api)return;setIdentity(next);if(!canAdminSecurity(next))setView('tasks')}} onUnauthenticated={()=>{if(activeClient.current!==api)return;disconnect();setView('connection')}}/> : view === 'members' && api && identity ? <OrganizationMembers key={`${identity.organization_id}:${identity.principal_id}`} api={api} identity={identity} onIdentity={next=>{if(activeClient.current!==api)return;setIdentity(next);if(!canAdminMembers(next))setView('tasks')}} onUnauthenticated={()=>{if(activeClient.current!==api)return;disconnect();setView('connection')}}/> : shownTask && api && draftScope && view === 'tasks' ? <TaskDetails identity={identity} vault={vault} draftScope={draftScope} onOpenTask={openTask} key={`${connection?.organizationId}:${shownTask.id}:${reviewLink?.candidate ?? ''}`} api={api} taskId={shownTask.id} pinnedCandidate={reviewLink?.candidate} initialTab={shownTask.tab} backLabel={filter === 'attention' ? 'Нужно внимание' : undefined} agents={agents} onBack={() => { if (reviewLink) closeHandoff(); setSelectedTask(null) }} onChanged={reload} /> : <>
          <div className="page-heading"><div><div className="eyebrow">{t("РАБОЧЕЕ ПРОСТРАНСТВО")}</div><h1>{title}</h1><p>{view === 'tasks' ? t("Поручайте работу и следите за проверяемым результатом.") : t("Определяйте исполнителей и публикуйте готовые версии.")}</p></div><div className="heading-actions">{api && <button className="icon-button bordered" onClick={reload} disabled={loading} aria-label={t("Обновить список")}><Icon name="refresh" className={loading ? 'spinning' : ''} /></button>}<button className="button button-primary" disabled={!api || (view === 'tasks' && (inboxView ? !identity?.permissions.includes('tasks.create') : !publishedAgents.length))} onClick={() => setModal(view === 'tasks' ? 'task' : 'agent')}><Icon name="plus" />{view === 'tasks' ? t("Новая задача") : t("Создать агента")}</button></div></div>
          <ErrorNotice error={error} onRetry={reload} />
          {!api ? <section className="panel welcome-panel"><div className="welcome-illustration"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><span className="welcome-node node-one"><Icon name="agents" /></span><span className="welcome-node node-two"><Icon name="file" /></span><span className="welcome-node node-three"><Icon name="check" /></span><span className="welcome-center"><Icon name="tasks" /></span></div><EmptyState icon="link" title={t("Начните с подключения")} description={t("Задачи, агенты и расходы появятся после подключения к API вашей организации.")} action={<button className="button button-primary" onClick={() => navigate('connection')}>{t("Подключить пространство")}<Icon name="arrow" /></button>} /></section> : view === 'tasks' ? <>
            {justPublished && canShare && justPublished.organization_id === identity?.organization_id && <div className="notice notice-info">
              <div><strong>{justPublished.name} · v{justPublished.version}</strong><p>{t('Версия агента опубликована.')}</p><AgentShare agent={justPublished} /></div>
            </div>}
            {!inboxView && identity?.permissions.includes('tasks.create') && <section className="panel first-task-guide" aria-labelledby="supplier-pilot-heading">
              <h2 id="supplier-pilot-heading">{t('Сравнение предложений поставщиков')}</h2>
              <p>{t('Добавьте предложения двух поставщиков. Агент составит таблицу с ценами, цитатами и открытыми вопросами. Коллега сможет проверить расчёт и принять результат.')}</p>
              <button type="button" className="button button-primary" onClick={() => setModal('supplier')}>{t('Сравнить два предложения поставщиков')}</button>
            </section>}
            {showFirstTaskGuide && !publishedAgents.some(agent => agent.output_format === 'supplier_comparison_v1') && <FirstTaskGuide agents={agents} moreAgents={Boolean(agentCursor)} identity={identity} onCreateAgent={() => setModal('first-agent')} onAgents={() => navigate('agents')} onTask={() => setModal('task')} />}
            {!inboxView && <><div className="stats-grid"><div className="stat-card"><span className="stat-icon"><Icon name="activity" /></span><div><span>{t("В работе и очереди")}</span><strong>{number(active)}</strong></div></div><div className="stat-card"><span className="stat-icon warm"><Icon name="clock" /></span><div><span>{t("Нужно внимание")}</span><strong>{attentionCount}</strong></div></div><div className="stat-card"><span className="stat-icon green"><Icon name="check" /></span><div><span>{t("Завершено")}</span><strong>{number(completed)}</strong></div></div></div><div className="stats-note">{t("По загруженным задачам · обновление каждые 15 секунд")}</div></>}
            {!inboxView && !publishedAgents.length && !showFirstTaskGuide && <div className="notice notice-info"><Icon name="agents" /><div><strong>{t("Нужен опубликованный агент")}</strong><p>{t("Создайте исполнителя и опубликуйте его версию, чтобы начать работу.")}</p></div><button className="button button-small button-secondary" onClick={() => navigate('agents')}>{t("К агентам")}<Icon name="arrow" /></button></div>}
            <section className="panel task-list"><div className="list-toolbar"><div className="filter-buttons" aria-label={t("Фильтр задач")}>{[['all', t("Все")], ['active', t("Активные")], ['attention', t("Нужно внимание")], ['assigned_review', t("Назначено мне")], ['completed', t("Завершённые")]].map(([value, label]) => <button key={value} className={filter === value ? 'selected' : ''} aria-pressed={filter === value} onClick={() => selectTaskFilter(value)}>{label}</button>)}</div><input className="search-input" aria-label={t("Поиск по загруженным задачам")} placeholder={t("Найти задачу…")} value={search} onChange={event => setSearch(event.target.value)} /></div>
              {inboxView ? (
                error ? null
                : attentionError ? <ErrorNotice error={attentionError} onRetry={loading ? undefined : reload} />
                : !attentionPage ? <Loading />
                : filteredTasks.length ? <DecisionQueue tasks={filteredTasks} onOpen={openTask} assigned={inboxView === 'assigned_review'} />
                : search ? <EmptyState title={t("Ничего не найдено")} description={t("Измените поиск или фильтр. Поиск выполняется по загруженным задачам.")} />
                : inboxView === 'assigned_review' ? <EmptyState title={t("Вам пока не назначили проверок")} description={t("Здесь появятся черновики, которые коллеги передадут вам на проверку.")} />
                : <EmptyState title={t("Очередь решений пуста")} description={t("Здесь появятся задачи, которым нужна проверка, подтверждение или помощь.")} />
              ) : filteredTasks.length ? <div className="task-table-wrap"><table className="task-table"><thead><tr><th scope="col">{t("Задача")}</th><th scope="col">{t("Статус")}</th><th scope="col">{t("Расходы")}</th><th scope="col">{t("Создана")}</th><th scope="col"><span className="sr-only">{t("Открыть")}</span></th></tr></thead><tbody>{filteredTasks.map(task => <tr key={task.id}><td><button className="task-name" onClick={() => openTask(task.id)}>{task.goal}</button><div className="task-agent"><Icon name="agents" />{agents.find(agent => agent.id === task.agent_id)?.name ?? task.agent_id.slice(0, 12)}<span>v{task.agent_version}</span></div></td><td><Status status={task.status} /></td><td><BudgetBar budget={task.budget_microusd} spent={task.spent_microusd} reserved={task.reserved_microusd} /></td><td><time dateTime={task.created_at}>{dateTime(task.created_at)}</time></td><td><button className="icon-button" onClick={() => openTask(task.id)} aria-label={t("Открыть задачу: {value0}", {value0: task.goal})}><Icon name="arrow" /></button></td></tr>)}</tbody></table></div> : loading ? <Loading /> : <EmptyState title={tasks.length ? t("Ничего не найдено") : t("Первая задача — впереди")} description={tasks.length ? t("Измените поиск или фильтр. Поиск выполняется по загруженным задачам.") : t("Опишите ожидаемый результат и выберите опубликованного агента.")} />}
              {(!inboxView || attentionPage) && <div className="list-footer">
                <span>{t("Загружено задач:")} {number(visibleTasks.length)}</span>
                {visibleCursor && <button className="button button-small button-secondary" onClick={() => {
                  if (inboxView) { attentionPages.current += 1; reload() }
                  else void loadMore('tasks')
                }} disabled={loading || loadingMore}>{loading || loadingMore ? t("Загружаем…") : t("Загрузить ещё")}</button>}
              </div>}
            </section>
          </> : <><AgentCatalog agents={agents} shareOrganization={canShare ? identity?.organization_id : undefined} api={api} onUpdated={() => { reload(); setAnnouncement('Версия агента опубликована.') }} />{agentCursor && <div className="load-more"><button className="button button-secondary" onClick={() => void loadMore('agents')} disabled={loadingMore}>{loadingMore ? t("Загружаем…") : t("Загрузить ещё агентов")}</button></div>}</>}
        </>}
        <footer className="page-footer"><span>RunVerge Workspace</span><span>{t("Данные из API · без демонстрационных результатов")}</span></footer>
      </main>
    </div>
    {handoff && 'agent' in handoff && linkMatches && !modal && api && draftScope && <SharedAgentTask
      key={handoffHash(handoff) + ':' + draftScope.principal + ':' + identity?.permissions.includes('tasks.create')} api={api} scope={draftScope} link={handoff} onClose={closeHandoff}
      onCreated={id => {
        if (activeClient.current !== api || window.location.hash !== handoffHash(handoff)) return
        closeHandoff()
        setView('tasks')
        taskCreated(id)
      }} />}
    {modal === 'supplier' && api && identity && <SupplierPilot key={identity.organization_id+':'+identity.principal_id}
      api={api} agents={agents} cursor={agentCursor} mayCreate={identity.permissions.includes('agents.write')}
      onClose={() => setModal(null)} onCreated={taskCreated} onSaved={agent => {
        if (activeClient.current !== api) return
        setAgents(current => [agent,...current.filter(item => item.id !== agent.id)])
        if (!agent.published) { setModal(null); navigate('agents') }
        reload()
      }}/>}
    {modal === 'task' && api && draftScope && (inboxView
      ? <InboxTaskForm api={api} scope={draftScope} pages={agentPages.current} onClose={() => setModal(null)}
          onAgents={() => { setModal(null); navigate('agents') }} onCreated={taskCreated} />
      : <TaskForm api={api} agents={agents} onClose={() => setModal(null)} onCreated={taskCreated} />)}
    {(modal === 'agent' || modal === 'first-agent') && api && <AgentForm key={modal} api={api} firstAgent={modal === 'first-agent'}
      onClose={() => setModal(null)} onSaved={agent => {
        if (activeClient.current !== api) return
        setModal(null)
        setAgents(current => [agent, ...current.filter(item => item.id !== agent.id)])
        navigate(agent.published ? 'tasks' : 'agents')
        if (agent.published) setJustPublished(agent)
        reload()
        setAnnouncement(agent.published ? 'Версия агента опубликована.' : 'Черновик агента сохранён.')
      }} />}
  </div>
}

function InboxTaskForm({api, scope, pages, onClose, onAgents, onCreated}: {
  api: ApiClient
  scope: DraftScope
  pages: number
  onClose: () => void
  onAgents: () => void
  onCreated: (id: string) => void
}) {
  const [agents, setAgents] = useState<Agent[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const current = await api.currentIdentity(controller.signal)
        if (!sameIdentity(scope, current)) throw new ApiError(t('Учётная запись изменилась. Подключите пространство заново.'), 'unauthenticated')
        if (!current.permissions.includes('tasks.create')) throw new ApiError(t('Нет прав на создание задач.'), 'forbidden')
        const page = await readLoadedPages(cursor => api.agents(cursor, controller.signal), pages)
        if (!controller.signal.aborted) setAgents(page.data)
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause)
      }
    }
    void load()
    return () => controller.abort()
  }, [api, scope, pages, retry])

  if (agents?.some(agent => agent.published)) {
    return <TaskForm api={api} agents={agents} onClose={onClose} onCreated={onCreated} />
  }
  return <Modal title={t("Новая задача")} onClose={onClose}>
    {error ? <ErrorNotice error={error} onRetry={() => { setError(null); setRetry(value => value + 1) }} />
      : agents ? <EmptyState icon="agents" title={t("Нужен опубликованный агент")}
          description={t("Создайте исполнителя и опубликуйте его версию, чтобы начать работу.")}
          action={<button className="button button-secondary" onClick={onAgents}>{t("К агентам")}</button>} />
      : <Loading />}
  </Modal>
}

function AgentCatalog({ agents, api, shareOrganization, onUpdated }: { agents: Agent[]; api: ApiClient; shareOrganization?: string; onUpdated: () => void }) {
  const [publishing, setPublishing] = useState<string | null>(null)
  const [error, setError] = useState<unknown>(null)
  async function publish(agent: Agent) {
    setPublishing(agent.id); setError(null)
    try { await api.publishAgent(agent); onUpdated() } catch (cause) { setError(cause) } finally { setPublishing(null) }
  }
  return <><ErrorNotice error={error} />{agents.length ? <div className="agent-grid">{agents.map(agent => <article className="panel agent-card" key={agent.id}><div className="agent-card-top"><span className="agent-avatar"><Icon name="agents" /></span><span className={`status ${agent.published ? 'status-succeeded' : 'status-queued'}`}><span className="status-dot" />{agent.published ? t("Опубликован") : t("Черновик")}</span></div><h2>{agent.name}</h2><div className="agent-model">{agent.model.startsWith('fixture:') && <span className="fixture-badge">{t("Тестовый")}</span>}<code>{agent.model}</code></div><p className="agent-instructions">{agent.instructions}</p><details className="agent-more"><summary>{t("Инструкции и инструменты")}</summary><pre className="prose-output">{agent.instructions}</pre><div className="tool-chips">{agent.tools.length ? agent.tools.map(tool => <span key={tool}>{tool}</span>) : <span>{t("Без инструментов")}</span>}</div></details><div className="agent-card-footer"><div><span>{t("Лимит задачи")}</span><strong>{money(agent.budget_microusd)}</strong></div><span className="agent-version">v{agent.version}</span>{!agent.published && <button className="button button-small button-primary" disabled={publishing !== null} onClick={() => void publish(agent)}>{publishing === agent.id ? t("Публикуем…") : t("Опубликовать")}</button>}</div>{agent.published && shareOrganization === agent.organization_id && <AgentShare agent={agent} />}</article>)}</div> : <section className="panel"><EmptyState icon="agents" title={t("Создайте первого агента")} description={t("Задайте инструкции, модель и лимит расходов. Опубликованные агенты станут доступны для новых задач.")} /></section>}</>
}
