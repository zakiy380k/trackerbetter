import { motion, useReducedMotion } from 'motion/react'

import {
  Flame,
  Users,
  BarChart3,
  UserRound,
} from 'lucide-react'


export type Tab =
  | 'streaks'
  | 'friends'
  | 'statistics'
  | 'profile'


interface BottomNavProps {
  activeTab: Tab
  onChange: (tab: Tab) => void
}


const tabs = [
  { id: 'streaks', label: 'Огоньки', icon: Flame },
  { id: 'friends', label: 'Друзья', icon: Users },
  { id: 'statistics', label: 'Статистика', icon: BarChart3 },
  { id: 'profile', label: 'Профиль', icon: UserRound },
] as const


function BottomNav({
  activeTab,
  onChange,
}: BottomNavProps) {

  const reduceMotion = useReducedMotion()

  return (
    <nav className="bottom-nav">

      {tabs.map(tab => (

        <button
          type="button"
          key={tab.id}
          className={
            `nav-item ${activeTab === tab.id ? 'active' : ''}`
          }
          aria-current={
            activeTab === tab.id ? 'page' : undefined
          }
          onClick={() => onChange(tab.id)}
        >

          {activeTab === tab.id && (
            <motion.span
              layoutId={
                reduceMotion ? undefined : 'active-tab-glass'
              }
              className="nav-indicator"
              transition={{
                type: 'spring',
                stiffness: 400,
                damping: 30,
              }}
            />
          )}

          <tab.icon size={23} strokeWidth={1.8} />

          <span>{tab.label}</span>

        </button>

      ))}

    </nav>
  )
}

export default BottomNav