'use client'

import { FormEvent, ReactNode, useMemo, useState, useTransition } from 'react';
import { useRouter } from 'next/navigation';
import Image from 'next/image';
import { createDocument, type DocumentBodyBlock, type DocumentTable } from './actions';

type Screen =
  | 'inicio'
  | 'documentos'
  | 'subir'
  | 'crear'
  | 'detalle'
  | 'aprobaciones'
  | 'por-firmar'
  | 'actividad'
  | 'administracion'
  | 'busqueda'
  | 'compartidos'
  | 'papelera';

type Role = 'Administrador' | 'Usuario';

type IconName =
  | 'home'
  | 'file'
  | 'check'
  | 'users'
  | 'share'
  | 'star'
  | 'trash'
  | 'search'
  | 'bell'
  | 'plus'
  | 'folder'
  | 'upload'
  | 'chevron'
  | 'more'
  | 'filter'
  | 'sort'
  | 'grid'
  | 'list'
  | 'download'
  | 'clock'
  | 'shield'
  | 'tag'
  | 'calendar'
  | 'message'
  | 'close'
  | 'menu'
  | 'settings'
  | 'arrow'
  | 'lock'
  | 'warning'
  | 'refresh';

const iconPaths: Record<IconName, ReactNode> = {
  home: <><path d="m3 10 9-7 9 7"/><path d="M5 9v11h14V9"/><path d="M9 20v-6h6v6"/></>,
  file: <><path d="M6 2h8l4 4v16H6z"/><path d="M14 2v5h5"/></>,
  check: <><path d="M20 11a8 8 0 1 1-4-6.5"/><path d="m9 11 2 2 7-7"/></>,
  users: <><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/></>,
  share: <><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 10.5 6.8-4M8.6 13.5l6.8 4"/></>,
  star: <path d="m12 2.5 3 6 6.5.9-4.7 4.6 1.1 6.5-5.9-3.1-5.9 3.1 1.1-6.5-4.7-4.6L9 8.5z"/>,
  trash: <><path d="M3 6h18M8 6V3h8v3M19 6l-1 16H6L5 6M10 11v6M14 11v6"/></>,
  search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
  bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/></>,
  plus: <path d="M12 5v14M5 12h14"/>,
  folder: <path d="M3 6h7l2 2h9v11H3z"/>,
  upload: <><path d="M12 16V4m0 0L7 9m5-5 5 5"/><path d="M4 15v5h16v-5"/></>,
  chevron: <path d="m9 18 6-6-6-6"/>,
  more: <><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></>,
  filter: <path d="M3 5h18l-7 8v6l-4 2v-8z"/>,
  sort: <><path d="M3 6h14M3 12h10M3 18h6"/><path d="m18 15 3 3 3-3M21 18V8"/></>,
  grid: <><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></>,
  list: <><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3" cy="6" r="1"/><circle cx="3" cy="12" r="1"/><circle cx="3" cy="18" r="1"/></>,
  download: <><path d="M12 3v12m0 0 5-5m-5 5-5-5"/><path d="M4 20h16"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  shield: <><path d="M12 2 4 5v6c0 5 3.4 9.2 8 11 4.6-1.8 8-6 8-11V5z"/><path d="m9 12 2 2 4-4"/></>,
  tag: <><path d="M20 13 13 20 4 11V4h7z"/><circle cx="8.5" cy="8.5" r="1"/></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4M17 3v4M3 10h18"/></>,
  message: <path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  menu: <path d="M4 6h16M4 12h16M4 18h16"/>,
  settings: <><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 0 0 9 4.6 1.7 1.7 0 0 0 10 3v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z"/></>,
  arrow: <path d="m19 12-6-6m6 6-6 6M5 12h14"/>,
  lock: <><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></>,
  warning: <><path d="M12 3 2 21h20z"/><path d="M12 9v5M12 18h.01"/></>,
  refresh: <><path d="M20 7h-6V1"/><path d="M20 7a9 9 0 1 0 1 8"/></>,
};

function Icon({ name, size = 18, className = '' }: { name: IconName; size?: number; className?: string }) {
  return <svg aria-hidden="true" className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{iconPaths[name]}</svg>;
}

const documents = [
  { name: 'Contrato proveedor Q3.pdf', type: 'PDF', status: 'En revisión', owner: 'Lucía Navarro', date: '12/06/2026', size: '2,4 MB', color: 'red' },
  { name: 'Política de seguridad v2.docx', type: 'DOCX', status: 'Firmado', owner: 'Carlos Méndez', date: '11/06/2026', size: '846 KB', color: 'blue' },
  { name: 'Presupuesto 2026.xlsx', type: 'XLSX', status: 'Aprobado', owner: 'Marina Torres', date: '10/06/2026', size: '1,2 MB', color: 'green' },
  { name: 'Acta de reunión.docx', type: 'DOCX', status: 'Borrador', owner: 'Diego Santos', date: '09/06/2026', size: '384 KB', color: 'blue' },
  { name: 'Plan de operaciones.pdf', type: 'PDF', status: 'Rechazado', owner: 'Elena Ruiz', date: '07/06/2026', size: '3,8 MB', color: 'red' },
  { name: 'Organigrama general.png', type: 'PNG', status: 'Aprobado', owner: 'Sofía Herrera', date: '05/06/2026', size: '920 KB', color: 'purple' },
];

function FileMark({ type, color = 'blue', large = false }: { type: string; color?: string; large?: boolean }) {
  return <div className={`file-mark ${color} ${large ? 'large' : ''}`}><Icon name="file" size={large ? 28 : 20}/><span>{type}</span></div>;
}

function Status({ children }: { children: string }) {
  const cls = children === 'Firmado' ? 'signed' : children === 'Por firmar' ? 'to-sign' : children === 'Aprobado' || children === 'Vigente' ? 'approved' : children === 'En revisión' ? 'review' : children === 'Cambios solicitados' ? 'changes' : children === 'Rechazado' ? 'rejected' : children === 'Vencido' ? 'expired' : 'draft';
  return <span className={`status ${cls}`}>{children === 'Firmado' ? <Icon name="lock" size={10}/> : <i />}{children}</span>;
}

function Avatar({ initials, tone = 'blue' }: { initials: string; tone?: string }) {
  return <span className={`avatar ${tone}`}>{initials}</span>;
}

function Button({ children, variant = 'primary', icon, onClick, type = 'button', disabled = false }: { children: ReactNode; variant?: 'primary'|'secondary'|'ghost'|'danger'; icon?: IconName; onClick?: () => void; type?: 'button'|'submit'; disabled?: boolean }) {
  return <button className={`button ${variant}`} onClick={onClick} type={type} disabled={disabled}>{icon && <Icon name={icon} size={17}/>}<span>{children}</span></button>;
}

const roleProfiles: Record<Role, { name: string; initials: string; description: string; capabilities: string[]; tone: string }> = {
  Administrador: { name: 'Ana Morales', initials: 'AM', description: 'Gestiona toda la plataforma, las personas y los permisos.', capabilities: ['Gestionar usuarios', 'Configurar permisos', 'Editar y aprobar'], tone: 'violet' },
  Usuario: { name: 'Lucía Navarro', initials: 'LN', description: 'Consulta, crea, comparte y organiza documentos de su área.', capabilities: ['Consultar documentos', 'Subir contenido', 'Compartir con el equipo'], tone: 'blue' },
};

function Header({ openUpload, onSearch, role, setRole, canSign }: { openUpload: () => void; onSearch: (query: string) => void; role: Role; setRole: (role: Role) => void; canSign: boolean }) {
  const [query, setQuery] = useState('');
  const [roleMenu, setRoleMenu] = useState(false);
  const profile = roleProfiles[role];
  const submit = (e: FormEvent) => { e.preventDefault(); onSearch(query.trim() || 'documentos'); };
  return <header className="topbar">
    <form className="global-search" onSubmit={submit}>
      <Icon name="search" size={18}/>
      <input aria-label="Buscar en todos los documentos" value={query} onChange={e => setQuery(e.target.value)} placeholder="Buscar documentos, personas o etiquetas..."/>
      <kbd>⌘ K</kbd>
    </form>
    <div className="header-actions">
      <button className="icon-button notification" title="Notificaciones" aria-label="Notificaciones"><Icon name="bell"/><i /></button>
      <Button icon="upload" onClick={openUpload}>Subir documento</Button>
      <div className="profile-switcher">
        <button className="user-menu" onClick={() => setRoleMenu(!roleMenu)} title="Cambiar perfil activo" aria-expanded={roleMenu}><Avatar initials={profile.initials} tone={profile.tone}/><span><strong>{profile.name}</strong><small>{role}</small></span><Icon name="chevron" size={14}/></button>
        {roleMenu && <div className="role-menu">
          <div className="role-menu-head"><span>CAMBIAR PERFIL</span><strong>Vista según el rol</strong><p>Selecciona un perfil para comprobar sus accesos y responsabilidades.</p></div>
          {(Object.keys(roleProfiles) as Role[]).map(item => {
            const p = roleProfiles[item];
            return <button key={item} className={role === item ? 'active' : ''} onClick={() => { setRole(item); setRoleMenu(false); }}>
              <Avatar initials={p.initials} tone={p.tone}/><span><span><strong>{item}</strong>{role === item && <i>Activo</i>}{item === 'Administrador' && canSign && <em>Firmante autorizado</em>}</span><small>{p.description}</small></span><Icon name={role === item ? 'check' : 'chevron'} size={15}/>
            </button>;
          })}
          <div className="role-menu-note"><Icon name="shield" size={16}/><span><strong>Los permisos cambian con el perfil</strong><small>La navegación y las acciones se actualizan automáticamente.</small></span></div>
        </div>}
      </div>
    </div>
  </header>;
}

const nav = [
  ['inicio', 'home', 'Inicio'],
  ['documentos', 'file', 'Documentos'],
  ['subir', 'upload', 'Subir documento'],
  ['crear', 'plus', 'Crear archivo'],
  ['aprobaciones', 'check', 'Aprobaciones'],
  ['por-firmar', 'shield', 'Por firmar'],
  ['compartidos', 'share', 'Compartidos conmigo'],
  ['papelera', 'trash', 'Papelera'],
  ['actividad', 'clock', 'Registro de actividad'],
  ['administracion', 'users', 'Administración'],
] as [Screen, IconName, string][];

