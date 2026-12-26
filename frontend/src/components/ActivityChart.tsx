import type { DailyStatistics } from '../types/statistics'

interface ActivityChartProps {
  days: DailyStatistics[]
}

function ActivityChart({ days }: ActivityChartProps) {
  const maximum = Math.max(
    1,
    ...days.map(day => day.sent + day.received)
  )

  return (
    <div className="glass-panel">

      <h3>Активность за 7 дней</h3>

      <div className="week-chart">

        {days.map(day => (
          <div
            className="chart-column"
            key={day.date}
          >
            <span className="chart-value">
              {day.sent + day.received}
            </span>

            <div
              className="chart-bars"
              role="img"
              aria-label={
                `Отправлено: ${day.sent}, получено: ${day.received}`
              }
            >
              <div
                className="bar-sent"
                style={{
                  height: `${day.sent / maximum * 100}%`,
                }}
              />

              <div
                className="bar-received"
                style={{
                  height: `${day.received / maximum * 100}%`,
                }}
              />
            </div>

            <span className="muted">
              {day.date.slice(8, 10)}
            </span>

          </div>
        ))}

      </div>

      <div className="chart-legend">
        <span>🟣 Отправлено</span>
        <span>🔵 Получено</span>
      </div>

    </div>
  )
}

export default ActivityChart