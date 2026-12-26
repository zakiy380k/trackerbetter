import Flame from './Flame'
import type { Streak } from '../types/streak'

interface StreakCardProps {
  streak: Streak
  onOpen: () => void
}

function StreakCard({ streak, onOpen }: StreakCardProps) {
  const name = streak.peer_name ?? 'Друг'

  return (
    <article className="friend-card" onClick={onOpen}>
      <div className="friend-header">

        <div className="friend-avatar">
          {name[0]}
        </div>

        <div className="friend-info">
          <strong>{name}</strong>
          <span>
            Рекорд: {streak.best_streak} дн.
          </span>
        </div>

        <div className="friend-streak">
          {streak.flame_visible && (
            <Flame
              days={streak.current_streak}
              size={45}
            />
          )}

          <strong>{streak.current_streak}</strong>
        </div>

      </div>

      <div className="activity-row">

        <span className={
          streak.my_activity_today
            ? 'activity done'
            : 'activity'
        }>
          {streak.my_activity_today ? '✓' : '○'} Ты
        </span>

        <span className={
          streak.peer_activity_today
            ? 'activity done'
            : 'activity'
        }>
          {streak.peer_activity_today ? '✓' : '○'} Друг
        </span>

      </div>
      <button
        className="details-button"
        onClick={onOpen}
        >
            Подробнее →
        </button>
    </article>
  )
}

export default StreakCard