function Sidebar({ screen, setScreen, collapsed, setCollapsed, role, canSign, canApprove }: { screen: Screen; setScreen: (s: Screen) => void; collapsed: boolean; setCollapsed: (v: boolean) => void; role: Role; canSign: boolean; canApprove: boolean }) {
  const canAccess = (id: Screen) => {
    if (id === 'administracion') return role === 'Administrador';
    if (id === 'actividad') return role === 'Administrador';
    if (id === 'aprobaciones') return canApprove;
    if (id === 'por-firmar') return canSign;
    return true;
  };
  return <aside className={`sidebar ${collapsed ? 'collapsed' : ''}`}>
    <div className="brand"><div className="brand-mark"><span/><span/><span/></div>{!collapsed && <span>Archivo</span>}<button onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? 'Expandir barra lateral' : 'Contraer barra lateral'} title={collapsed ? 'Expandir barra lateral' : 'Contraer barra lateral'}><Icon name="menu" size={18}/></button></div>
    <nav>
      {nav.filter(([id]) => (role === 'Administrador' || (id !== 'actividad' && id !== 'administracion')) && (id !== 'por-firmar' || canSign) && (id !== 'aprobaciones' || canApprove)).map(([id, icon, label]) => <button key={id} disabled={!canAccess(id)} className={`${(screen === id || (screen === 'detalle' && id === 'documentos') || (screen === 'busqueda' && id === 'documentos')) ? 'active' : ''} ${!canAccess(id) ? 'locked' : ''}`} onClick={() => canAccess(id) && setScreen(id)} title={!canAccess(id) ? `Sin acceso para el perfil ${role}` : collapsed ? label : undefined}>
        <Icon name={icon}/>{!collapsed && <span>{label}</span>}{!collapsed && id === 'aprobaciones' && canAccess(id) && <b>4</b>}{!collapsed && id === 'por-firmar' && <b>3</b>}{!collapsed && !canAccess(id) && <Icon name="lock" size={13}/>}
      </button>)}
    </nav>
    <div className="storage">
      <button title="Configuración"><Icon name="settings"/>{!collapsed && <span>Configuración</span>}</button>
    </div>
  </aside>;
}

function PageTitle({ eyebrow, title, description, action }: { eyebrow?: string; title: string; description?: string; action?: ReactNode }) {
  return <div className="page-title">{eyebrow && <div className="eyebrow">{eyebrow}</div>}<div className="title-row"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>{action}</div></div>;
}

function Dashboard({ navigate, openUpload, role, canSign }: { navigate: (s: Screen) => void; openUpload: () => void; role: Role; canSign: boolean }) {
  const profile = roleProfiles[role];
  return <div className="page dashboard">
    <PageTitle eyebrow="Miércoles, 17 de junio" title={`Buenos días, ${profile.name.split(' ')[0]}`} description="Aquí tienes un resumen de la actividad documental de tu organización." />
    <section className={`role-context role-${role.toLowerCase()}`}>
      <div className="role-context-icon"><Icon name={role === 'Administrador' ? 'shield' : 'file'}/></div>
      <div><span>PERFIL ACTIVO</span><h2>{role}</h2><p>{profile.description}</p></div>
      <div className="capability-list">{profile.capabilities.map(item => <span key={item}><Icon name="check" size={13}/>{item}</span>)}{canSign && <span className="signing-capability"><Icon name="shield" size={13}/>Firmante autorizado</span>}</div>
    </section>
    <section className="hero-search">
      <div><span>ENCUENTRA LO QUE NECESITAS</span><h2>Todo el conocimiento de tu equipo, en un solo lugar.</h2></div>
      <button onClick={() => navigate('busqueda')}><Icon name="search" size={20}/><span>Buscar por nombre, contenido, autor...</span><b>Buscar</b></button>
    </section>
    <div className="metrics">
      <Metric icon="file" label="Total de documentos" value="2.486" detail="+124 este mes" tone="blue"/>
      <Metric icon="clock" label="Pendientes de aprobación" value="18" detail="4 requieren tu atención" tone="amber"/>
      <Metric icon="shield" label="Pendientes de firma" value="3" detail={canSign ? 'Listos para firmar' : 'En proceso de firma'} tone="green"/>
      <Metric icon="calendar" label="Próximos a vencer" value="7" detail="En los próximos 30 días" tone="red"/>
    </div>
    <div className="dashboard-grid">
      <section className="panel recent-panel">
        <PanelHead title="Documentos recientes" action={<button onClick={() => navigate('documentos')}>Ver todos <Icon name="arrow" size={15}/></button>}/>
        <div className="recent-list">
          {documents.slice(0,4).map((d, i) => <button className="recent-row" key={d.name} onClick={() => navigate('detalle')}>
            <FileMark type={d.type} color={d.color}/><div className="doc-main"><strong>{d.name}</strong><small>{i === 0 ? 'Editado hace 24 min' : `Editado el ${d.date}`}</small></div>
            <div className="owner"><Avatar initials={['LN','CM','MT','DS'][i]} tone={['violet','blue','green','amber'][i]}/><span>{d.owner}</span></div><Status>{d.status}</Status><Icon name="more" size={18}/>
          </button>)}
        </div>
      </section>
      <div className="right-stack">
        <section className="panel quick-panel">
          <PanelHead title="Acciones rápidas"/>
          <div className="quick-actions"><button onClick={openUpload}><span><Icon name="upload"/></span><b>Subir documento</b><small>Añade archivos y metadatos</small></button><button onClick={() => navigate('documentos')}><span><Icon name="folder"/></span><b>Crear carpeta</b><small>Organiza tus documentos</small></button></div>
        </section>
        <section className="panel pending-panel">
          <PanelHead title={canSign ? 'Pendientes de firma' : role === 'Administrador' ? 'Pendientes de aprobación' : 'Actividad relevante'} action={<button onClick={() => navigate(canSign ? 'por-firmar' : role === 'Administrador' ? 'aprobaciones' : 'documentos')}>Ver todos <Icon name="arrow" size={15}/></button>}/>
          <button onClick={() => navigate(canSign ? 'por-firmar' : role === 'Administrador' ? 'aprobaciones' : 'detalle')}><FileMark type="PDF" color="red"/><span><strong>Contrato proveedor Q3.pdf</strong><small>{canSign ? 'Aprobado por Carlos Méndez · hace 18 min' : 'Actualizado por Carlos Méndez · hace 2 h'}</small></span><Icon name="chevron" size={16}/></button>
          <button onClick={() => navigate(canSign ? 'por-firmar' : role === 'Administrador' ? 'aprobaciones' : 'detalle')}><FileMark type="DOCX"/><span><strong>Manual de marca 2026.docx</strong><small>{canSign ? 'Aprobado por Elena Ruiz · ayer' : 'Compartido por Javier Campos · ayer'}</small></span><Icon name="chevron" size={16}/></button>
        </section>
      </div>
    </div>
  </div>;
}

function Metric({ icon, label, value, detail, tone }: { icon: IconName; label: string; value: string; detail: string; tone: string }) {
  return <div className="metric panel"><div className={`metric-icon ${tone}`}><Icon name={icon}/></div><div><span>{label}</span><strong>{value}</strong><small className={tone}>{detail}</small></div></div>;
}

function PanelHead({ title, action }: { title: string; action?: ReactNode }) {
  return <div className="panel-head"><h3>{title}</h3>{action}</div>;
}

function Breadcrumbs({ items }: { items: string[] }) {
  return <div className="breadcrumbs">{items.map((x,i) => <span key={x}>{i > 0 && <Icon name="chevron" size={13}/>}<button>{x}</button></span>)}</div>;
}

function Documents({ navigate }: { navigate: (s: Screen) => void }) {
  const [grid, setGrid] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const toggle = (name: string) => setSelected(s => s.includes(name) ? s.filter(x => x !== name) : [...s, name]);
  return <div className="page document-page">
    <PageTitle title="Documentos" description="Explora, organiza y gestiona todos los archivos de la organización." action={<Button variant="secondary" icon="folder">Nueva carpeta</Button>}/>
    <Breadcrumbs items={['Todos los documentos','Operaciones']}/>
    <div className="explorer-layout">
      <aside className="folder-tree panel">
        <div className="tree-head"><span>CARPETAS</span><button title="Añadir carpeta"><Icon name="plus" size={17}/></button></div>
        <Tree name="Todos los documentos" count="2486" open active/>
        <div className="tree-children"><Tree name="Legal" count="126"/><Tree name="Finanzas" count="438"/><Tree name="RR. HH." count="285"/><Tree name="Operaciones" count="512" open/><div className="tree-grandchildren"><Tree name="Proveedores" count="64"/><Tree name="Procesos" count="91"/></div><Tree name="Proyectos" count="374"/></div>
      </aside>
      <section className="file-area panel">
        {selected.length > 0 ? <div className="bulkbar"><strong>{selected.length} seleccionado{selected.length > 1 ? 's' : ''}</strong><span/><Button variant="ghost" icon="download">Descargar</Button><Button variant="ghost" icon="folder">Mover</Button><Button variant="ghost" icon="share">Compartir</Button><Button variant="ghost" icon="trash">Eliminar</Button><button onClick={() => setSelected([])} aria-label="Cancelar selección"><Icon name="close"/></button></div> :
        <div className="file-toolbar"><div className="mini-search"><Icon name="search" size={16}/><input placeholder="Buscar en Operaciones"/></div><Button variant="secondary" icon="filter">Filtros <b className="filter-count">2</b></Button><Button variant="secondary" icon="sort">Última modificación</Button><div className="view-toggle"><button className={!grid ? 'active':''} onClick={() => setGrid(false)} title="Vista de lista"><Icon name="list" size={17}/></button><button className={grid ? 'active':''} onClick={() => setGrid(true)} title="Vista de cuadrícula"><Icon name="grid" size={17}/></button></div></div>}
        <div className="active-filters"><span>Estado: Todos <button>×</button></span><span>Tipo: Documentos <button>×</button></span><button>Limpiar filtros</button></div>
        {!grid ? <div className="doc-table">
          <div className="table-row table-head"><input type="checkbox" aria-label="Seleccionar todos"/><span>Nombre</span><span>Tipo</span><span>Estado</span><span>Propietario</span><span>Última modificación</span><span>Tamaño</span><i/></div>
          {documents.map((d,i) => <div className={`table-row ${selected.includes(d.name) ? 'selected':''}`} key={d.name}>
            <input type="checkbox" checked={selected.includes(d.name)} onChange={() => toggle(d.name)} aria-label={`Seleccionar ${d.name}`}/>
            <button className="table-name" onClick={() => navigate('detalle')}><FileMark type={d.type} color={d.color}/><span><strong>{d.name}{d.status === 'Firmado' && <Icon name="lock" size={12} className="signed-lock"/>}</strong>{i === 0 && <small><Icon name="message" size={12}/> 3 comentarios</small>}</span></button>
            <span>{d.type}</span><Status>{d.status}</Status><span className="table-owner"><Avatar initials={d.owner.split(' ').map(x=>x[0]).join('')} tone={i%2?'blue':'violet'}/>{d.owner}</span><span>{d.date}</span><span>{d.size}</span><button title="Más acciones"><Icon name="more"/></button>
          </div>)}
        </div> : <div className="doc-grid">{documents.map(d => <button key={d.name} onClick={() => navigate('detalle')}><div className="grid-preview"><FileMark type={d.type} color={d.color} large/>{d.status === 'Firmado' && <span className="grid-signed-lock" title="Los documentos firmados no se pueden modificar"><Icon name="lock" size={13}/></span>}<Icon name="more"/></div><strong>{d.name}</strong><div><Status>{d.status}</Status><small>{d.size}</small></div></button>)}</div>}
        <div className="pagination"><span>Mostrando 1–6 de 512 documentos</span><div><button disabled>Anterior</button><button className="active">1</button><button>2</button><button>3</button><button>Siguiente</button></div></div>
      </section>
    </div>
  </div>;
}

function Tree({ name, count, open, active }: { name: string; count: string; open?: boolean; active?: boolean }) {
  return <button className={`tree-item ${active ? 'active':''}`}><Icon name="chevron" size={13} className={open ? 'rotated':''}/><Icon name="folder" size={17}/><span>{name}</span><small>{count}</small></button>;
}

