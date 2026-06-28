const stateDefaults = {
  empty: {
    label: 'Sin datos',
    title: 'No hay informacion disponible',
  },
  error: {
    label: 'Error',
    title: 'No se pudo completar la operacion',
  },
  loading: {
    label: 'Cargando',
    title: 'Cargando informacion',
  },
  success: {
    label: 'Listo',
    title: 'Operacion completada',
  },
  warning: {
    label: 'Atencion',
    title: 'Revisa esta informacion',
  },
}

const resolveState = (variant) => stateDefaults[variant] || stateDefaults.empty

const PageState = ({
  action = null,
  compact = false,
  message = '',
  title = '',
  variant = 'empty',
}) => {
  const state = resolveState(variant)
  const resolvedTitle = title || state.title

  return (
    <div
      aria-live={variant === 'loading' ? 'polite' : undefined}
      className={`state-panel ${variant}${compact ? ' compact' : ''}`}
      role={variant === 'loading' ? 'status' : undefined}
    >
      <span className="state-indicator" aria-hidden="true" />
      <div className="state-copy">
        <span className="state-label">{state.label}</span>
        <strong>{resolvedTitle}</strong>
        {message && <p>{message}</p>}
      </div>
      {action}
    </div>
  )
}

const FeedbackMessage = ({ children, variant = 'error' }) => (
  <PageState compact message={children} title="" variant={variant} />
)

const EmptyState = ({
  action = null,
  message = '',
  title = 'No hay registros para mostrar',
}) => (
  <PageState action={action} message={message} title={title} variant="empty" />
)

const LoadingState = ({ message = '', title = 'Cargando informacion' }) => (
  <PageState message={message} title={title} variant="loading" />
)

export { EmptyState, FeedbackMessage, LoadingState, PageState }
