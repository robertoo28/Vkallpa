import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

import { useAuth } from './auth/useAuth.js'
import Layout from './components/Layout.jsx'
import { LoadingState } from './components/PageState.jsx'
import Accueil from './pages/Accueil.jsx'
import Alerts from './pages/Alerts.jsx'
import Anomalies from './pages/Anomalies.jsx'
import Batiments from './pages/Batiments.jsx'
import Carbone from './pages/Carbone.jsx'
import CompaniesAdmin from './pages/CompaniesAdmin.jsx'
import ComparaisonPeriode from './pages/ComparaisonPeriode.jsx'
import ComparaisonPuissance from './pages/ComparaisonPuissance.jsx'
import DashboardMulti from './pages/DashboardMulti.jsx'
import DataSourcesAdmin from './pages/DataSourcesAdmin.jsx'
import Login from './pages/Login.jsx'
import Meteo from './pages/Meteo.jsx'
import Monitoring from './pages/Monitoring.jsx'
import Nilm from './pages/Nilm.jsx'
import Prediction from './pages/Prediction.jsx'
import Profils from './pages/Profils.jsx'
import Puissance from './pages/Puissance.jsx'
import Reports from './pages/Reports.jsx'
import Stub from './pages/Stub.jsx'
import TenantConfigAdmin from './pages/TenantConfigAdmin.jsx'
import UsersAdmin from './pages/UsersAdmin.jsx'
import { getDefaultPath, hasModuleAccess, hasRoleAccess } from './navigation.js'

const LoadingScreen = () => (
  <div className="loading-page">
    <LoadingState
      message="Validation du profil et des permissions."
      title="Chargement de la session"
    />
  </div>
)

const PrivateRoute = ({ allowedRoles = [], moduleKey = null, children }) => {
  const { user, loading } = useAuth()

  if (loading) {
    return <LoadingScreen />
  }

  if (!user) {
    return <Navigate to="/login" replace />
  }

  if (!hasRoleAccess(user, allowedRoles)) {
    return <Navigate to={getDefaultPath(user)} replace />
  }

  if (moduleKey && !hasModuleAccess(user, moduleKey)) {
    return <Navigate to={getDefaultPath(user)} replace />
  }

  return children
}

const AppRoutes = () => {
  const { user } = useAuth()
  const defaultPath = getDefaultPath(user)

  return (
    <Routes>
      <Route path="/login" element={user ? <Navigate to={defaultPath} replace /> : <Login />} />
      <Route path="/login/oauth/callback/:provider" element={<Login />} />
      <Route
        path="/"
        element={
          <PrivateRoute>
            <Layout />
          </PrivateRoute>
        }
      >
        <Route index element={<Navigate to={defaultPath} replace />} />
        <Route
          path="accueil"
          element={
            <PrivateRoute moduleKey="accueil">
              <Accueil />
            </PrivateRoute>
          }
        />
        <Route
          path="parc-immobilier"
          element={
            <PrivateRoute moduleKey="parc-immobilier">
              <DashboardMulti />
            </PrivateRoute>
          }
        />
        <Route
          path="monitoring"
          element={
            <PrivateRoute moduleKey="monitoring">
              <Monitoring />
            </PrivateRoute>
          }
        />
        <Route
          path="profils"
          element={
            <PrivateRoute moduleKey="profils">
              <Profils />
            </PrivateRoute>
          }
        />
        <Route
          path="puissance-max"
          element={
            <PrivateRoute moduleKey="puissance-max">
              <Puissance />
            </PrivateRoute>
          }
        />
        <Route
          path="comparaison-puissance"
          element={
            <PrivateRoute moduleKey="comparaison-puissance">
              <ComparaisonPuissance />
            </PrivateRoute>
          }
        />
        <Route
          path="comparaison-periode"
          element={
            <PrivateRoute moduleKey="comparaison-periode">
              <ComparaisonPeriode />
            </PrivateRoute>
          }
        />
        <Route
          path="comparatif-batiments"
          element={
            <PrivateRoute moduleKey="comparatif-batiments">
              <Batiments />
            </PrivateRoute>
          }
        />
        <Route
          path="nilm"
          element={
            <PrivateRoute moduleKey="nilm">
              <Nilm />
            </PrivateRoute>
          }
        />
        <Route
          path="meteo"
          element={
            <PrivateRoute moduleKey="meteo">
              <Meteo />
            </PrivateRoute>
          }
        />
        <Route
          path="carbone"
          element={
            <PrivateRoute moduleKey="carbone">
              <Carbone />
            </PrivateRoute>
          }
        />
        <Route
          path="autoconsommation"
          element={
            <PrivateRoute moduleKey="autoconsommation">
              <Stub title="Autoconsommation" />
            </PrivateRoute>
          }
        />
        <Route
          path="changepoints"
          element={
            <PrivateRoute moduleKey="changepoints">
              <Stub title="Changepoints" />
            </PrivateRoute>
          }
        />
        <Route
          path="anomalies"
          element={
            <PrivateRoute moduleKey="anomalies">
              <Anomalies />
            </PrivateRoute>
          }
        />
        <Route
          path="alerts"
          element={
            <PrivateRoute moduleKey="alerts">
              <Alerts />
            </PrivateRoute>
          }
        />
        <Route
          path="reports"
          element={
            <PrivateRoute moduleKey="reports">
              <Reports />
            </PrivateRoute>
          }
        />
        <Route
          path="prediction"
          element={
            <PrivateRoute moduleKey="prediction">
              <Prediction />
            </PrivateRoute>
          }
        />
        <Route
          path="admin/users"
          element={
            <PrivateRoute
              allowedRoles={['vkallpa_admin', 'company_admin']}
              moduleKey="admin-users"
            >
              <UsersAdmin />
            </PrivateRoute>
          }
        />
        <Route
          path="admin/companies"
          element={
            <PrivateRoute
              allowedRoles={['vkallpa_admin']}
              moduleKey="admin-companies"
            >
              <CompaniesAdmin />
            </PrivateRoute>
          }
        />
        <Route
          path="admin/tenant-config"
          element={
            <PrivateRoute
              allowedRoles={['vkallpa_admin', 'company_admin']}
              moduleKey="tenant-settings"
            >
              <TenantConfigAdmin />
            </PrivateRoute>
          }
        />
        <Route
          path="admin/data-sources"
          element={
            <PrivateRoute
              allowedRoles={['vkallpa_admin', 'company_admin']}
              moduleKey="data-sources"
            >
              <DataSourcesAdmin />
            </PrivateRoute>
          }
        />
      </Route>
      <Route path="*" element={<Navigate to={user ? defaultPath : '/login'} replace />} />
    </Routes>
  )
}

function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  )
}

export default App
