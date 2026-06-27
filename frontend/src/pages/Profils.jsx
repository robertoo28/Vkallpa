import { useEffect, useState } from 'react'
import Plot from 'react-plotly.js'
import { apiFetch } from '../api/client.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'
import { FeedbackMessage } from '../components/PageState.jsx'

const buildProfilesPath = ({ building, endDate, startDate }) => {
  const params = new URLSearchParams({
    building,
    end_date: endDate,
    start_date: startDate,
  })

  return `/profils?${params.toString()}`
}

const getUniqueValues = (items, key) => {
  return Array.from(new Set(items.map((item) => item[key])))
}

const Profils = () => {
  const [buildings, setBuildings] = useState([])
  const [building, setBuilding] = useState('')
  const [range, setRange] = useState(null)
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [data, setData] = useState(null)
  const [dataLoading, setDataLoading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    apiFetch('/buildings')
      .then((res) => {
        setBuildings(res.items)
        if (res.items.length) {
          setBuilding(res.items[0].id)
        }
      })
      .catch(() => setError('Impossible de charger les bâtiments.'))
  }, [])

  useEffect(() => {
    if (!building) return
    apiFetch(`/buildings/${encodeURIComponent(building)}/range`)
      .then((res) => {
        setRange(res)
        setStartDate(res.min_date)
        setEndDate(res.max_date)
      })
      .catch(() => setError('Impossible de charger la période.'))
  }, [building])

  useEffect(() => {
    if (!building || !startDate || !endDate) return
    const controller = new AbortController()
    let isCurrent = true

    const loadData = async () => {
      setDataLoading(true)
      setError(null)

      try {
        const res = await apiFetch(
          buildProfilesPath({ building, endDate, startDate }),
          { signal: controller.signal },
        )
        if (isCurrent) {
          setData(res)
        }
      } catch (err) {
        if (isCurrent && err.name !== 'AbortError') {
          setError('Impossible de charger les profils.')
        }
      } finally {
        if (isCurrent) {
          setDataLoading(false)
        }
      }
    }

    loadData()

    return () => {
      isCurrent = false
      controller.abort()
    }
  }, [building, startDate, endDate])

  if (error) {
    return <FeedbackMessage variant="error">{error}</FeedbackMessage>
  }

  const daily = data?.profiles?.daily_profile || []
  const weeklyMonth = data?.profiles?.weekly_month_profile || []
  const monthlyYear = data?.profiles?.monthly_year_profile || []
  const chartPending = dataLoading || !data

  return (
    <div className="page">
      <section className="panel filters">
        <div>
          <label>Bâtiment</label>
          <select value={building} onChange={(e) => setBuilding(e.target.value)}>
            {buildings.map((buildingItem) => (
              <option key={buildingItem.id} value={buildingItem.id}>
                {buildingItem.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label>Début</label>
          <input
            type="date"
            value={startDate}
            min={range?.min_date || ''}
            max={range?.max_date || ''}
            onChange={(e) => setStartDate(e.target.value)}
          />
        </div>
        <div>
          <label>Fin</label>
          <input
            type="date"
            value={endDate}
            min={range?.min_date || ''}
            max={range?.max_date || ''}
            onChange={(e) => setEndDate(e.target.value)}
          />
        </div>
      </section>

      <section className="panel">
        <h3>Profil énergétique 24h</h3>
        {chartPending ? (
          <ChartSkeleton height={420} />
        ) : (
          <Plot
            data={getUniqueValues(daily, 'Jour_Semaine').map((day) => ({
              type: 'scatter',
              mode: 'lines+markers',
              name: day,
              x: daily
                .filter((item) => item.Jour_Semaine === day)
                .map((item) => item.Heure),
              y: daily
                .filter((item) => item.Jour_Semaine === day)
                .map((item) => item.Energie_periode_kWh),
            }))}
            layout={{
              height: 420,
              margin: { l: 50, r: 20, t: 10, b: 40 },
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              font: { color: '#0c323c' },
            }}
            config={{ displayModeBar: false }}
            style={{ width: '100%' }}
          />
        )}
      </section>

      <section className="grid-2">
        <div className="panel">
          <h3>Profil hebdomadaire par mois</h3>
          {chartPending ? (
            <ChartSkeleton height={360} />
          ) : (
            <Plot
              data={getUniqueValues(weeklyMonth, 'Mois').map((month) => ({
                type: 'scatter',
                mode: 'lines+markers',
                name: month,
                x: weeklyMonth
                  .filter((item) => item.Mois === month)
                  .map((item) => item.Jour_Semaine),
                y: weeklyMonth
                  .filter((item) => item.Mois === month)
                  .map((item) => item.Energie_periode_kWh),
              }))}
              layout={{
                height: 360,
                margin: { l: 50, r: 20, t: 10, b: 40 },
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
              }}
              config={{ displayModeBar: false }}
              style={{ width: '100%' }}
            />
          )}
        </div>
        <div className="panel">
          <h3>Profil mensuel par année</h3>
          {chartPending ? (
            <ChartSkeleton height={360} />
          ) : (
            <Plot
              data={getUniqueValues(monthlyYear, 'Annee').map((year) => ({
                type: 'scatter',
                mode: 'lines+markers',
                name: year,
                x: monthlyYear
                  .filter((item) => item.Annee === year)
                  .map((item) => item.Mois),
                y: monthlyYear
                  .filter((item) => item.Annee === year)
                  .map((item) => item.Energie_periode_kWh),
              }))}
              layout={{
                height: 360,
                margin: { l: 50, r: 20, t: 10, b: 40 },
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
              }}
              config={{ displayModeBar: false }}
              style={{ width: '100%' }}
            />
          )}
        </div>
      </section>
    </div>
  )
}

export default Profils
