// SPDX-License-Identifier: Elastic-2.0
import {t} from './i18n'
import {useEffect,useRef,useState,type FormEvent} from 'react'
import {ApiClient,ApiError,type CurrentIdentity} from './api'
import {canAdminMembers,canManageMember,createMemberPayload,updateMemberPayload,memberHasChanges,memberText,membershipRoles,validMemberSSOSubject,type CreateMember,type MembershipRole,type OrganizationMember,type MembershipCapabilities,type MembershipAuditEntry} from './members'
import {dateTime} from './format'
import {EmptyState,ErrorNotice,Icon,Loading,Modal} from './ui'
import './OrganizationMembers.css'

// Translate trusted display maps only; preserve unknown server values.
const adminLabel=(labels:Record<string,string>,key:string)=>Object.hasOwn(labels,key)?t(labels[key]):undefined

type Dialog={kind:'create';issuer:string}|{kind:'update'|'revoke';member:OrganizationMember}
const unique=(items:OrganizationMember[])=>[...new Map(items.map(v=>[v.principal_id,v])).values()]
const actions:Record<string,string>={'member.created':'Участник добавлен','member.updated':'Доступ изменён','member.credentials_revoked':'Прежние входы отозваны'}
export default function OrganizationMembers({api,identity,onIdentity,onUnauthenticated}:{api:ApiClient;identity:CurrentIdentity;onIdentity:(next:CurrentIdentity)=>void;onUnauthenticated:()=>void}){
 const [members,setMembers]=useState<OrganizationMember[]>([]),[cursor,setCursor]=useState<string>(),[capabilities,setCapabilities]=useState<MembershipCapabilities|null>(null)
 const [audit,setAudit]=useState<MembershipAuditEntry[]>([]),[auditCursor,setAuditCursor]=useState<string>(),[auditPrincipal,setAuditPrincipal]=useState<string>()
 const [busy,setBusy]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState<unknown>(),[refresh,setRefresh]=useState(0),[notice,setNotice]=useState('')
 const [filter,setFilter]=useState('all'),[search,setSearch]=useState(''),[dialog,setDialog]=useState<Dialog|null>(null),[modalError,setModalError]=useState<unknown>(),[submitted,setSubmitted]=useState(false)
 const [name,setName]=useState(''),[selectedRole,setRole]=useState<MembershipRole>('viewer'),[active,setActive]=useState(true),[reason,setReason]=useState('')
 const [signIn,setSignIn]=useState('later'),[subject,setSubject]=useState('')
 const callbacks=useRef({onIdentity,onUnauthenticated});callbacks.current={onIdentity,onUnauthenticated}
 const currentApi=useRef(api);currentApi.current=api
 const pages=useRef(1),auditPages=useRef(1)
 const scope=`${identity.organization_id}:${identity.principal_id}`
 function clear(){setMembers([]);setCapabilities(null);setCursor(undefined);setAudit([]);setAuditCursor(undefined);setDialog(null)}
 function denied(cause:unknown){if(cause instanceof ApiError&&cause.code==='unauthenticated'){clear();callbacks.current.onUnauthenticated()}}
 async function freshIdentity(){const me=await api.currentIdentity();if(me.organization_id!==identity.organization_id||me.principal_id!==identity.principal_id)throw new ApiError(t("Учётная запись изменилась. Подключитесь заново."),'unauthenticated');callbacks.current.onIdentity(me);if(!canAdminMembers(me)){clear();throw new ApiError(t("Управление участниками больше недоступно."),'forbidden')}return me}
 useEffect(()=>{if(!canAdminMembers(identity))clear()},[identity.role,identity.permissions.join(','),scope])
 useEffect(()=>{
  const controller=new AbortController();let stopped=false;let timer:ReturnType<typeof setTimeout>|undefined
  async function load(){try{
   const me=await api.currentIdentity(controller.signal)
   if(stopped)return
   if(me.organization_id!==identity.organization_id||me.principal_id!==identity.principal_id)throw new ApiError(t("Учётная запись изменилась. Подключитесь заново."),'unauthenticated')
   callbacks.current.onIdentity(me)
   if(!canAdminMembers(me)){clear();return}
   const [caps,first,history]=await Promise.all([api.membershipCapabilities(controller.signal),api.members(undefined,controller.signal),api.membershipAudit(auditPrincipal,undefined,controller.signal)])
   let historyPage=history;const historyRows=[...history.data]
   for(let index=1;index<auditPages.current&&historyPage.next_cursor;index++){historyPage=await api.membershipAudit(auditPrincipal,historyPage.next_cursor,controller.signal);historyRows.push(...historyPage.data)}
   let page=first;const rows=[...page.data]
   for(let index=1;index<pages.current&&page.next_cursor;index++){page=await api.members(page.next_cursor,controller.signal);rows.push(...page.data)}
   if(stopped)return
   setCapabilities(caps);setMembers(unique(rows));setCursor(page.next_cursor);setAudit([...new Map(historyRows.map(v=>[v.id,v])).values()]);setAuditCursor(historyPage.next_cursor);setError(undefined)
  }catch(cause){if(stopped||controller.signal.aborted)return;setError(cause);denied(cause);if(cause instanceof ApiError&&cause.code==='forbidden'){clear();try{const me=await api.currentIdentity(controller.signal);if(!stopped)callbacks.current.onIdentity(me)}catch{/* The original denial remains visible. */}}}finally{if(!stopped){setLoading(false);timer=setTimeout(load,15000)}}}
  void load();return()=>{stopped=true;controller.abort();clearTimeout(timer)}
 },[api,scope,refresh,auditPrincipal])
 async function more(){if(!cursor)return;const owner=api;setBusy(true);try{await freshIdentity();const page=await api.members(cursor);if(currentApi.current!==owner)return;pages.current+=1;setMembers(v=>unique([...v,...page.data]));setCursor(page.next_cursor);setError(undefined)}catch(cause){setError(cause);denied(cause)}finally{setBusy(false)}}
 async function moreAudit(){if(!auditCursor)return;const owner=api;setBusy(true);try{await freshIdentity();const page=await api.membershipAudit(auditPrincipal,auditCursor);if(currentApi.current!==owner)return;auditPages.current+=1;setAudit(v=>[...new Map([...v,...page.data].map(item=>[item.id,item])).values()]);setAuditCursor(page.next_cursor)}catch(cause){setError(cause);denied(cause)}finally{setBusy(false)}}
 async function begin(kind:'create'|'update'|'revoke',member?:OrganizationMember){setBusy(true);setError(undefined);setNotice('');try{
  const me=await freshIdentity();let next:Dialog
  if(kind==='create'){
   const caps=await api.membershipCapabilities()
   setCapabilities(caps)
   if(!caps.can_create_members||!caps.assignable_roles.length)throw new ApiError(t("Создание участника сейчас запрещено."),'forbidden')
   const issuer=caps.sso_enrollment_issuer??''
   const defaultRole=issuer?'member':'viewer'
   setRole(caps.assignable_roles.includes(defaultRole)?defaultRole:caps.assignable_roles[0])
   setSignIn(issuer?'corporate':'later')
   setSubject('')
   setName('')
   setActive(true)
   next={kind,issuer}
  }
  else{const fresh=await api.member(member!.principal_id);setMembers(rows=>unique([...rows,fresh]));if(!canManageMember(me,fresh,kind==='update'?'update':'revoke_credentials'))throw new ApiError(t("Этим участником должен управлять другой уполномоченный администратор."),'forbidden');next={kind,member:fresh};setName(fresh.display_name);setRole(fresh.role);setActive(fresh.active)}
  setReason('');setSubmitted(false);setModalError(undefined);setDialog(next)
 }catch(cause){setError(cause);denied(cause)}finally{setBusy(false)}}
 async function submit(event:FormEvent){event.preventDefault();if(!dialog||busy||submitted)return;const snapshot=dialog,owner=api;setBusy(true);setModalError(undefined)
  const corporate=snapshot.kind==='create'&&Boolean(snapshot.issuer)&&signIn==='corporate'
  try{
   const me=await freshIdentity();let result:OrganizationMember
   if(snapshot.kind==='create'){
    const caps=await api.membershipCapabilities()
    setCapabilities(caps)
    if(!caps.can_create_members)throw new ApiError(t("Создание участника сейчас запрещено."),'forbidden')
    const payload:CreateMember=createMemberPayload(name,selectedRole,reason,caps.assignable_roles)
    if(corporate){
     if(caps.sso_enrollment_issuer!==snapshot.issuer)throw new ApiError(t("Настройки корпоративного входа изменились. Откройте форму заново."),'conflict')
     if(!validMemberSSOSubject(subject))throw new Error(t("Проверьте идентификатор корпоративной учётной записи."))
     payload.sso={expected_issuer:snapshot.issuer,subject}
    }
    setSubmitted(true)
    result=await api.createMember(payload)
   }
   else{const fresh=await api.member(snapshot.member.principal_id);setMembers(rows=>unique([...rows,fresh]));if(fresh.version!==snapshot.member.version)throw new ApiError(t("Карточка уже изменена. Проверьте новую версию перед отдельным сохранением."),'conflict');if(!canManageMember(me,fresh,snapshot.kind==='update'?'update':'revoke_credentials'))throw new ApiError(t("Право на это действие больше не действует."),'forbidden')
    if(snapshot.kind==='update'){const payload=updateMemberPayload(fresh,name,selectedRole,active,reason);setSubmitted(true);result=await api.updateMember(fresh.principal_id,payload)}
    else{if(!memberText(reason,4096))throw new Error("Укажите причину отзыва до 4096 байт UTF-8.");setSubmitted(true);result=await api.revokeMemberCredentials(fresh.principal_id,{expected_version:fresh.version,reason})}}
   if(currentApi.current!==owner)return
   setMembers(rows=>unique([...rows,result]))
   setDialog(null)
   if(snapshot.kind==='create'){
    setSubject('')
    const values={p0:result.display_name}
    setNotice(corporate?t("Участник «{p0}» добавлен. Теперь он может войти через корпоративную учётную запись.",values):t("Участник «{p0}» добавлен. Вход нужно настроить отдельно.",values))
   }else{
    setNotice(snapshot.kind==='revoke'?t("Прежние входы в эту организацию отозваны. Независимые разрешения задач продолжают действовать."):t("Изменения доступа сохранены."))
   }
   setRefresh(v=>v+1)
  }catch(cause){if(currentApi.current!==owner)return;setModalError(cause);denied(cause);if(cause instanceof ApiError&&['forbidden','unauthenticated'].includes(cause.code)){try{callbacks.current.onIdentity(await api.currentIdentity())}catch{/* Do not replay a rejected mutation. */}}}
  finally{if(currentApi.current===owner)setBusy(false)}
 }
 function selectAudit(principal?:string){auditPages.current=1;setAudit([]);setAuditCursor(undefined);setAuditPrincipal(principal)}
 const changed=dialog&&dialog.kind!=='create'&&members.some(v=>v.principal_id===dialog.member.principal_id&&v.version!==dialog.member.version)
 const unchanged=dialog?.kind==='update'&&!memberHasChanges(dialog.member,{display_name:name,role:selectedRole,active})
 const shown=members.filter(v=>(filter==='all'||(filter==='active'?v.active:!v.active))&&`${v.display_name} ${v.principal_id}`.toLocaleLowerCase('ru').includes(search.toLocaleLowerCase('ru')))
 const allowedRoles=dialog?.kind==='create'?capabilities?.assignable_roles??[]:dialog?.kind==='update'?dialog.member.assignable_roles:[]
 if(!canAdminMembers(identity))return <EmptyState icon="shield" title={t("Нет доступа к управлению участниками")} description={t("Права выдаёт уполномоченный администратор организации.")}/>
 return <>
  <div className="page-heading"><div><div className="eyebrow">{t("УПРАВЛЕНИЕ ОРГАНИЗАЦИЕЙ")}</div><h1>{t("Участники")}</h1><p>{t("Люди, их права и история изменений в этой организации.")}</p></div><div className="heading-actions members-heading-actions"><button className="icon-button bordered" aria-label={t("Обновить участников")} disabled={busy} onClick={()=>setRefresh(v=>v+1)}><Icon name="refresh"/></button>{capabilities?.can_create_members&&<button className="button button-primary" disabled={busy||Boolean(error)} onClick={()=>void begin('create')}><Icon name="plus"/>{t("Добавить участника")}</button>}</div></div>
  <ErrorNotice error={error} onRetry={()=>setRefresh(v=>v+1)}/>{notice&&<p className="notice notice-info" role="status">{notice}</p>}
  <section className="panel members-panel"><div className="members-toolbar"><label className="field"><span>{t("Поиск по загруженным участникам")}</span><input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder={t("Имя или идентификатор")}/></label><label className="field"><span>{t("Состояние доступа")}</span><select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">{t("Все участники")}</option><option value="active">{t("Доступ включён")}</option><option value="inactive">{t("Доступ отключён")}</option></select></label></div>
   {loading?<Loading/>:shown.length?<div className="member-list">{shown.map(member=><article className="member-card" key={member.principal_id} aria-label={t("Участник {p0}", {p0:String(member.display_name)})}><div className="member-info"><h2>{member.display_name}{member.principal_id===identity.principal_id&&<span className="member-self">{t("Это вы")}</span>}</h2><p className="digest">{member.principal_id}</p><div className="member-badges"><span>{adminLabel(membershipRoles,member.role)}</span>{member.principal_kind==='service'&&<span>{t("Служебный аккаунт · управление в «Безопасность»")}</span>}<span className={member.active&&member.principal_active?'member-enabled':'member-disabled'}>{!member.principal_active?t("Учётная запись отключена на сервере"):member.active?t("Доступ включён"):t("Доступ отключён")}</span></div><p className="muted">{t("Обновлено ")}{dateTime(member.updated_at)} {t(" · Версия ")}{member.version}{member.credentials_revoked_at&&<> {t(" · Входы отозваны ")}{dateTime(member.credentials_revoked_at)}</>}</p></div><div className="member-actions">{canManageMember(identity,member,'update')&&<button className="button button-small button-secondary" disabled={busy||Boolean(error)} onClick={()=>void begin('update',member)}>{t("Изменить доступ")}</button>}{canManageMember(identity,member,'revoke_credentials')&&<button className="button button-small button-secondary" disabled={busy||Boolean(error)} onClick={()=>void begin('revoke',member)}>{t("Отозвать прежние входы")}</button>}<button className="button button-small button-secondary" disabled={busy} onClick={()=>selectAudit(member.principal_id)}>{t("История")}</button>{member.principal_id===identity.principal_id&&<small>{t("Собственный доступ изменяет другой администратор.")}</small>}</div></article>)}</div>:<EmptyState icon="shield" title={t("Участники не найдены")} description={t("Измените поиск или загрузите следующую страницу.")}/>}
   {cursor&&<button className="button button-secondary" disabled={busy} onClick={()=>void more()}>{t("Загрузить ещё участников")}</button>}
   <p className="aside-note">{t("Показано ")}{members.length} {t(" загруженных участников. Сервер защищает последнего активного владельца; страница не вычисляет это по списку. Имена действуют только внутри этой организации.")}</p>
  </section>
  <section className="panel membership-audit"><div className="panel-title"><h2>{t("История доступа")}</h2>{auditPrincipal&&<button className="button button-small button-secondary" onClick={()=>selectAudit(undefined)}>{t("Вся организация")}</button>}</div>{auditPrincipal&&<p className="digest">{t("Участник: ")}{members.find(v=>v.principal_id===auditPrincipal)?.display_name??auditPrincipal}</p>}{audit.length?<ol>{audit.map(entry=><li key={entry.id}><strong>{adminLabel(actions,entry.action)??entry.action}</strong><p>{entry.reason}</p><p className="muted">{dateTime(entry.created_at)} {t(" · Кто: ")}{members.find(v=>v.principal_id===entry.actor_id)?.display_name??entry.actor_id} {t(" · Участник: ")}{members.find(v=>v.principal_id===entry.target_principal_id)?.display_name??entry.target_principal_id}</p><details><summary>{t("Изменения")}</summary>{entry.before&&<p>{t("До: ")}{entry.before.display_name} · {adminLabel(membershipRoles,entry.before.role)} · {entry.before.active?t("включён"):t("отключён")} · v{entry.before.version}</p>}<p>{t("После: ")}{entry.after.display_name} · {adminLabel(membershipRoles,entry.after.role)} · {entry.after.active?t("включён"):t("отключён")} · v{entry.after.version}</p></details></li>)}</ol>:<p className="muted">{t("В выбранной истории пока нет записей.")}</p>}{auditCursor&&<button className="button button-secondary" disabled={busy} onClick={()=>void moreAudit()}>{t("Загрузить ещё историю")}</button>}</section>
  {dialog&&<Modal title={dialog.kind==='create'?(dialog.issuer?t("Добавить участника"):t("Добавить локального участника")):dialog.kind==='update'?t("Изменить доступ участника"):t("Отозвать прежние входы")} description={dialog.kind==='create'?(dialog.issuer?t("Укажите имя, роль и способ входа нового участника."):t("Будет создана новая локальная учётная запись без привязки по email. Это не отправка приглашения.")):dialog.kind==='revoke'?t("Прежние ключи и сессии перестанут давать доступ только к этой организации. Роль и членство останутся прежними."):t("Изменения применятся к этой организации после подтверждения сервера.")} busy={busy} onClose={()=>{if(!busy)setDialog(null)}}><form className="modal-form" onSubmit={submit}><ErrorNotice error={modalError}/>{changed&&<p className="notice notice-warning">{t("Карточка изменилась. Ваш текст остаётся в этом окне. Закройте его и откройте актуальную карточку для нового решения.")}</p>}
   {dialog.kind!=='revoke'&&<><label className="field"><span>{t("Имя в организации")}</span><input aria-label={t("Имя в организации")} value={name} onChange={e=>setName(e.target.value)} required autoComplete="off"/><small>{t("До 120 байт UTF-8. Имя не связывает существующие учётные записи.")}</small></label><label className="field"><span>{t("Роль участника")}</span><select aria-label={t("Роль участника")} value={selectedRole} onChange={e=>setRole(e.target.value as MembershipRole)}>{allowedRoles.map(role=><option key={role} value={role}>{adminLabel(membershipRoles,role)}</option>)}</select></label></>}
   {dialog.kind==='update'&&<><label className="check-row"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/><span>{t("Разрешить доступ в эту организацию")}</span></label><p className="notice notice-info">{t("Смена роли сохраняет вход с новыми правами. Отключение и повторное включение потребуют нового входа и не восстановят прежние разрешения задач. Уже допущенные к отправке или отправленные действия не отменяются; неизвестные расходы сохраняются.")}</p></>}
   {dialog.kind==='revoke'&&<p className="notice notice-warning">{t("Независимые разрешения автоматизации задач продолжат действовать. Чтобы остановить такую работу, отключите участника или отзовите конкретное разрешение задачи. Доступ этого человека в другие организации не меняется.")}</p>}
   {dialog.kind==='create'&&dialog.issuer&&<>
    <label className="field"><span>{t("Способ входа")}</span><select value={signIn} onChange={e=>setSignIn(e.target.value)}><option value="corporate">{t("Корпоративная учётная запись")}</option><option value="later">{t("Настроить вход позже")}</option></select></label>
    {signIn==='corporate'&&<label className="field">
     <span>{t("Идентификатор корпоративной учётной записи")}</span>
     <input value={subject} onChange={e=>setSubject(e.target.value)} autoComplete="off" spellCheck={false} required/>
     <small>{t("Возьмите постоянный идентификатор пользователя у администратора входа. В стандартной настройке Keycloak это ID в карточке пользователя.")}</small>
     <small className="digest">{dialog.issuer}</small>
    </label>}
   </>}
   {dialog.kind==='create'&&(!dialog.issuer||signIn==='later')&&<p className="notice notice-info">{t("После создания администратор сервера отдельно настраивает вход. Пароль, токен и внешняя учётная запись здесь не создаются и не показываются.")}</p>}
   <label className="field"><span>{t("Причина изменения доступа")}</span><textarea aria-label={t("Причина изменения доступа")} value={reason} onChange={e=>setReason(e.target.value)} rows={3} required/></label>{unchanged&&<p className="muted">{t("Измените имя, роль или состояние, чтобы сохранить новую запись.")}</p>}{submitted&&Boolean(modalError)&&<p className="notice notice-warning">{t("Автоматического повтора нет. Закройте окно и проверьте карточку и историю перед новым действием.")}</p>}
   <div className="modal-footer"><button type="button" className="button button-secondary" disabled={busy} onClick={()=>setDialog(null)}>{t("Отмена")}</button><button className={`button ${dialog.kind==='revoke'?'button-danger':'button-primary'}`} disabled={busy||submitted||Boolean(changed)||Boolean(unchanged)||!reason.trim()}>{dialog.kind==='create'?t("Добавить участника"):dialog.kind==='revoke'?t("Подтвердить отзыв входов"):t("Сохранить доступ")}</button></div>
  </form></Modal>}
 </>
}
