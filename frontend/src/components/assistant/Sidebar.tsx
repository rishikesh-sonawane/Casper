import { useState } from 'react'
import { Bell, Brain, Cpu, History, MessageSquare, PanelLeftClose, PanelLeftOpen, Settings, SquarePen } from 'lucide-react'
import type { ConnectionState } from '../../hooks/useAssistant'
import { Ghost } from './Ghost'

interface SidebarProps {
  active: string
  onNavigate: (key: string) => void
  onNewChat: () => void
  connectionState?: ConnectionState
}

const NAV_ITEMS = [
  { key: 'chat', label: 'Chat', icon: MessageSquare },
  { key: 'history', label: 'History', icon: History },
  { key: 'reminders', label: 'Reminders', icon: Bell },
  { key: 'memory', label: 'Memory', icon: Brain },
  { key: 'models', label: 'Models', icon: Cpu },
  { key: 'config', label: 'Settings', icon: Settings },
]

const CONNECTION = {
  online: { label: 'Connected', dot: 'bg-success' },
  connecting: { label: 'Connecting…', dot: 'bg-accent' },
  offline: { label: 'Offline', dot: 'bg-danger' },
}

const COLLAPSED_KEY = 'casper.sidebarCollapsed'

/** Side navigation on wide screens, a top bar on narrow ones. */
export function Sidebar({ active, onNavigate, onNewChat, connectionState = 'online' }: SidebarProps) {
  const connection = CONNECTION[connectionState]
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSED_KEY) === 'true')
  const toggleLabel = collapsed ? 'Expand sidebar' : 'Collapse sidebar'
  const ToggleIcon = collapsed ? PanelLeftOpen : PanelLeftClose
  const labelClass = collapsed ? 'hidden' : 'hidden md:inline'

  const toggle = () => {
    localStorage.setItem(COLLAPSED_KEY, String(!collapsed))
    setCollapsed(!collapsed)
  }

  const itemClass =
    'pressable flex h-11 w-11 min-w-0 items-center justify-center gap-3 rounded-lg text-[14px] md:h-9 md:w-full md:justify-start md:px-[9px]'
  const idleClass = 'text-muted hover:bg-foreground/5 hover:text-foreground'
  return (
    <aside
      className={`smoked flex shrink-0 items-center gap-2 overflow-hidden whitespace-nowrap border-b border-line px-3 py-2 transition-[width] duration-200 ease-[var(--ease-out)] motion-reduce:transition-none md:flex-col md:items-stretch md:gap-6 md:border-b-0 md:border-r md:px-3 md:py-5 ${
        collapsed ? 'md:w-[61px]' : 'md:w-60'
      }`}
    >
      <div className="flex items-center gap-2.5 px-1 md:px-1.5">
        <Ghost className="h-7 w-6 shrink-0" />
        <span className={`font-display text-[20px] leading-none max-sm:hidden ${collapsed ? 'md:hidden' : ''}`}>Casper</span>
      </div>

      <nav aria-label="Main" className="ml-auto flex min-w-0 gap-1 md:ml-0 md:flex-col md:gap-0.5">
        <button type="button" onClick={onNewChat} aria-label="New chat" title="New chat" className={`${itemClass} ${idleClass} md:mb-3`}>
          <SquarePen size={18} strokeWidth={1.8} className="shrink-0" />
          <span className={labelClass}>New chat</span>
        </button>
        {NAV_ITEMS.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            onClick={() => onNavigate(key)}
            aria-label={label}
            aria-current={active === key ? 'page' : undefined}
            title={label}
            className={`${itemClass} ${active === key ? 'bg-foreground/10 text-foreground' : idleClass}`}
          >
            <Icon size={18} strokeWidth={1.8} className={`shrink-0 ${active === key ? 'text-accent' : ''}`} />
            <span className={labelClass}>{label}</span>
          </button>
        ))}
      </nav>

      <button
        type="button"
        onClick={toggle}
        aria-label={toggleLabel}
        aria-expanded={!collapsed}
        title={toggleLabel}
        className="pressable hidden h-9 w-full items-center gap-3 rounded-lg px-[9px] text-[14px] text-muted hover:bg-foreground/5 hover:text-foreground md:mt-auto md:flex"
      >
        <ToggleIcon size={18} strokeWidth={1.8} className="shrink-0" />
        <span className={labelClass}>Collapse</span>
      </button>

      <p className="flex items-center gap-2.5 px-1 text-[13px] text-muted md:-mt-3 md:h-5 md:px-3.5" title={connection.label}>
        <span className={`h-2 w-2 shrink-0 rounded-full ${connection.dot}`} />
        <span className={collapsed ? 'sr-only' : 'sr-only md:not-sr-only'} data-testid="connection-state">{connection.label}</span>
      </p>
    </aside>
  )
}