function DocumentDetail({ navigate, approved, signed, canSign, regularUser, openSigning, restartFlow }: { navigate: (s: Screen) => void; approved: boolean; signed: boolean; canSign: boolean; regularUser: boolean; openSigning: () => void; restartFlow: () => void }) {
  const [tab, setTab] = useState(signed ? 'Firmas' : 'Información');
  const currentStatus = signed ? 'Firmado' : approved ? 'Por firmar' : 'En revisión';
  return <div className="detail-page">
    <div className="detail-header">
      <button onClick={() => navigate('documentos')}><Icon name="arrow" className="back-icon"/>Volver a documentos</button>
      <div className="detail-doc-title"><FileMark type="PDF" color="red"/><div><h1>Contrato proveedor Q3.pdf {signed && <Icon name="lock" size={14}/>}</h1><span>Versión 3 · {signed ? 'Firmado el 17/06/2026 a las 10:18' : 'Modificado hace 24 minutos'}</span></div><Status>{currentStatus}</Status></div>
      <div className="detail-actions"><Button variant="secondary" icon="download">Descargar</Button><Button variant="secondary" icon="share">Compartir</Button>{regularUser && <Button variant="secondary" icon="refresh">Solicitar cambio de flujo</Button>}{approved && !signed && canSign && <Button icon="shield" onClick={openSigning}>Firmar documento</Button>}{approved && !signed && !canSign && <button className="button secondary disabled-sign" disabled title="No tienes permiso para firmar documentos"><Icon name="lock" size={16}/>Firmar documento</button>}{signed && <Button variant="secondary" icon="plus" onClick={restartFlow}>Crear nueva versión</Button>}<button className="icon-button" title={signed ? 'Los documentos firmados no se pueden modificar' : 'Más acciones'}><Icon name={signed ? 'lock' : 'more'}/></button></div>
    </div>
    <div className="detail-content">
      <section className="preview-panel">
        <div className="preview-toolbar"><span>Página 1 de 8</span><div><button title="Alejar">−</button><span>90%</span><button title="Acercar">+</button></div><button title="Abrir a pantalla completa"><Icon name="grid" size={16}/></button></div>
        <div className="paper">
          <div className="paper-brand"><div className="brand-mark small"><span/><span/><span/></div><b>NEXORA</b></div>
          <div className="paper-meta">CONTRATO N.º NX-2026-084</div>
          <h2>Contrato de prestación<br/>de servicios profesionales</h2>
          <p className="paper-lead">Entre Nexora Servicios S.L. y Soluciones Ibéricas, S.A.</p>
          <hr/>
          <p>En Madrid, a 12 de junio de 2026</p>
          <h4>REUNIDOS</h4>
          <p>De una parte, <strong>Nexora Servicios S.L.</strong>, con domicilio social en Madrid, representada en este acto por Dña. Lucía Navarro.</p>
          <p>Y de otra parte, <strong>Soluciones Ibéricas, S.A.</strong>, representada por D. Alberto Sanz, en calidad de Director General.</p>
          <h4>ACUERDAN</h4>
          <p>Formalizar el presente contrato de prestación de servicios, que se regirá por las siguientes cláusulas y condiciones.</p>
        </div>
      </section>
      <aside className="inspector">
        <WorkflowTracker current={signed ? 4 : approved ? 3 : 1}/>
        <div className="tabs">{['Información','Versiones','Actividad','Permisos','Firmas'].map(x => <button key={x} className={tab===x?'active':''} onClick={() => setTab(x)}>{x}{x==='Actividad'&&<i>3</i>}{x==='Firmas'&&signed&&<i>1</i>}</button>)}</div>
        {tab === 'Información' && <InfoTab signed={signed}/>}
        {tab === 'Versiones' && <VersionsTab signed={signed}/>}
        {tab === 'Actividad' && <ActivityTab/>}
        {tab === 'Permisos' && <PermissionsTab/>}
        {tab === 'Firmas' && <SignaturesTab signed={signed} canSign={canSign} approved={approved} openSigning={openSigning}/>}
      </aside>
    </div>
  </div>;
}

function WorkflowTracker({ current }: { current: number }) {
  const steps = ['Subido','En revisión','Aprobado','Por firmar','Firmado'];
  return <div className="workflow-tracker"><div className="tracker-label"><span>ESTADO DEL FLUJO</span><strong>{steps[current]}</strong></div><div className="tracker-steps">{steps.map((step,index)=><div className={`${index < current?'done':''} ${index===current?'current':''}`} key={step}><i>{index < current ? <Icon name="check" size={9}/> : index+1}</i><span>{step}</span></div>)}</div></div>;
}

function SignaturesTab({ signed, canSign, approved, openSigning }: { signed: boolean; canSign: boolean; approved: boolean; openSigning: () => void }) {
  if (!signed) return <div className="tab-body signature-empty"><span><Icon name="shield" size={26}/></span><h3>Este documento aún no tiene firmas</h3><p>Las firmas electrónicas aparecerán aquí junto con sus datos de validez.</p>{approved && canSign && <Button icon="shield" onClick={openSigning}>Firmar documento</Button>}{approved && !canSign && <small><Icon name="lock" size={13}/> No tienes permiso para firmar documentos</small>}</div>;
  return <div className="tab-body signatures-tab">
    <div className="signature-valid"><Icon name="check"/><div><strong>Documento firmado y bloqueado</strong><small>El contenido ya no puede modificarse.</small></div></div>
    <div className="section-label"><h3>Firmas registradas</h3><span>1 firma</span></div>
    <div className="signature-card"><div className="signature-card-head"><Avatar initials="AM" tone="violet"/><div><strong>Ana Morales</strong><small>ana.morales@nexora.es</small></div><Status>Firmado</Status></div><Info label="Tipo de firma" value="Firma electrónica simple (FES)"/><Info label="Fecha y hora" value="17/06/2026 · 10:18"/><Info label="Dirección IP" value="192.168.1.10"/><Info label="Validez" value="Válida"/><Button variant="secondary" icon="download">Descargar comprobante</Button></div>
  </div>;
}

function InfoTab({ signed }: { signed: boolean }) {
  return <div className="tab-body"><div className="info-section"><div className="section-label"><h3>Detalles</h3><button disabled={signed} title={signed?'Los documentos firmados no se pueden modificar':'Editar información'}>Editar</button></div><Info label="Título" value="Contrato proveedor Q3"/><Info label="Categoría" value="Contratos"/><Info label="Propietaria" value="Lucía Navarro" avatar/><Info label="Creado" value="02/06/2026 a las 10:32"/><Info label="Última modificación" value="17/06/2026 a las 09:46"/><Info label="Vencimiento" value="30/09/2026" warning/></div><div className="info-section"><h3>Etiquetas</h3><div className="tags"><span>Proveedor</span><span>Q3 2026</span><span>Legal</span><button disabled={signed} title={signed?'Los documentos firmados no se pueden modificar':'Añadir etiqueta'}>+ Añadir</button></div></div><div className="info-section"><h3>Confidencialidad</h3><div className="confidential"><Icon name="lock"/><span><strong>Confidencial</strong><small>Solo usuarios autorizados</small></span></div></div></div>;
}

function Info({ label, value, avatar, warning }: { label:string; value:string; avatar?:boolean; warning?:boolean }) {
  return <div className="info-row"><span>{label}</span><div className={warning?'warning-text':''}>{avatar&&<Avatar initials="LN" tone="violet"/>}{value}{warning&&<Icon name="warning" size={14}/>}</div></div>;
}

function VersionsTab({ signed }: { signed: boolean }) {
  return <div className="tab-body versions"><div className="section-label"><h3>Historial de versiones</h3>{!signed && <Button variant="secondary" icon="upload">Nueva versión</Button>}</div>{[
    ['v3','Versión actual','Lucía Navarro','Hoy, 09:46','Actualización de condiciones'],
    ['v2','','Carlos Méndez','12/06/2026, 16:20','Revisión del área legal'],
    ['v1','','Lucía Navarro','02/06/2026, 10:32','Versión inicial'],
  ].map((v,i)=><div className="version" key={v[0]}><div className="version-dot"/><div><div><strong>{v[0]}</strong>{v[1]&&<span>{v[1]}</span>}{signed && i === 0 && <span className="locked-version"><Icon name="lock" size={9}/> Firmada</span>}<button title="Descargar versión"><Icon name="download" size={16}/></button></div><p>{v[4]}</p><small>{v[2]} · {v[3]}</small></div></div>)}</div>;
}

function ActivityTab() {
  return <div className="tab-body"><div className="comment-box"><textarea placeholder="Escribe un comentario..."/><div><span>Usa @ para mencionar</span><Button>Comentar</Button></div></div><h3 className="activity-title">Actividad reciente</h3>{[
    ['CM','Carlos Méndez','ha solicitado un cambio','“Revisar la cláusula de renovación automática antes de aprobar.”','Hace 18 min'],
    ['LN','Lucía Navarro','subió una nueva versión','Versión 3 · Actualización de condiciones','Hace 24 min'],
    ['EH','Elena Herrera','añadió un comentario','“Los importes coinciden con el presupuesto aprobado.”','Ayer, 17:32'],
  ].map((a,i)=><div className="activity" key={a[4]}><Avatar initials={a[0]} tone={i===0?'blue':i===1?'violet':'green'}/><div><p><strong>{a[1]}</strong> {a[2]}</p><blockquote>{a[3]}</blockquote><small>{a[4]}</small></div></div>)}</div>;
}

function PermissionsTab() {
  return <div className="tab-body"><div className="section-label"><h3>Personas con acceso</h3><Button variant="secondary" icon="plus">Añadir</Button></div>{[['LN','Lucía Navarro','Propietaria'],['CM','Carlos Méndez','Puede editar'],['EH','Elena Herrera','Puede comentar']].map((p,i)=><div className="permission" key={p[1]}><Avatar initials={p[0]} tone={i?'blue':'violet'}/><span><strong>{p[1]}</strong><small>{i===0?'Operaciones':'Área Legal'}</small></span><button>{p[2]} <Icon name="chevron" size={12}/></button></div>)}<div className="link-access"><Icon name="lock"/><div><strong>Acceso restringido</strong><small>Solo las personas añadidas pueden acceder</small></div></div></div>;
}

