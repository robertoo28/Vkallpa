import { useCallback, useEffect, useMemo, useState } from 'react'

import {
  AUTH_CHANGED_EVENT,
  clearStoredSession,
  completeOAuthLogin,
  fetchCurrentUser,
  fetchOAuthProviders,
  getStoredToken,
  login as loginRequest,
  setStoredSession,
  startOAuthLogin,
} from '../api/client.js'
import { AuthContext } from './auth-context.js'

export const AuthProvider = ({ children }) => {
  const [token, setToken] = useState(() => getStoredToken())
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const handleAuthChanged = () => {
      setToken(getStoredToken())
    }

    window.addEventListener(AUTH_CHANGED_EVENT, handleAuthChanged)
    return () => window.removeEventListener(AUTH_CHANGED_EVENT, handleAuthChanged)
  }, [])

  useEffect(() => {
    let active = true

    const loadProfile = async () => {
      if (!token) {
        if (active) {
          setUser(null)
          setLoading(false)
        }
        return
      }

      try {
        const profile = await fetchCurrentUser()
        if (active) {
          setUser(profile)
        }
      } catch {
        if (active) {
          setUser(null)
        }
      } finally {
        if (active) {
          setLoading(false)
        }
      }
    }

    setLoading(true)
    loadProfile()

    return () => {
      active = false
    }
  }, [token])

  const login = useCallback(async (email, password) => {
    const response = await loginRequest(email, password)
    setStoredSession(response.access_token, response.refresh_token)
    setUser(response.user)
    return response.user
  }, [])

  const logout = useCallback(() => {
    clearStoredSession()
    setUser(null)
  }, [])

  const refreshUser = useCallback(async () => {
    const profile = await fetchCurrentUser()
    setUser(profile)
    return profile
  }, [])

  const loadOAuthProviders = useCallback(async () => {
    const response = await fetchOAuthProviders()
    return response.items || []
  }, [])

  const beginOAuthLogin = useCallback(async (provider, redirectUri) => {
    return startOAuthLogin(provider, redirectUri)
  }, [])

  const finishOAuthLogin = useCallback(async (provider, code, state) => {
    const response = await completeOAuthLogin(provider, code, state)
    setStoredSession(response.access_token, response.refresh_token)
    setUser(response.user)
    return response.user
  }, [])

  const value = useMemo(
    () => ({
      token,
      user,
      loading,
      login,
      logout,
      refreshUser,
      loadOAuthProviders,
      beginOAuthLogin,
      finishOAuthLogin,
    }),
    [
      token,
      user,
      loading,
      login,
      logout,
      refreshUser,
      loadOAuthProviders,
      beginOAuthLogin,
      finishOAuthLogin,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
