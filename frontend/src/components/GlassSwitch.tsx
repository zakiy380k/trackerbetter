interface GlassSwitchProps {
  enabled: boolean
  label: string
  onChange: (enabled: boolean) => void
}

function GlassSwitch({
  enabled,
  label,
  onChange,
}: GlassSwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-label={label}
      aria-checked={enabled}
      className={
        `glass-switch ${enabled ? 'enabled' : ''}`
      }
      onClick={() => onChange(!enabled)}
    >
      <span className="switch-thumb" />
    </button>
  )
}

export default GlassSwitch