function Approvals({ navigate, onApprove }: { navigate: (s: Screen) => void; onApprove: () => void }) {
  const [selected, setSelected] = useState(0);
  const [decision, setDecision] = useState('');
  const [comment,setComment] = useState('');
  const [commentError,setCommentError] = useState('');
  const requireComment = (nextDecision:string) => {
    if(!comment.trim()) { setCommentError('Añade un comentario para explicar esta decisión.'); return; }
    setCommentError(''); setDecision(nextDecision);
  };
  const items = [
    ['Contrato proveedor Q3.pdf','Lucía Navarro','Hace 2 h','PDF'],
    ['Manual de marca 2026.docx','Javier Campos','Ayer','DOCX'],
    ['Política de teletrabajo.docx','Marta Vidal','15/06/2026','DOCX'],
    ['Propuesta Proyecto Aurora.pdf','Diego Santos','14/06/2026','PDF'],
  ];
  return <div className="page approvals-page">
    <PageTitle title="Aprobaciones" description="Revisa y gestiona los documentos pendientes de tu aprobación."/>
    {decision && <div className={`decision-banner ${decision === 'Rechazado'?'error':''}`}><Icon name={decision === 'Rechazado'?'warning':'check'}/><span><strong>{decision === 'Aprobado'?'Documento aprobado correctamente':decision === 'Rechazado'?'Documento rechazado':'Cambios solicitados'}</strong><small>La persona responsable recibirá una notificación.</small></span><button onClick={()=>setDecision('')}><Icon name="close"/></button></div>}
    <div className="approval-stats"><button className="active"><strong>4</strong><span>Pendientes</span></button><button><strong>12</strong><span>Aprobados este mes</span></button><button><strong>3</strong><span>Cambios solicitados</span></button></div>
    <div className="approval-layout">
      <section className="approval-inbox panel"><div className="approval-filter"><strong>Pendientes</strong><button><Icon name="filter" size={16}/> Filtrar</button></div>{items.map((x,i)=><button key={x[0]} className={selected===i?'active':''} onClick={()=>setSelected(i)}><FileMark type={x[3]} color={x[3]==='PDF'?'red':'blue'}/><span><strong>{x[0]}</strong><small>{x[1]} · {x[2]}</small><Status>En revisión</Status></span><Icon name="chevron" size={16}/></button>)}</section>
      <section className="approval-detail panel">
        <div className="approval-doc-head"><div><FileMark type={items[selected][3]} color={items[selected][3]==='PDF'?'red':'blue'}/><span><h2>{items[selected][0]}</h2><p>Enviado por {items[selected][1]} · {items[selected][2]}</p></span></div><button onClick={()=>navigate('detalle')}>Ver documento completo <Icon name="arrow" size={15}/></button></div>
        <div className="approval-preview"><div className="mini-paper"><span>CONTRATO DE SERVICIOS</span><h3>Acuerdo de prestación profesional</h3><hr/><p>El presente documento establece los términos y condiciones aplicables a la prestación de servicios entre las partes...</p><p>Ambas partes declaran disponer de la capacidad legal necesaria para formalizar este acuerdo.</p><div/></div></div>
        <div className="approval-summary"><div><span>Categoría</span><strong>Contratos y acuerdos</strong></div><div><span>Carpeta</span><strong>Legal / Proveedores</strong></div><div><span>Vencimiento</span><strong>30/09/2026</strong></div></div>
        <div className={`approval-comment ${commentError?'has-error':''}`}><label htmlFor="approval-comment">Comentario para la persona responsable</label><textarea id="approval-comment" value={comment} onChange={e=>{setComment(e.target.value);setCommentError('')}} placeholder="Añade un comentario o explica los cambios necesarios..."/>{commentError&&<small><Icon name="warning" size={12}/>{commentError}</small>}</div>
        <div className="approval-buttons"><Button variant="danger" onClick={()=>requireComment('Rechazado')}>Rechazar</Button><Button variant="secondary" onClick={()=>requireComment('Cambios')}>Solicitar cambios</Button>{decision === 'Aprobado' ? <Button icon="shield" onClick={()=>navigate('por-firmar')}>Continuar a firma</Button> : <Button icon="check" onClick={()=>{setDecision('Aprobado');onApprove()}}>Aprobar documento</Button>}</div>
      </section>
    </div>
  </div>;
}

function SigningQueue({ navigate, openSigning }: { navigate: (s: Screen) => void; openSigning: () => void }) {
  const pending = [
    ['Contrato proveedor Q3.pdf','Lucía Navarro','Aprobado hoy, 09:58','Legal / Proveedores','30/09/2026'],
    ['Acuerdo marco de servicios.pdf','Elena Ruiz','Aprobado ayer, 16:42','Legal / Contratos','31/12/2026'],
    ['Propuesta Proyecto Aurora.pdf','Diego Santos','Aprobado el 15/06/2026','Proyectos / Aurora','15/08/2026'],
  ];
  return <div className="page signing-queue">
    <PageTitle title="Por firmar" description="Documentos aprobados que requieren tu firma electrónica." action={<span className="authorized-badge"><Icon name="shield" size={15}/>Firmante autorizado</span>}/>
    <div className="signing-info"><Icon name="lock"/><div><strong>Firma electrónica simple (FES)</strong><p>Tu identidad se verificará mediante un código antes de registrar cada firma. Los documentos firmados quedarán bloqueados.</p></div></div>
    <section className="panel signing-list">
      <div className="signing-list-head"><div><strong>3 documentos pendientes</strong><span>Ordenados por fecha de aprobación</span></div><Button variant="secondary" icon="filter">Filtrar</Button></div>
      {pending.map((item,index)=><div className="signing-row" key={item[0]}>
        <FileMark type="PDF" color="red"/><div className="signing-document"><strong>{item[0]}</strong><small>Propietaria: {item[1]} · {item[3]}</small></div><div><span>Estado</span><Status>Por firmar</Status></div><div><span>Aprobación</span><strong>{item[2]}</strong></div><div><span>Vencimiento</span><strong>{item[4]}</strong></div><Button variant="secondary" onClick={()=>navigate('detalle')}>Revisar</Button>{index === 0 && <Button icon="shield" onClick={openSigning}>Firmar</Button>}
      </div>)}
    </section>
  </div>;
}

function SigningFlow({ close, onSigned }: { close: () => void; onSigned: () => void }) {
  const [step,setStep] = useState<'verify'|'confirm'|'success'|'error'>('verify');
  const [code,setCode] = useState(['','','','','','']);
  const setDigit = (index:number,value:string) => {
    const next=[...code]; next[index]=value.replace(/\D/g,'').slice(-1); setCode(next);
    if(next[index] && index < 5) (document.getElementById(`codigo-${index+1}`) as HTMLInputElement | null)?.focus();
  };
  const verify = (e:FormEvent) => { e.preventDefault(); code.join('') === '123456' ? setStep('confirm') : setStep('error'); };
  if(step === 'confirm') return <div className="modal-backdrop"><div className="modal confirm-sign">
    <span className="warning-circle"><Icon name="warning" size={27}/></span><h2>¿Estás seguro de que quieres firmar este documento?</h2><p>La firma quedará registrada con la fecha, la hora y tu usuario. El documento se bloqueará y no podrá editarse después.</p><div className="confirm-document"><FileMark type="PDF" color="red"/><strong>Contrato proveedor Q3.pdf</strong></div><div className="confirm-actions"><Button variant="secondary" onClick={()=>setStep('verify')}>Cancelar</Button><Button icon="shield" onClick={()=>{onSigned();setStep('success')}}>Sí, firmar</Button></div>
  </div></div>;
  if(step === 'success') return <div className="modal-backdrop"><div className="modal sign-result success-sign"><span><Icon name="check" size={30}/></span><h2>Documento firmado correctamente</h2><p>La firma se ha registrado y el documento ha quedado bloqueado.</p><div className="signature-receipt"><div><small>Firmante</small><strong>Ana Morales</strong></div><div><small>Tipo</small><strong>Firma electrónica simple (FES)</strong></div><div><small>Fecha y hora</small><strong>17/06/2026 · 10:18</strong></div><div><small>Estado</small><strong className="valid-text"><Icon name="check" size={12}/> Válida</strong></div></div><div className="result-actions"><Button variant="secondary" icon="download">Descargar comprobante</Button><Button onClick={close}>Ver documento firmado</Button></div></div></div>;
  if(step === 'error') return <div className="modal-backdrop"><div className="modal sign-result error-sign"><span><Icon name="warning" size={30}/></span><h2>No se pudo verificar tu identidad</h2><p>El código introducido no es válido o ha caducado. El documento no ha sido firmado.</p><div className="error-detail"><strong>Código de verificación incorrecto</strong><small>Comprueba el código enviado a ana.morales@nexora.es e inténtalo de nuevo.</small></div><div className="result-actions"><Button variant="secondary" onClick={close}>Cancelar</Button><Button icon="refresh" onClick={()=>{setCode(['','','','','','']);setStep('verify')}}>Intentar de nuevo</Button></div></div></div>;
  return <div className="modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)close()}}><form className="modal signing-modal" onSubmit={verify}>
    <div className="modal-head"><div><span className="modal-eyebrow">FIRMA ELECTRÓNICA</span><h2>Firmar documento</h2><p>Verifica los datos antes de continuar.</p></div><button type="button" onClick={close} aria-label="Cerrar"><Icon name="close"/></button></div>
    <div className="signing-modal-body">
      <div className="sign-doc-summary"><FileMark type="PDF" color="red" large/><div><strong>Contrato proveedor Q3.pdf</strong><span>Versión 3 · 8 páginas · 2,4 MB</span><small>Contrato de prestación de servicios profesionales entre Nexora Servicios S.L. y Soluciones Ibéricas, S.A.</small></div><Status>Por firmar</Status></div>
      <label className="readonly-field"><span>Tipo de firma</span><div><Icon name="shield" size={16}/><strong>Firma electrónica simple (FES)</strong><Icon name="chevron" size={14}/></div><small>Este tipo de firma registra tu identidad, fecha, hora y dirección IP.</small></label>
      <div className="signer-identity"><span>Firmante</span><div><Avatar initials="AM" tone="violet"/><div><strong>Ana Morales</strong><small>ana.morales@nexora.es · Firmante autorizado</small></div><Icon name="check" size={16}/></div></div>
      <div className="verification-step"><div className="verification-head"><span>1</span><div><strong>Verifica tu identidad</strong><small>Hemos enviado un código de 6 dígitos a tu correo electrónico.</small></div></div><label>Código de verificación</label><div className="code-input">{code.map((digit,index)=><input id={`codigo-${index}`} key={index} value={digit} onChange={e=>setDigit(index,e.target.value)} inputMode="numeric" maxLength={1} aria-label={`Dígito ${index+1}`}/>)}</div><div className="code-help"><span>El código caduca en <strong>04:42</strong></span><button type="button">Reenviar código</button></div><small className="prototype-hint">Para probar el prototipo, introduce 123456.</small></div>
    </div>
    <div className="modal-footer"><Button variant="ghost" onClick={close}>Cancelar</Button><Button type="submit" icon="arrow" disabled={code.some(x=>!x)}>Continuar</Button></div>
  </form></div>;
}

