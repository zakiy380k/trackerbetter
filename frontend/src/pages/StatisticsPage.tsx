import {
  Image,
  Mic,
  Clock,
  CalendarDays,
} from 'lucide-react'

import ActivityChart from '../components/ActivityChart'
import type { Statistics } from '../types/statistics'

interface StatisticsPageProps {
  statistics: Statistics
}

const formatNumber = (value: number) =>
  value.toLocaleString('ru-RU')

function StatisticsPage({
  statistics,
}: StatisticsPageProps) {

  const total = statistics.sent + statistics.received

  const hours = Math.floor(
    statistics.voice_seconds / 3600
  )

  const minutes = Math.floor(
    statistics.voice_seconds % 3600 / 60
  )

  const items = [
    {
      label: 'Фотографии',
      value: formatNumber(statistics.photos),
      icon: Image,
      color: '#86d5ff',
    },
    {
      label: 'Голосовые',
      value: formatNumber(statistics.voice_messages),
      icon: Mic,
      color: '#b69aff',
    },
    {
      label: 'Время голосовых',
      value: `${hours} ч ${minutes} м`,
      icon: Clock,
      color: '#ffac75',
    },
    {
      label: 'Активные дни',
      value: statistics.active_days,
      icon: CalendarDays,
      color: '#4ade80',
    },
  ]

  if (!statistics.enabled) {
    return <p>Статистика отключена</p>
  }

  return (
    <section className="statistics-page">

      <h2>Статистика · {statistics.year}</h2>

      <div className="glass-panel stats-hero">

        <p className="muted">
          Сообщений за год
        </p>

        <h1>{formatNumber(total)}</h1>

        <div className="stats-grid">

          <div>
            <p className="muted">Отправлено</p>
            <strong>
              {formatNumber(statistics.sent)}
            </strong>
          </div>

          <div>
            <p className="muted">Получено</p>
            <strong>
              {formatNumber(statistics.received)}
            </strong>
          </div>

        </div>
      </div>

      <ActivityChart days={statistics.week} />

      <div className="stats-grid">

        {items.map(item => (
          <div
            className="glass-panel stat-tile"
            key={item.label}
          >
            <item.icon
              size={26}
              color={item.color}
            />

            <strong>{item.value}</strong>

            <span className="muted">
              {item.label}
            </span>
          </div>
        ))}

      </div>

    </section>
  )
}

export default StatisticsPage