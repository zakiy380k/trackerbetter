import GlassSwitch from '../components/GlassSwitch'

import type {
  UserProfile,
  SocialSettings,
  SettingKey,
} from '../types/profile'

interface ProfilePageProps {
  user: UserProfile
  settings: SocialSettings
  onChange: (key: SettingKey, enabled: boolean) => void
}

function ProfilePage({
  user,
  settings,
  onChange,
}: ProfilePageProps) {
  return (
    <section className="profile-page">

      <h2>Профиль</h2>

      <div className="glass-panel profile-header">

        <div className="profile-avatar">
          {user.first_name[0]}
        </div>

        <h2>{user.first_name}</h2>

        {user.username && (
          <p className="muted">@{user.username}</p>
        )}

        <p className="muted">
          Telegram ID: {user.id}
        </p>

        <span className="business-status">
          {user.business_configured
            ? '✓ Business настроен'
            : 'Business не настроен'}
        </span>

      </div>

      <h3>Конфиденциальность</h3>

      <div className="glass-panel">

        <div className="setting-row">
          <div>
            <strong>Огоньки</strong>
            <p className="muted">
              Участие в совместных сериях
            </p>
          </div>

          <GlassSwitch
            label="Огоньки"
            enabled={settings.streaks_enabled}
            onChange={value =>
              onChange('streaks_enabled', value)
            }
          />
        </div>

        <div className="setting-row">
          <div>
            <strong>Статистика</strong>
            <p className="muted">
              Сбор данных для итогов года
            </p>
          </div>

          <GlassSwitch
            label="Статистика"
            enabled={settings.analytics_enabled}
            onChange={value =>
              onChange('analytics_enabled', value)
            }
          />
        </div>

      </div>

      <div className="glass-panel">
        <h3>Конфиденциальность данных</h3>
        <p className="muted">
          Для огоньков сохраняются только дневные
          отметки активности, для статистики —
          агрегированные счётчики.
        </p>
      </div>

    </section>
  )
}

export default ProfilePage