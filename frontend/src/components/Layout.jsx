import { useEffect, useState } from 'react'
import { Outlet } from 'react-router-dom'

import { apiFetch } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { getRoleLabel, hasModuleAccess } from '../navigation.js'
import Sidebar from './Sidebar.jsx'

const Layout = () => {
  const { user } = useAuth()
  const [notificationCount, setNotificationCount] = useState(0)

  useEffect(() => {
    let cancelled = false

    const loadNotificationSummary = async () => {
      if (!user || !hasModuleAccess(user, 'alerts')) {
        await Promise.resolve()
        if (!cancelled) setNotificationCount(0)
        return
      }

      try {
        const response = await apiFetch('/notifications/summary')
        if (!cancelled) setNotificationCount(response.unread_count || 0)
      } catch {
        if (!cancelled) setNotificationCount(0)
      }
    }

    loadNotificationSummary()
    const intervalId = window.setInterval(loadNotificationSummary, 30000)
    return () => {
      cancelled = true
      window.clearInterval(intervalId)
    }
  }, [user])

  return (
    <div className="app-shell">
      <Sidebar notificationCount={notificationCount} />
      <main className="app-main">
        <div className="app-header">
          <div>
            <p className="app-eyebrow">V-Kallpa APP</p>
            <h1 className="app-title">Energy Monitoring & Analytics</h1>
          </div>
          <div className="app-header-meta">
            <div className="app-chip app-chip-muted">{user?.company?.name || 'Vkallpa Core'}</div>
            <div className="app-user-card">
              <strong>{user?.full_name}</strong>
              <span>{getRoleLabel(user?.role)}</span>
            </div>
          </div>
        </div>
        <div className="app-content">
          <Outlet />
        </div>
      </main>
    </div>
  )
}

export default Layout
