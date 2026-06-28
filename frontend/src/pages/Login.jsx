import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'

import { confirmPasswordReset, requestPasswordReset } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import logo from '../assets/V-Kallpa.png'
import { getDefaultPath } from '../navigation.js'

const loadNoOAuthProviders = async () => []

const rejectUnavailableOAuth = async () => {
  throw new Error('OAuth unavailable')
}

const Login = () => {
  const navigate = useNavigate()
  const { provider: callbackProvider } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const {
    beginOAuthLogin = rejectUnavailableOAuth,
    finishOAuthLogin = rejectUnavailableOAuth,
    loadOAuthProviders = loadNoOAuthProviders,
    login,
    user,
  } = useAuth()
  const initialResetToken = searchParams.get('reset_token') || ''
  const [mode, setMode] = useState(
    callbackProvider ? 'oauth' : initialResetToken ? 'reset' : 'login',
  )
  const [email, setEmail] = useState('admin')
  const [password, setPassword] = useState('admin')
  const [resetToken, setResetToken] = useState(initialResetToken)
  const [resetPassword, setResetPassword] = useState('')
  const [resetPasswordConfirm, setResetPasswordConfirm] = useState('')
  const [oauthProviders, setOauthProviders] = useState([])
  const [oauthLoadingProvider, setOauthLoadingProvider] = useState(null)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [loading, setLoading] = useState(false)
  const oauthCallbackHandled = useRef(null)

  const buildOAuthRedirectUri = (provider) => {
    return `${window.location.origin}/login/oauth/callback/${provider}`
  }

  const resetFeedback = useCallback(() => {
    setError(null)
    setNotice(null)
  }, [])

  useEffect(() => {
    if (user && !callbackProvider) {
      navigate(getDefaultPath(user), { replace: true })
    }
  }, [callbackProvider, navigate, user])

  useEffect(() => {
    let active = true

    const loadProviders = async () => {
      try {
        const providers = await loadOAuthProviders()
        if (active) {
          setOauthProviders(providers)
        }
      } catch {
        if (active) {
          setOauthProviders([])
        }
      }
    }

    loadProviders()

    return () => {
      active = false
    }
  }, [loadOAuthProviders])

  useEffect(() => {
    if (!callbackProvider) {
      return
    }

    const callbackKey = `${callbackProvider}:${searchParams.toString()}`
    if (oauthCallbackHandled.current === callbackKey) {
      return
    }
    oauthCallbackHandled.current = callbackKey

    const code = searchParams.get('code')
    const state = searchParams.get('state')
    const providerError = searchParams.get('error')
    setMode('oauth')
    resetFeedback()

    if (providerError) {
      setError('Connexion OAuth annulee par le fournisseur.')
      return
    }
    if (!code || !state) {
      setError("La reponse OAuth n'est pas valide.")
      return
    }

    const completeCallback = async () => {
      setLoading(true)
      try {
        const profile = await finishOAuthLogin(callbackProvider, code, state)
        navigate(getDefaultPath(profile), { replace: true })
      } catch {
        setError('Connexion OAuth impossible pour ce compte.')
      } finally {
        setLoading(false)
      }
    }

    completeCallback()
  }, [callbackProvider, finishOAuthLogin, navigate, resetFeedback, searchParams])

  const handleSubmit = async (event) => {
    event.preventDefault()
    setLoading(true)
    resetFeedback()

    try {
      const profile = await login(email, password)
      navigate(getDefaultPath(profile), { replace: true })
    } catch {
      setError('Identifiants invalides ou serveur indisponible.')
    } finally {
      setLoading(false)
    }
  }

  const handleRequestReset = async (event) => {
    event.preventDefault()
    setLoading(true)
    resetFeedback()

    try {
      await requestPasswordReset(email)
      setNotice('Si le compte existe, nous enverrons les instructions de recuperation.')
    } catch {
      setError('Impossible de demander la recuperation.')
    } finally {
      setLoading(false)
    }
  }

  const handleOAuthStart = async (provider) => {
    setOauthLoadingProvider(provider.id)
    resetFeedback()

    try {
      const response = await beginOAuthLogin(
        provider.id,
        buildOAuthRedirectUri(provider.id),
      )
      window.location.assign(response.authorization_url)
    } catch {
      setError('Impossible de demarrer la connexion OAuth.')
      setOauthLoadingProvider(null)
    }
  }

  const handleConfirmReset = async (event) => {
    event.preventDefault()
    resetFeedback()

    if (!resetToken) {
      setError("Le lien de recuperation n'est pas valide.")
      return
    }

    if (resetPassword !== resetPasswordConfirm) {
      setError('Les mots de passe ne correspondent pas.')
      return
    }

    setLoading(true)

    try {
      await confirmPasswordReset(resetToken, resetPassword)
      setMode('login')
      setPassword('')
      setResetPassword('')
      setResetPasswordConfirm('')
      setResetToken('')
      setSearchParams({})
      setNotice('Mot de passe mis a jour correctement.')
    } catch {
      setError('Le jeton est invalide ou a expire.')
    } finally {
      setLoading(false)
    }
  }

  const showLogin = () => {
    setMode('login')
    resetFeedback()
  }

  const showResetRequest = () => {
    setMode('request')
    resetFeedback()
  }

  return (
    <div className="login-page">
      <div className="login-panel">
        <img src={logo} alt="V-Kallpa" className="login-logo" />
        <h1>Bienvenue</h1>
        <p>Accedez a la plateforme d'analytique energetique.</p>

        {mode === 'login' && (
          <form onSubmit={handleSubmit} className="login-form">
            {oauthProviders.length > 0 && (
              <div className="login-oauth-section">
                {oauthProviders.map((provider) => (
                  <button
                    key={provider.id}
                    className="login-oauth-button"
                    type="button"
                    disabled={loading || Boolean(oauthLoadingProvider)}
                    onClick={() => handleOAuthStart(provider)}
                  >
                    <span>{provider.label.slice(0, 1)}</span>
                    {oauthLoadingProvider === provider.id
                      ? 'Redirection...'
                      : `Continuer avec ${provider.label}`}
                  </button>
                ))}
                <div className="login-divider">
                  <span>ou</span>
                </div>
              </div>
            )}
            <label>
              Email
              <input
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@entreprise.com"
                autoComplete="email"
              />
            </label>
            <label>
              Mot de passe
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="admin"
                autoComplete="current-password"
              />
            </label>
            {error && <div className="login-error">{error}</div>}
            {notice && <div className="login-notice">{notice}</div>}
            <button type="submit" disabled={loading}>
              {loading ? 'Connexion...' : 'Se connecter'}
            </button>
            <button className="login-link-button" type="button" onClick={showResetRequest}>
              Mot de passe oublie
            </button>
          </form>
        )}

        {mode === 'oauth' && (
          <div className="login-form">
            {loading && <div className="login-notice">Validation OAuth...</div>}
            {error && <div className="login-error">{error}</div>}
            <button className="login-link-button" type="button" onClick={showLogin}>
              Retour a la connexion
            </button>
          </div>
        )}

        {mode === 'request' && (
          <form onSubmit={handleRequestReset} className="login-form">
            <label>
              Email
              <input
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@entreprise.com"
                autoComplete="email"
              />
            </label>
            {error && <div className="login-error">{error}</div>}
            {notice && <div className="login-notice">{notice}</div>}
            <button type="submit" disabled={loading}>
              {loading ? 'Envoi...' : 'Envoyer le lien'}
            </button>
            <button className="login-link-button" type="button" onClick={showLogin}>
              Retour a la connexion
            </button>
          </form>
        )}

        {mode === 'reset' && (
          <form onSubmit={handleConfirmReset} className="login-form">
            <label>
              Nouveau mot de passe
              <input
                type="password"
                value={resetPassword}
                onChange={(e) => setResetPassword(e.target.value)}
                autoComplete="new-password"
                minLength={4}
                required
              />
            </label>
            <label>
              Confirmer le mot de passe
              <input
                type="password"
                value={resetPasswordConfirm}
                onChange={(e) => setResetPasswordConfirm(e.target.value)}
                autoComplete="new-password"
                minLength={4}
                required
              />
            </label>
            {error && <div className="login-error">{error}</div>}
            {notice && <div className="login-notice">{notice}</div>}
            <button type="submit" disabled={loading}>
              {loading ? 'Enregistrement...' : 'Enregistrer le mot de passe'}
            </button>
            <button className="login-link-button" type="button" onClick={showLogin}>
              Retour a la connexion
            </button>
          </form>
        )}
      </div>
      <div className="login-splash">
        <div className="login-splash-card">
          <h2>Energie et performance</h2>
          <p>
            Visualisez la consommation, identifiez les anomalies et gerez vos batiments
            en temps reel.
          </p>
          <div className="login-splash-metric">
            <span>12%</span>
            <strong>Optimisation cible</strong>
          </div>
        </div>
      </div>
    </div>
  )
}

export default Login
