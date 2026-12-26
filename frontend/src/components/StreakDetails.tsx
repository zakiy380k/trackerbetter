import Flame from '../components/Flame'
import type { Streak } from '../types/streak'

interface StreakDetailsProps {
  streak: Streak
  onBack: () => void
}

function StreakDetails({
  streak,
  onBack,
}: StreakDetailsProps) {

  const nextLevel = [3, 7, 30, 100, 365]
    .find(level => level > streak.current_streak)

  return (
    <section className="detail-page">

      <button
        className="back-button"
        onClick={onBack}
      >
        ← Все огоньки
      </button>

      <div className="streak-card">
        <h2>{streak.peer_name ?? 'Друг'}</h2>

        <Flame
          days={streak.current_streak}
          size={140}
        />

        <h1>{streak.current_streak} дн.</h1>

        <p>Рекорд: {streak.best_streak} дн.</p>
      </div>

      <div className="glass-panel">
        <h3>Активность сегодня</h3>

        <p>
          {streak.my_activity_today ? '✓' : '○'} Ты
        </p>

        <p>
          {streak.peer_activity_today ? '✓' : '○'} Друг
        </p>

        <p className="muted">
          {streak.today_completed
            ? 'Сегодняшний день засчитан'
            : 'Сегодняшний день ещё не засчитан'}
        </p>
      </div>

      <div className="glass-panel">
        <h3>Следующий уровень</h3>

        {nextLevel !== undefined ? (
          <>
            <progress
              value={streak.current_streak}
              max={nextLevel}
            />

            <p>
              {streak.current_streak} из {nextLevel} дней
            </p>
          </>
        ) : (
          <p>Все уровни открыты!</p>
        )}
      </div>

    </section>
  )
}

export default StreakDetails