function SearchScreen({ initial = '' }: { initial?: string }) {
  const [query, setQuery] = useState(initial || 'seguridad');
  const [loading, setLoading] = useState(false);
  const perform = (e: FormEvent) => { e.preventDefault(); setLoading(true); setTimeout(()=>setLoading(false),700); };
  const empty = query.toLowerCase().includes('xyz');
  return <div className="page search-page">
    <PageTitle title="Búsqueda avanzada" description="Encuentra documentos por contenido, metadatos o ubicación."/>
    <form className="advanced-search" onSubmit={perform}><Icon name="search"/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Buscar en todos los documentos..."/><Button type="submit">Buscar</Button></form>
    <div className="search-layout">
      <aside className="search-filters panel"><div className="filter-title"><strong>Filtros</strong><button>Restablecer</button></div><Filter title="Tipo de archivo" items={['Documento','Hoja de cálculo','PDF','Imagen']}/><Filter title="Fecha" items={['Últimos 7 días','Últimos 30 días','Este año']}/><Filter title="Estado" items={['Borrador','En revisión','Cambios solicitados','Rechazado','Aprobado','Vigente','Por firmar','Firmado','Vencido']}/><Filter title="Estado de firma" items={['Sin firmar','Por firmar','Firmado']}/><Filter title="Carpeta" items={['Legal','Finanzas','RR. HH.','Operaciones']}/><div className="select-filter"><label>Autor</label><select><option>Cualquier persona</option><option>Lucía Navarro</option></select></div><div className="select-filter"><label>Etiquetas</label><select><option>Todas las etiquetas</option><option>Seguridad</option></select></div></aside>
      <section className="search-results">
        <div className="results-head"><div><strong>{empty?'0':'24'} resultados</strong><span> para “{query}”</span></div><select><option>Más relevantes</option><option>Más recientes</option></select></div>
        {loading ? <LoadingState/> : empty ? <EmptyState icon="search" title="No encontramos resultados" text="Prueba con otras palabras o elimina alguno de los filtros." action="Limpiar búsqueda"/> :
        <div className="result-list">{documents.slice(0,4).map((d,i)=><button key={d.name}><FileMark type={d.type} color={d.color}/><div><div><strong>{i===1?'Política de seguridad v2.docx':d.name}</strong><Status>{d.status}</Status></div><p>{i===1 ? <>...establece las normas de <mark>seguridad</mark> y protección de la información corporativa. Todos los usuarios deben...</> : <>...procedimientos internos para garantizar la <mark>seguridad</mark> documental y el cumplimiento de las políticas...</>}</p><small><Icon name="folder" size={13}/> Operaciones / Procesos · {d.owner} · {d.date}</small></div><Icon name="more"/></button>)}</div>}
      </section>
    </div>
  </div>;
}

function Filter({ title, items }: { title: string; items: string[] }) {
  return <fieldset><legend>{title}</legend>{items.map((x,i)=><label key={x}><input type="checkbox" defaultChecked={title==='Estado'&&i===2}/><span>{x}</span><small>{[12,8,24,3][i]}</small></label>)}</fieldset>;
}

function LoadingState() {
  return <div className="loading-state" aria-label="Cargando resultados"><Icon name="refresh" size={28}/><strong>Buscando documentos...</strong><span>Estamos revisando contenido y metadatos.</span><div/><div/><div/></div>;
}

function EmptyState({ icon, title, text, action }: { icon:IconName; title:string; text:string; action:string }) {
  return <div className="empty-state"><span><Icon name={icon} size={28}/></span><h2>{title}</h2><p>{text}</p><Button variant="secondary">{action}</Button></div>;
}

function Administration() {
  const [tab,setTab]=useState('Usuarios');
  const users = [
    ['AM','Ana Morales','Administrador','Sistemas','Hoy, 09:32',true,true],
    ['CM','Carlos Méndez','Usuario','Legal','Hoy, 08:45',true,false],
    ['LN','Lucía Navarro','Usuario','Operaciones','Ayer, 17:20',false,false],
    ['MT','Marina Torres','Usuario','Finanzas','Ayer, 16:48',true,false],
    ['DS','Diego Santos','Usuario','Proyectos','15/06/2026',false,false],
  ] as const;
  return <div className="page admin-page"><PageTitle title="Administración" description="Gestiona usuarios, perfiles, permisos y reglas de la organización." action={tab === 'Reglas de flujo por categoría' ? <Button icon="plus">Nueva categoría</Button> : <Button icon="plus">Añadir usuario</Button>}/><div className="admin-tabs">{['Usuarios','Roles','Permisos por carpeta','Reglas de flujo por categoría'].map(x=><button className={tab===x?'active':''} onClick={()=>setTab(x)} key={x}>{x}</button>)}</div>
    {tab==='Usuarios' && <section className="panel admin-table permission-users"><div className="admin-toolbar"><div className="mini-search"><Icon name="search"/><input placeholder="Buscar usuarios"/></div><Button variant="secondary" icon="filter">Filtrar por perfil</Button></div><div className="admin-row permission-head"><span>Usuario y permisos</span><span>Perfil</span><span>Departamento</span><span>Aprobador</span><span>Firmante autorizado</span><span>Estado</span><span>Último acceso</span><i/></div>{users.map((u,i)=><div className="admin-row permission-row" key={u[1]}><span className="admin-user"><Avatar initials={u[0]} tone={i%2?'blue':'violet'}/><span><strong>{u[1]}</strong><small>{u[1].toLowerCase().replace(' ','@nexora.')}.es</small><span className="user-permission-badges">{u[5]&&<i>Aprobador</i>}{u[6]&&<i className="signer">Firmante autorizado</i>}</span></span></span><span className="role-badge">{u[2]}</span><span>{u[3]}</span><label className="switch"><input type="checkbox" defaultChecked={u[5]}/><i/></label><label className={`switch ${u[2] !== 'Administrador'?'disabled':''}`} title={u[2] !== 'Administrador'?'Solo los administradores pueden ser firmantes':'Asignar permiso de firma'}><input type="checkbox" defaultChecked={u[6]} disabled={u[2] !== 'Administrador'}/><i/></label><span className="active-user"><i/>Activo</span><span>{u[4]}</span><button><Icon name="more"/></button></div>)}</section>}
    {tab==='Roles' && <div className="role-grid role-grid-two">{[['Administrador','Gestiona personas, permisos, aprobaciones y configuración','3'],['Usuario','Consulta, crea, organiza y comparte documentos','89']].map((r,i)=><div className="panel role-card" key={r[0]}><span className={`role-icon r${i}`}><Icon name={i===0?'shield':'file'}/></span><button><Icon name="more"/></button><h3>{r[0]}</h3><p>{r[1]}</p><div><strong>{r[2]}</strong> usuarios asignados</div></div>)}</div>}
    {tab==='Permisos por carpeta' && <section className="panel matrix"><div className="matrix-head"><div><h2>Matriz de permisos</h2><p>Define el nivel de acceso de cada perfil por carpeta.</p></div><Button>Guardar cambios</Button></div><div className="matrix-row head"><span>Carpeta</span>{['Administrador','Usuario'].map(x=><span key={x}>{x}</span>)}</div>{['Legal','Finanzas','RR. HH.','Operaciones','Proyectos'].map((x,i)=><div className="matrix-row" key={x}><strong><Icon name="folder"/>{x}</strong>{[0,1].map(j=><select key={j} defaultValue={j===0?'Edición':i===0?'Solo lectura':'Edición'}><option>Sin acceso</option><option>Solo lectura</option><option>Edición</option></select>)}</div>)}</section>}
    {tab==='Reglas de flujo por categoría' && <WorkflowRules/>}
  </div>;
}

function WorkflowRules() {
  const rules = [
    ['Contratos',true,true,'Carlos Méndez','17/06/2026 · 09:32'],
    ['Políticas',true,false,'Marina Torres','16/06/2026 · 16:18'],
    ['Actas',false,false,'Sin asignar','14/06/2026 · 11:05'],
    ['Presupuestos',true,true,'Carlos Méndez','12/06/2026 · 13:42'],
    ['Documentos de trabajo',false,false,'Sin asignar','10/06/2026 · 08:50'],
  ] as const;
  return <section className="panel workflow-rules"><div className="rules-note"><Icon name="warning" size={15}/><span>Las reglas por categoría tienen prioridad sobre las de carpeta.</span></div><div className="rules-row rules-head"><span>Categoría</span><span>Requiere aprobación</span><span>Requiere firma</span><span>Aprobador asignado</span><span>Última modificación</span><i/></div>{rules.map(rule=><div className="rules-row" key={rule[0]}><strong><Icon name="tag" size={16}/>{rule[0]}</strong><label className="switch"><input type="checkbox" defaultChecked={rule[1]}/><i/></label><label className="switch"><input type="checkbox" defaultChecked={rule[2]}/><i/></label><span>{rule[3]}</span><span>{rule[4]}</span><Button variant="ghost">Editar</Button></div>)}</section>;
}

const activityEvents = [
  { initials: 'LN', user: 'Lucía Navarro', area: 'Operaciones', action: 'Subió un documento', target: 'Contrato proveedor Q3.pdf', detail: 'Versión 3 · 2,4 MB', date: 'Hoy, 09:46', type: 'upload', tone: 'violet', origin: 'Madrid · 192.168.1.24' },
  { initials: 'AM', user: 'Ana Morales', area: 'Sistemas', action: 'Modificó permisos', target: 'Carpeta Legal', detail: 'Usuario: acceso de lectura', date: 'Hoy, 09:32', type: 'shield', tone: 'blue', origin: 'Madrid · 192.168.1.10' },
  { initials: 'CM', user: 'Carlos Méndez', area: 'Legal', action: 'Aprobó un documento', target: 'Política de seguridad v2.docx', detail: 'Estado: En revisión → Aprobado', date: 'Hoy, 08:45', type: 'check', tone: 'green', origin: 'Barcelona · 192.168.2.18' },
  { initials: 'MT', user: 'Marina Torres', area: 'Finanzas', action: 'Descargó un documento', target: 'Presupuesto 2026.xlsx', detail: 'Versión 5 · 1,2 MB', date: 'Ayer, 17:28', type: 'download', tone: 'amber', origin: 'Valencia · 192.168.3.42' },
  { initials: 'DS', user: 'Diego Santos', area: 'Proyectos', action: 'Compartió un documento', target: 'Propuesta Proyecto Aurora.pdf', detail: 'Compartido con 3 personas', date: 'Ayer, 16:12', type: 'share', tone: 'blue', origin: 'Madrid · 192.168.1.36' },
  { initials: 'LN', user: 'Lucía Navarro', area: 'Operaciones', action: 'Creó una carpeta', target: 'Operaciones / Proveedores 2026', detail: 'Carpeta de uso interno', date: 'Ayer, 12:04', type: 'folder', tone: 'violet', origin: 'Madrid · 192.168.1.24' },
  { initials: 'AM', user: 'Ana Morales', area: 'Sistemas', action: 'Añadió un usuario', target: 'Javier Campos', detail: 'Perfil asignado: Usuario', date: '16/06/2026, 15:40', type: 'users', tone: 'blue', origin: 'Madrid · 192.168.1.10' },
  { initials: 'CM', user: 'Carlos Méndez', area: 'Legal', action: 'Rechazó un documento', target: 'Anexo contractual B.pdf', detail: 'Motivo: requiere correcciones', date: '16/06/2026, 11:18', type: 'warning', tone: 'green', origin: 'Barcelona · 192.168.2.18' },
] as const;

