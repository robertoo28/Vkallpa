const stateDefaults = {
  empty: {
    label: 'Aucune donnée',
    title: 'Aucune information disponible',
  },
  error: {
    label: 'Erreur',
    title: "Impossible de terminer l'opération",
  },
  loading: {
    label: 'Chargement',
    title: 'Chargement des informations',
  },
  success: {
    label: 'Terminé',
    title: 'Opération terminée',
  },
  warning: {
    label: 'Attention',
    title: 'Vérifiez ces informations',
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
  title = 'Aucun élément à afficher',
}) => (
  <PageState action={action} message={message} title={title} variant="empty" />
)

const LoadingState = ({ message = '', title = 'Chargement des informations' }) => (
  <PageState message={message} title={title} variant="loading" />
)

export { EmptyState, FeedbackMessage, LoadingState, PageState }