function ActivityLog() {
  const [query, setQuery] = useState('');
  const [actionFilter, setActionFilter] = useState('Todas las acciones');
  const visibleEvents = activityEvents.filter(event => {
    const matchesQuery = `${event.user} ${event.action} ${event.target}`.toLowerCase().includes(query.toLowerCase());
    const matchesAction = actionFilter === 'Todas las acciones' || event.action.includes(actionFilter);
    return matchesQuery && matchesAction;
  });
  return <div className="page activity-page">
    <PageTitle title="Registro de actividad" description="Consulta la trazabilidad completa de las acciones realizadas en la plataforma." action={<Button variant="secondary" icon="download">Exportar registro</Button>}/>
    <div className="audit-summary">
      <div className="panel"><span className="audit-summary-icon blue"><Icon name="clock"/></span><div><strong>1.284</strong><small>Acciones este mes</small></div></div>
      <div className="panel"><span className="audit-summary-icon green"><Icon name="users"/></span><div><strong>76</strong><small>Usuarios con actividad</small></div></div>
      <div className="panel"><span className="audit-summary-icon amber"><Icon name="shield"/></span><div><strong>18</strong><small>Cambios de permisos</small></div></div>
      <div className="panel"><span className="audit-summary-icon red"><Icon name="warning"/></span><div><strong>3</strong><small>Acciones sensibles</small></div></div>
    </div>
    <section className="panel audit-panel">
      <div className="audit-toolbar">
        <div className="mini-search"><Icon name="search" size={17}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Buscar por persona, acción o documento..."/></div>
        <label><span>Acción</span><select value={actionFilter} onChange={e=>setActionFilter(e.target.value)}><option>Todas las acciones</option><option>Subió</option><option>Aprobó</option><option>Descargó</option><option>Compartió</option><option>Modificó</option><option>Rechazó</option></select></label>
        <label><span>Periodo</span><select><option>Últimos 30 días</option><option>Últimos 7 días</option><option>Este año</option><option>Periodo personalizado</option></select></label>
        <Button variant="secondary" icon="filter">Más filtros</Button>
      </div>
      <div className="audit-notice"><Icon name="shield" size={16}/><span><strong>Registro protegido</strong> · Las acciones se conservan para garantizar la trazabilidad y no pueden modificarse ni eliminarse.</span></div>
      <div className="audit-table">
        <div className="audit-row audit-head"><span>Persona</span><span>Acción</span><span>Elemento afectado</span><span>Fecha y hora</span><span>Origen</span><i/></div>
        {visibleEvents.map((event, index) => <div className="audit-row" key={`${event.date}-${event.target}`}>
          <span className="audit-person"><Avatar initials={event.initials} tone={event.tone}/><span><strong>{event.user}</strong><small>{event.area}</small></span></span>
          <span className="audit-action"><i className={`event-${event.type}`}><Icon name={event.type as IconName} size={14}/></i><strong>{event.action}</strong></span>
          <span className="audit-target"><strong>{event.target}</strong><small>{event.detail}</small></span>
          <span className="audit-date"><strong>{event.date}</strong><small>{index < 3 ? 'Sesión activa' : 'Sesión finalizada'}</small></span>
          <span className="audit-origin"><Icon name="lock" size={13}/>{event.origin}</span>
          <button title="Ver detalles de la acción"><Icon name="chevron" size={16}/></button>
        </div>)}
        {visibleEvents.length === 0 && <div className="audit-empty"><Icon name="search" size={25}/><strong>No se encontraron movimientos</strong><span>Prueba con otros términos o cambia los filtros.</span></div>}
      </div>
      <div className="pagination"><span>Mostrando {visibleEvents.length} de 1.284 movimientos</span><div><button disabled>Anterior</button><button className="active">1</button><button>2</button><button>3</button><button>Siguiente</button></div></div>
    </section>
  </div>;
}

type OfficePreviewProps = {
  template: string;
  subject: string;
  date: string;
  recipient: string;
  recipientRole: string;
  senderName: string;
  senderRole: string;
  senderOrganization: string;
  distribution: string;
  bodyBlocks: DocumentBodyBlock[];
  attachments: File[];
};

function formatOfficeDate(value: string) {
  if (!value) return 'fecha por definir';
  return new Intl.DateTimeFormat('es-CL', {
    day: 'numeric',
    month: 'long',
    timeZone: 'UTC',
    year: 'numeric',
  }).format(new Date(`${value}T00:00:00Z`));
}

function OfficePreview(props: OfficePreviewProps) {
  const distributionLines = props.distribution.split('\n').filter(Boolean);
  const documentName = props.template === 'memorandum' ? 'MEMORANDUM' : 'OFICIO';
  return <div className="office-preview-shell">
    <div className="office-preview-toolbar"><span><Icon name="file" size={14}/>Vista previa del documento</span><small>Formato oficio · 216 × 330 mm</small></div>
    <div className="office-paper-scroll">
      <article className="office-paper">
        <header className="office-letterhead">
          <Image src="/oficio-logo.png" alt="Corporación Municipal de San Miguel" width={253} height={134}/>
        </header>
        <section className="office-reference">
          <strong>{documentName} N° Se asignará al firmar / {props.date ? props.date.slice(0, 4) : new Date().getFullYear()}</strong>
          <strong>MAT.: {props.subject || 'Materia del documento'}</strong>
        </section>
        <p className="office-date">San Miguel, {formatOfficeDate(props.date)}</p>
        <section className="office-parties">
          <div><b>A:</b><span><strong>{props.recipient || 'NOMBRE DEL DESTINATARIO'}</strong>{(props.recipientRole || 'Cargo o institución').split('\n').map((line, index) => <em key={`${line}-${index}`}>{line}</em>)}</span></div>
          <div><b>DE:</b><span><strong>{props.senderName || 'NOMBRE DEL REMITENTE'}</strong><strong>{props.senderRole || 'CARGO DEL REMITENTE'}</strong><strong>{props.senderOrganization || 'ORGANIZACIÓN'}</strong></span></div>
        </section>
        <div className="office-body-blocks">
          {props.bodyBlocks.map((block, blockIndex) => block.blockType === 'text'
            ? <div className="office-body" key={`text-${blockIndex}`}>{block.text || (blockIndex === 0 ? 'Escribe el cuerpo del documento en el panel de edición. La vista previa conservará los párrafos y mostrará el texto con alineación justificada.' : '')}</div>
            : <table className="office-data-table" key={`table-${blockIndex}`}><tbody>{block.cells.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex}>{cell || '—'}</td>)}</tr>)}</tbody></table>)}
        </div>
        <section className="office-signature">
          <strong>{props.senderName || 'NOMBRE DEL REMITENTE'}</strong>
          <strong>{props.senderRole || 'CARGO DEL REMITENTE'}</strong>
          <strong>{props.senderOrganization || 'ORGANIZACIÓN'}</strong>
        </section>
        <footer className="office-distribution">
          <strong>DISTRIBUCIÓN:</strong>
          {distributionLines.length ? distributionLines.map((line, index) => <span key={`${line}-${index}`}>{line}</span>) : <span>Indica las personas o unidades que recibirán copia.</span>}
        </footer>
      </article>
      {props.attachments.map((attachment, index) => <article className="office-paper attachment-page" key={`${attachment.name}-${attachment.lastModified}`}>
        <div className="attachment-page-heading"><span>ANEXO {index + 1}</span><strong>{attachment.name}</strong><small>Archivo PDF · {(attachment.size / 1024 / 1024).toLocaleString('es-CL', { maximumFractionDigits: 2 })} MB</small></div>
        <div className="attachment-pdf-placeholder"><FileMark type="PDF" color="red" large/><strong>Documento anexo</strong><p>Este archivo se incorporará como una página posterior al documento principal.</p></div>
        <footer><span>Corporación Municipal de San Miguel</span><span>Anexo {index + 1} de {props.attachments.length}</span></footer>
      </article>)}
    </div>
  </div>;
}

type EditorBodyBlock = DocumentBodyBlock & { editorKey: string };

function CreateFilePage() {
  const router = useRouter();
  const [isPending, startTransition] = useTransition();
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState('documento-trabajo');
  const [template, setTemplate] = useState('oficio-institucional');
  const [subject, setSubject] = useState('');
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [recipient, setRecipient] = useState('');
  const [recipientRole, setRecipientRole] = useState('');
  const [senderName, setSenderName] = useState('Camilo Sánchez Villagrán');
  const [senderRole, setSenderRole] = useState('Secretario General');
  const [senderOrganization, setSenderOrganization] = useState('Corporación Municipal de San Miguel');
  const [distribution, setDistribution] = useState('Archivo Secretaría General, C.M.S.M.');
  const [bodyBlocks, setBodyBlocks] = useState<EditorBodyBlock[]>([
    { blockType: 'text', text: '', editorKey: 'text-initial' },
  ]);
  const [attachments, setAttachments] = useState<File[]>([]);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string | undefined>>({});
  const [message, setMessage] = useState('');

  const clearError = (field: string) => setFieldErrors(current => ({ ...current, [field]: undefined }));
  const hasErrors = Object.values(fieldErrors).some(Boolean);
  const documentLabel = template === 'memorandum' ? 'memorándum' : 'oficio';
  const content = bodyBlocks
    .filter((block): block is Extract<EditorBodyBlock, { blockType: 'text' }> => block.blockType === 'text')
    .map((block) => block.text)
    .join('\n\n');
  const tables = bodyBlocks
    .filter((block): block is Extract<EditorBodyBlock, { blockType: 'table' }> => block.blockType === 'table')
    .map((block) => ({ cells: block.cells }));

  const addTable = (afterIndex: number) => setBodyBlocks(current => {
    if (current.filter(block => block.blockType === 'table').length >= 6) return current;
    const next = [...current];
    next.splice(
      afterIndex + 1,
      0,
      { blockType: 'table', cells: Array.from({ length: 3 }, () => Array(3).fill('')), editorKey: crypto.randomUUID() },
      { blockType: 'text', text: '', editorKey: crypto.randomUUID() },
    );
    return next;
  });
  const removeTable = (blockIndex: number) => setBodyBlocks(current => current.filter((_, index) => index !== blockIndex));
  const updateText = (blockIndex: number, text: string) => setBodyBlocks(current => current.map((block, index) => index === blockIndex && block.blockType === 'text' ? { ...block, text } : block));
  const updateCell = (blockIndex: number, rowIndex: number, cellIndex: number, value: string) => setBodyBlocks(current => current.map((block, index) => index !== blockIndex || block.blockType !== 'table' ? block : { ...block, cells: block.cells.map((row, currentRow) => currentRow !== rowIndex ? row : row.map((cell, column) => column === cellIndex ? value : cell)) }));
  const addRow = (blockIndex: number) => setBodyBlocks(current => current.map((block, index) => index !== blockIndex || block.blockType !== 'table' || block.cells.length >= 8 ? block : { ...block, cells: [...block.cells, Array(block.cells[0].length).fill('')] }));
  const addColumn = (blockIndex: number) => setBodyBlocks(current => current.map((block, index) => index !== blockIndex || block.blockType !== 'table' || block.cells[0].length >= 8 ? block : { ...block, cells: block.cells.map(row => [...row, '']) }));
  const selectAttachments = (files: FileList | null) => {
    const selected = Array.from(files ?? []);
    if (selected.length > 5 || selected.some(file => file.type !== 'application/pdf' || !file.name.toLowerCase().endsWith('.pdf') || file.size > 10 * 1024 * 1024)) {
      setFieldErrors(current => ({ ...current, attachments: 'Selecciona hasta 5 archivos PDF de máximo 10 MB cada uno.' }));
      return;
    }
    setAttachments(selected);
    clearError('attachments');
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setMessage('');
    startTransition(async () => {
      const attachmentData = new FormData();
      attachments.forEach(attachment => attachmentData.append('attachments', attachment));
      const result = await createDocument({
        title,
        content,
        category,
        template,
        subject,
        date,
        recipient,
        recipientRole,
        senderName,
        senderRole,
        senderOrganization,
        distribution,
        bodyBlocks: bodyBlocks.map(({ editorKey: _editorKey, ...block }) => block),
        tables,
      }, attachmentData);
      if (!result.success) {
        setFieldErrors(result.fieldErrors ?? {});
        setMessage(result.message);
        return;
      }

      setFieldErrors({});
      setTitle('');
      setSubject('');
      setRecipient('');
      setRecipientRole('');
      setBodyBlocks([{ blockType: 'text', text: '', editorKey: crypto.randomUUID() }]);
      setAttachments([]);
      setMessage('Documento guardado correctamente.');
      router.refresh();
    });
  };

  return <div className="page create-file-page corporation-create-page">
    <PageTitle title="Crear archivo" description="Redacta un oficio o memorándum institucional y revisa el resultado antes de guardarlo."/>
    <form className="panel document-editor" onSubmit={submit}>
      <div className="editor-head"><div><span><Icon name="file"/></span><div><h2>Nuevo {documentLabel} institucional</h2><p>El número se asignará automáticamente cuando el documento sea firmado.</p></div></div><Status>Borrador</Status></div>
      {message && <div className={`save-message ${hasErrors ? 'error' : ''}`}><Icon name={hasErrors ? 'warning' : 'check'} size={16}/>{message}</div>}
      <div className="editor-fields">
        <label className={fieldErrors.title ? 'field-error' : ''}><span>Título <b>*</b></span><input value={title} onChange={event => { setTitle(event.target.value); clearError('title'); }} placeholder={`Ej.: ${template === 'memorandum' ? 'Memorándum' : 'Oficio'} respuesta solicitud de antecedentes`}/>{fieldErrors.title && <small>{fieldErrors.title}</small>}</label>
        <label className={fieldErrors.category ? 'field-error' : ''}><span>Categoría <b>*</b></span><select value={category} onChange={event => { setCategory(event.target.value); clearError('category'); }}><option value="documento-trabajo">Documento de trabajo</option><option value="contratos">Contratos</option><option value="politicas">Políticas</option><option value="actas">Actas</option><option value="presupuestos">Presupuestos</option></select>{fieldErrors.category && <small>{fieldErrors.category}</small>}</label>
        <label className={fieldErrors.template ? 'field-error' : ''}><span>Formato</span><select value={template} onChange={event => { setTemplate(event.target.value); clearError('template'); }}><option value="oficio-institucional">Oficio institucional</option><option value="memorandum">Memorándum</option></select>{fieldErrors.template && <small>{fieldErrors.template}</small>}</label>
        <label className={fieldErrors.date ? 'field-error' : ''}><span>Fecha</span><input type="date" value={date} onChange={event => { setDate(event.target.value); clearError('date'); }}/>{fieldErrors.date && <small>{fieldErrors.date}</small>}</label>
        <div className="office-editor-workspace">
          <div className="office-input-panel">
            <div className="office-form-section single-field"><div><strong>Identificación del documento</strong><small>El número se incorporará automáticamente después de la firma.</small></div><label className={fieldErrors.subject ? 'field-error' : ''}><span>Materia</span><input value={subject} onChange={event => { setSubject(event.target.value); clearError('subject'); }} placeholder="Resume el propósito del documento"/>{fieldErrors.subject && <small>{fieldErrors.subject}</small>}</label></div>
            <div className="office-form-section"><div><strong>Destinatario</strong><small>Persona, cargo o institución receptora.</small></div><label className={fieldErrors.recipient ? 'field-error' : ''}><span>Nombre</span><input value={recipient} onChange={event => { setRecipient(event.target.value); clearError('recipient'); }} placeholder="Nombre del destinatario"/>{fieldErrors.recipient && <small>{fieldErrors.recipient}</small>}</label><label className={fieldErrors.recipientRole ? 'field-error' : ''}><span>Cargo o institución</span><textarea value={recipientRole} onChange={event => { setRecipientRole(event.target.value); clearError('recipientRole'); }} placeholder={'Cargo\nInstitución'}/>{fieldErrors.recipientRole && <small>{fieldErrors.recipientRole}</small>}</label></div>
            <div className="office-form-section"><div><strong>Remitente y firma</strong><small>Estos datos se repiten en la firma institucional.</small></div><label className={fieldErrors.senderName ? 'field-error' : ''}><span>Nombre</span><input value={senderName} onChange={event => { setSenderName(event.target.value); clearError('senderName'); }}/>{fieldErrors.senderName && <small>{fieldErrors.senderName}</small>}</label><label className={fieldErrors.senderRole ? 'field-error' : ''}><span>Cargo</span><input value={senderRole} onChange={event => { setSenderRole(event.target.value); clearError('senderRole'); }}/>{fieldErrors.senderRole && <small>{fieldErrors.senderRole}</small>}</label><label className={fieldErrors.senderOrganization ? 'field-error' : ''}><span>Organización</span><input value={senderOrganization} onChange={event => { setSenderOrganization(event.target.value); clearError('senderOrganization'); }}/>{fieldErrors.senderOrganization && <small>{fieldErrors.senderOrganization}</small>}</label></div>
            <div className="body-block-editor">
              <div className="body-block-heading"><span>Cuerpo del documento <b>*</b></span><small>Inserta cuadros entre párrafos y continúa escribiendo debajo.</small></div>
              {bodyBlocks.map((block, blockIndex) => block.blockType === 'text'
                ? <label className={`editor-content text-block ${fieldErrors.content ? 'field-error' : ''}`} key={block.editorKey}><div className="editor-toolbar"><button type="button" title="Negrita"><b>N</b></button><button type="button" title="Cursiva"><i>C</i></button><button type="button" title="Lista"><Icon name="list" size={15}/></button><button className="spreadsheet-add-button" type="button" onClick={() => addTable(blockIndex)} disabled={tables.length >= 6}><Icon name="grid" size={14}/>Insertar cuadro debajo</button><i/><span>{block.text.length.toLocaleString('es-ES')} caracteres</span></div><textarea value={block.text} onChange={event => { updateText(blockIndex, event.target.value); clearError('content'); clearError('bodyBlocks'); }} placeholder={blockIndex === 0 ? 'Escribe el cuerpo del documento...' : 'Continúa escribiendo debajo del cuadro...'}/>{fieldErrors.content && blockIndex === 0 && <small>{fieldErrors.content}</small>}</label>
                : <section className="spreadsheet-editor" key={block.editorKey}><header><div><Icon name="grid" size={15}/><span><strong>Cuadro {bodyBlocks.slice(0, blockIndex + 1).filter(item => item.blockType === 'table').length}</strong><small>{block.cells.length} filas × {block.cells[0].length} columnas</small></span></div><div><button type="button" onClick={() => addRow(blockIndex)} disabled={block.cells.length >= 8}>Añadir fila</button><button type="button" onClick={() => addColumn(blockIndex)} disabled={block.cells[0].length >= 8}>Añadir columna</button><button className="remove-table" type="button" onClick={() => removeTable(blockIndex)} title="Eliminar cuadro"><Icon name="trash" size={14}/></button></div></header><div className="spreadsheet-grid"><table><tbody>{block.cells.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex}><input aria-label={`Cuadro, fila ${rowIndex + 1}, columna ${cellIndex + 1}`} value={cell} onChange={event => updateCell(blockIndex, rowIndex, cellIndex, event.target.value)} placeholder={rowIndex === 0 ? `Columna ${cellIndex + 1}` : '0'}/></td>)}</tr>)}</tbody></table></div></section>)}
              {fieldErrors.tables && <small className="table-error">{fieldErrors.tables}</small>}
              {fieldErrors.bodyBlocks && <small className="table-error">{fieldErrors.bodyBlocks}</small>}
            </div>
            <section className="attachment-editor">
              <div><span><Icon name="file" size={16}/></span><div><strong>Anexos PDF</strong><small>Boletas y respaldos se incorporarán en páginas posteriores.</small></div></div>
              <label className={fieldErrors.attachments ? 'field-error' : ''}><input type="file" accept="application/pdf,.pdf" multiple onChange={event => selectAttachments(event.target.files)}/><span><Icon name="upload" size={16}/>Seleccionar PDF</span><small>Hasta 5 archivos · Máximo 10 MB cada uno</small></label>
              {attachments.length > 0 && <div className="attachment-list">{attachments.map((attachment, index) => <div key={`${attachment.name}-${attachment.lastModified}`}><FileMark type="PDF" color="red"/><span><strong>{attachment.name}</strong><small>{(attachment.size / 1024 / 1024).toLocaleString('es-CL', { maximumFractionDigits: 2 })} MB · Página de anexo {index + 1}</small></span><button type="button" onClick={() => setAttachments(current => current.filter((_, itemIndex) => itemIndex !== index))} aria-label={`Quitar ${attachment.name}`}><Icon name="close" size={15}/></button></div>)}</div>}
              {fieldErrors.attachments && <small className="table-error">{fieldErrors.attachments}</small>}
            </section>
            <label className={`editor-content ${fieldErrors.distribution ? 'field-error' : ''}`}><span>Distribución</span><textarea className="distribution-input" value={distribution} onChange={event => { setDistribution(event.target.value); clearError('distribution'); }} placeholder="Una persona o unidad por línea"/>{fieldErrors.distribution && <small>{fieldErrors.distribution}</small>}</label>
          </div>
          <OfficePreview template={template} subject={subject} date={date} recipient={recipient} recipientRole={recipientRole} senderName={senderName} senderRole={senderRole} senderOrganization={senderOrganization} distribution={distribution} bodyBlocks={bodyBlocks} attachments={attachments}/>
        </div>
      </div>
      <div className="editor-footer"><span><Icon name="shield" size={14}/>Guardado seguro en la organización</span><Button type="submit" icon="file" disabled={isPending}>{isPending ? 'Guardando...' : 'Guardar archivo'}</Button></div>
    </form>
  </div>;
}

function SimpleScreen({ type }: { type: 'compartidos'|'papelera' }) {
  const data = {
    compartidos: ['Compartidos conmigo','Documentos que otras personas han compartido contigo.','share','No hay documentos compartidos','Cuando alguien comparta un documento contigo, aparecerá aquí.'],
    papelera: ['Papelera','Los elementos se eliminan definitivamente después de 30 días.','trash','La papelera está vacía','Los documentos eliminados aparecerán aquí durante 30 días.'],
  }[type] as [string,string,IconName,string,string];
  return <div className="page"><PageTitle title={data[0]} description={data[1]}/><section className="panel simple-empty"><EmptyState icon={data[2]} title={data[3]} text={data[4]} action={type==='papelera'?'Volver a documentos':'Explorar documentos'}/></section></div>;
}

function UploadDocumentPage({ navigate }: { navigate: (screen: Screen) => void }) {
  const [step,setStep]=useState<'form'|'uploading'|'error'>('form');
  const [success,setSuccess]=useState(false);
  const [peopleOpen,setPeopleOpen]=useState(false);
  const [peopleQuery,setPeopleQuery]=useState('');
  const [selectedPeople,setSelectedPeople]=useState<string[]>([]);
  const [category,setCategory]=useState('Contratos');
  const people = [
    { name:'Carlos Méndez', email:'carlos.mendez@nexora.es', area:'Legal', initials:'CM', tone:'blue', frequent:true },
    { name:'Marina Torres', email:'marina.torres@nexora.es', area:'Finanzas', initials:'MT', tone:'green', frequent:true },
    { name:'Elena Ruiz', email:'elena.ruiz@nexora.es', area:'Operaciones', initials:'ER', tone:'violet', frequent:true },
    { name:'Diego Santos', email:'diego.santos@nexora.es', area:'Proyectos', initials:'DS', tone:'amber', frequent:false },
    { name:'Sofía Herrera', email:'sofia.herrera@nexora.es', area:'RR. HH.', initials:'SH', tone:'blue', frequent:false },
    { name:'Javier Campos', email:'javier.campos@nexora.es', area:'Marketing', initials:'JC', tone:'green', frequent:false },
    { name:'Alba Romero', email:'alba.romero@nexora.es', area:'Dirección', initials:'AR', tone:'violet', frequent:false },
  ];
  const filteredPeople = people.filter(person => `${person.name} ${person.email} ${person.area}`.toLowerCase().includes(peopleQuery.toLowerCase()));
  const togglePerson = (name:string) => setSelectedPeople(current => current.includes(name) ? current.filter(item=>item!==name) : [...current,name]);
  const upload = (e:FormEvent) => { e.preventDefault(); setStep('uploading'); setTimeout(()=>{setSuccess(true);setStep('form')},900); };
  if(success) return <div className="page upload-page"><PageTitle title="Subir documento" description="Añade contenido al espacio documental de la organización."/><section className="panel upload-success-page"><span><Icon name="check" size={30}/></span><h2>Documento subido correctamente</h2><p>“Contrato proveedor Q3.pdf” ya está disponible en Operaciones y se ha compartido con las personas seleccionadas.</p><div><Button variant="secondary" onClick={()=>{setSuccess(false);setSelectedPeople([])}} icon="upload">Subir otro documento</Button><Button onClick={()=>navigate('detalle')}>Ver documento</Button></div></section></div>;
  return <div className="page upload-page">
    <PageTitle title="Subir documento" description="Añade un archivo, completa sus metadatos y compártelo con tu equipo."/>
    <div className="upload-steps"><div className="active"><span>1</span><strong>Archivo y datos</strong></div><i/><div><span>2</span><strong>Revisar y subir</strong></div></div>
    <form className="panel upload-workspace" onSubmit={upload}>
    <div className="upload-page-head"><div><span><Icon name="upload"/></span><div><h2>Nuevo documento</h2><p>Los campos marcados con * son obligatorios.</p></div></div><span>Borrador sin guardar</span></div>
    <div className="upload-body">
      <div className="dropzone" onClick={()=>setStep('error')}><span><Icon name="upload" size={24}/></span><strong>Arrastra un archivo aquí o <u>selecciónalo</u></strong><small>PDF, DOCX, XLSX, PNG o JPG · Máximo 50 MB</small></div>
      {step==='error' && <div className="upload-error"><Icon name="warning"/><span><strong>No se puede subir este archivo</strong><small>El formato no es compatible. Selecciona un archivo PDF, DOCX, XLSX, PNG o JPG.</small></span><button type="button" onClick={()=>setStep('form')}><Icon name="close"/></button></div>}
      {step==='uploading' && <div className="upload-progress"><FileMark type="PDF" color="red"/><span><strong>Contrato proveedor Q3.pdf</strong><small>Subiendo... 68%</small><i><b/></i></span><span>68%</span></div>}
      <div className="form-grid">
        <label className="full"><span>Título <b>*</b></span><input required defaultValue="Contrato proveedor Q3"/></label>
        <label><span>Categoría <b>*</b></span><select value={category} onChange={e=>setCategory(e.target.value)}><option>Contratos</option><option>Políticas</option><option>Actas</option><option>Presupuestos</option><option>Documentos de trabajo</option></select></label>
        <label><span>Fecha de vencimiento</span><div className="input-icon"><input placeholder="DD/MM/AAAA"/><Icon name="calendar" size={16}/></div></label>
        <div className="flow-auto-summary full"><Icon name="shield" size={18}/><div><span>FLUJO AUTOMÁTICO · {category.toUpperCase()}</span><strong>{category === 'Contratos' || category === 'Presupuestos' ? 'Este documento requerirá aprobación y firma' : category === 'Políticas' ? 'Este documento requerirá aprobación' : 'Este documento no requiere aprobación ni firma'}</strong><small><Icon name="warning" size={12}/> Las reglas las define el administrador.</small></div></div>
        <label className="full"><span>Etiquetas</span><div className="tag-input"><span>Proveedor <button type="button">×</button></span><span>Q3 2026 <button type="button">×</button></span><input placeholder="Añadir etiqueta..."/></div></label>
        <label><span>Nivel de confidencialidad</span><select><option>Uso interno</option><option>Confidencial</option><option>Público</option></select></label>
        <label><span>Carpeta de destino <b>*</b></span><div className="input-icon"><select><option>Operaciones / Proveedores</option><option>Legal / Contratos</option></select><Icon name="folder" size={16}/></div></label>
      </div>
      <div className="share-upload">
        <div className="share-upload-head"><div><span className="share-icon"><Icon name="share" size={16}/></span><div><strong>Compartir con</strong><small>Opcional · Selecciona una o varias personas</small></div></div>{selectedPeople.length > 0 && <span>{selectedPeople.length} seleccionada{selectedPeople.length > 1 ? 's' : ''}</span>}</div>
        {selectedPeople.length > 0 && <div className="selected-people">{selectedPeople.map(name => { const person=people.find(item=>item.name===name)!; return <span key={name}><Avatar initials={person.initials} tone={person.tone}/>{person.name}<button type="button" onClick={()=>togglePerson(name)} aria-label={`Quitar a ${name}`}>×</button></span>})}</div>}
        <button className="people-search-trigger" type="button" onClick={()=>setPeopleOpen(!peopleOpen)} aria-expanded={peopleOpen}><Icon name="search" size={16}/><span>{selectedPeople.length ? 'Añadir más personas...' : 'Buscar personas de la organización...'}</span><Icon name="chevron" size={14}/></button>
        {peopleOpen && <div className="people-picker">
          <div className="people-picker-search"><Icon name="search" size={16}/><input autoFocus value={peopleQuery} onChange={e=>setPeopleQuery(e.target.value)} placeholder="Buscar por nombre, correo o departamento..."/>{peopleQuery && <button type="button" onClick={()=>setPeopleQuery('')} aria-label="Limpiar búsqueda"><Icon name="close" size={14}/></button>}</div>
          {!peopleQuery && <><div className="people-section-label"><Icon name="clock" size={13}/><span>PERSONAS FRECUENTES</span><small>Basado en tus últimos envíos</small></div><div className="frequent-people">{people.filter(person=>person.frequent).map(person=><button type="button" className={selectedPeople.includes(person.name)?'selected':''} key={person.name} onClick={()=>togglePerson(person.name)}><Avatar initials={person.initials} tone={person.tone}/><span><strong>{person.name}</strong><small>{person.area}</small></span><i>{selectedPeople.includes(person.name)&&<Icon name="check" size={12}/>}</i></button>)}</div><div className="people-section-label all"><Icon name="users" size={13}/><span>TODAS LAS PERSONAS</span><small>{people.length} en la organización</small></div></>}
          <div className="people-list">{filteredPeople.map(person=><label key={person.name}><input type="checkbox" checked={selectedPeople.includes(person.name)} onChange={()=>togglePerson(person.name)}/><Avatar initials={person.initials} tone={person.tone}/><span><strong>{person.name}</strong><small>{person.email} · {person.area}</small></span>{person.frequent&&<em>Frecuente</em>}</label>)}</div>
          {filteredPeople.length===0&&<div className="people-empty"><Icon name="search"/><strong>No se encontraron personas</strong><span>Prueba con otro nombre, correo o departamento.</span></div>}
          <div className="people-picker-footer"><span>Puedes seleccionar varias personas</span><Button variant="secondary" onClick={()=>setPeopleOpen(false)}>Listo</Button></div>
        </div>}
      </div>
    </div>
    <div className="modal-footer"><Button variant="ghost" onClick={()=>navigate('documentos')}>Cancelar</Button><Button type="submit" icon="upload" disabled={step==='uploading'}>{step==='uploading'?'Subiendo...':'Revisar y subir'}</Button></div>
  </form></div>;
}

export default function App() {
  const [screen,setScreen]=useState<Screen>('inicio');
  const [role,setRoleState]=useState<Role>('Administrador');
  const [approved,setApproved]=useState(false);
  const [signed,setSigned]=useState(false);
  const [signing,setSigning]=useState(false);
  const [collapsed,setCollapsed]=useState(false);
  const [searchQuery,setSearchQuery]=useState('');
  const navigate = (s:Screen) => {
    if (s === 'subir') { setApproved(false); setSigned(false); }
    setScreen(s);
    window.scrollTo({top:0,behavior:'smooth'});
  };
  const content = useMemo(() => {
    const canSign = role === 'Administrador';
    if(screen==='inicio') return <Dashboard navigate={navigate} openUpload={()=>navigate('subir')} role={role} canSign={canSign}/>;
    if(screen==='documentos') return <Documents navigate={navigate}/>;
    if(screen==='subir') return <UploadDocumentPage navigate={navigate}/>;
    if(screen==='crear') return <CreateFilePage/>;
    if(screen==='detalle') return <DocumentDetail navigate={navigate} approved={approved} signed={signed} canSign={canSign} regularUser={role === 'Usuario'} openSigning={()=>setSigning(true)} restartFlow={()=>{setSigned(false);setApproved(false)}}/>;
    if(screen==='aprobaciones') return <Approvals navigate={navigate} onApprove={()=>setApproved(true)}/>;
    if(screen==='por-firmar') return <SigningQueue navigate={navigate} openSigning={()=>{setApproved(true);setSigning(true)}}/>;
    if(screen==='actividad') return <ActivityLog/>;
    if(screen==='administracion') return <Administration/>;
    if(screen==='busqueda') return <SearchScreen initial={searchQuery}/>;
    return <SimpleScreen type={screen as 'compartidos'|'papelera'}/>;
  },[screen,searchQuery,role,approved,signed]);
  const canSign = role === 'Administrador';
  const canApprove = role === 'Administrador';
  const setRole = (nextRole: Role) => { setRoleState(nextRole); setSigning(false); navigate('inicio'); };
  return <div className="app-shell"><Sidebar screen={screen} setScreen={navigate} collapsed={collapsed} setCollapsed={setCollapsed} role={role} canSign={canSign} canApprove={canApprove}/><div className="app-main"><Header openUpload={()=>navigate('subir')} onSearch={q=>{setSearchQuery(q);navigate('busqueda')}} role={role} setRole={setRole} canSign={canSign}/>{content}</div>{signing&&<SigningFlow close={()=>{setSigning(false); if(signed) navigate('detalle')}} onSigned={()=>{setSigned(true);setApproved(true)}}/>}</div>;
}
