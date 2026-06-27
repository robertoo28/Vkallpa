import { useEffect, useMemo, useState } from 'react'
import Plot from 'react-plotly.js'
import { apiFetch } from '../api/client.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'
import { FeedbackMessage } from '../components/PageState.jsx'

const TABS = [
  { key: 'graphs', label: 'Graphiques' },
  { key: 'heatmap', label: 'Heatmap' },
  { key: 'calendar', label: 'Calendar' },
  { key: 'boxplots', label: 'Boxplots' },
]

const buildMonitoringPath = ({
  aggregation,
  metric,
  query,
  showVacances,
  tab,
}) => {
  if (tab === 'graphs') {
    const params = new URLSearchParams(query)
    params.set('metric', metric)
    params.set('aggregation', aggregation)
    params.set('show_vacances', showVacances)

    return `/monitoring/graphs?${params.toString()}`
  }

  return `/monitoring/${tab}?${query}`
}

const getLoadError = (tab) => {
  const messages = {
    boxplots: 'Impossible de charger les boxplots.',
    calendar: 'Impossible de charger le calendar.',
    graphs: 'Impossible de charger les graphiques.',
    heatmap: 'Impossible de charger la heatmap.',
  }

  return messages[tab]
}

const Monitoring = () => {
  const [buildings, setBuildings] = useState([])
  const [building, setBuilding] = useState('')
  const [range, setRange] = useState(null)
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [metric, setMetric] = useState('Energie')
  const [aggregation, setAggregation] = useState('Jour')
  const [showVacances, setShowVacances] = useState(true)
  const [tab, setTab] = useState('graphs')

  const [graphs, setGraphs] = useState(null)
  const [heatmap, setHeatmap] = useState(null)
  const [calendar, setCalendar] = useState(null)
  const [boxplots, setBoxplots] = useState(null)
  const [loadingTab, setLoadingTab] = useState(null)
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

  const query = useMemo(() => {
    if (!building || !startDate || !endDate) return null

    const params = new URLSearchParams({
      building,
      end_date: endDate,
      start_date: startDate,
    })

    return params.toString()
  }, [building, startDate, endDate])

  const activePath = useMemo(() => {
    if (!query) return null

    return buildMonitoringPath({
      aggregation,
      metric,
      query,
      showVacances,
      tab,
    })
  }, [aggregation, metric, query, showVacances, tab])

  useEffect(() => {
    if (!activePath) return
    const controller = new AbortController()
    let isCurrent = true

    const loadActiveTab = async () => {
      setLoadingTab(tab)
      setError(null)

      try {
        const res = await apiFetch(activePath, { signal: controller.signal })
        if (!isCurrent) return

        if (tab === 'graphs') setGraphs(res)
        if (tab === 'heatmap') setHeatmap(res)
        if (tab === 'calendar') setCalendar(res)
        if (tab === 'boxplots') setBoxplots(res)
      } catch (err) {
        if (isCurrent && err.name !== 'AbortError') {
          setError(getLoadError(tab))
        }
      } finally {
        if (isCurrent) {
          setLoadingTab(null)
        }
      }
    }

    loadActiveTab()

    return () => {
      isCurrent = false
      controller.abort()
    }
  }, [activePath, tab])

  const graphsPending = loadingTab === 'graphs' || !graphs
  const heatmapPending = loadingTab === 'heatmap' || !heatmap
  const calendarPending = loadingTab === 'calendar' || !calendar
  const boxplotsPending = loadingTab === 'boxplots' || !boxplots

  return (
    <div className="page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}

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
        <div>
          <label>Mesure</label>
          <select value={metric} onChange={(e) => setMetric(e.target.value)}>
            <option value="Energie">Energie</option>
            <option value="Puissance">Puissance</option>
          </select>
        </div>
        <div>
          <label>Agrégation</label>
          <select
            value={aggregation}
            onChange={(e) => setAggregation(e.target.value)}
          >
            <option value="Heure">Heure</option>
            <option value="Jour">Jour</option>
            <option value="Semaine">Semaine</option>
            <option value="Mois">Mois</option>
            <option value="Annee">Annee</option>
          </select>
        </div>
        <div className="toggle">
          <label>Afficher vacances</label>
          <input
            type="checkbox"
            checked={showVacances}
            onChange={(e) => setShowVacances(e.target.checked)}
          />
        </div>
      </section>

      <section className="tabs">
        {TABS.map((tabItem) => (
          <button
            key={tabItem.key}
            className={tab === tabItem.key ? 'active' : ''}
            onClick={() => setTab(tabItem.key)}
          >
            {tabItem.label}
          </button>
        ))}
      </section>

      {tab === 'graphs' && (
        <section className="panel">
          <h3>Analyse temporelle</h3>
          {graphsPending ? (
            <ChartSkeleton height={420} />
          ) : (
            <Plot
              data={[
                {
                  type: 'scatter',
                  mode: 'lines',
                  x: graphs.series.map((point) => point.timestamp),
                  y: graphs.series.map((point) => point.value),
                  line: { color: '#1f77b4', width: 3 },
                },
              ]}
              layout={{
                height: 420,
                margin: { l: 50, r: 20, t: 10, b: 40 },
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
                shapes: (graphs.vacances || []).map((vacance) => ({
                  type: 'rect',
                  x0: vacance.start,
                  x1: vacance.end,
                  y0: 0,
                  y1: 1,
                  yref: 'paper',
                  fillcolor: 'rgba(255,0,0,0.1)',
                  line: { width: 0 },
                })),
              }}
              config={{ displayModeBar: false }}
              style={{ width: '100%' }}
            />
          )}
        </section>
      )}

      {tab === 'heatmap' && (
        <section className="panel">
          <h3>Heatmap temporelle</h3>
          {heatmapPending ? (
            <ChartSkeleton height={420} />
          ) : (
            <Plot
              data={[
                {
                  type: 'heatmap',
                  z: heatmap.values,
                  x: heatmap.hours,
                  y: heatmap.days,
                  colorscale: 'Viridis',
                },
              ]}
              layout={{
                height: 420,
                margin: { l: 80, r: 20, t: 10, b: 40 },
                paper_bgcolor: 'transparent',
                plot_bgcolor: 'transparent',
                font: { color: '#0c323c' },
              }}
              config={{ displayModeBar: false }}
              style={{ width: '100%' }}
            />
          )}
        </section>
      )}

      {tab === 'calendar' && (
        <section className="panel">
          <h3>Distribution journalière</h3>
          {calendarPending ? (
            <ChartSkeleton height={420} />
          ) : (
            <>
              <Plot
                data={[
                  {
                    type: 'scatter',
                    mode: 'markers',
                    x: calendar.daily.map((day) => day.date),
                    y: calendar.daily.map((day) => day.value),
                    marker: {
                      color: calendar.daily.map((day) => day.value),
                      colorscale: 'Viridis',
                      size: 10,
                    },
                  },
                ]}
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
              <div className="stats-row">
                <div>Jours analysés: {calendar.stats.days}</div>
                <div>Moyenne: {calendar.stats.mean.toFixed(1)} kWh</div>
                <div>Max: {calendar.stats.max.toFixed(1)} kWh</div>
                <div>Min: {calendar.stats.min.toFixed(1)} kWh</div>
              </div>
            </>
          )}
        </section>
      )}

      {tab === 'boxplots' && (
        <section className="panel">
          <h3>Distribution par jour de semaine</h3>
          {boxplotsPending ? (
            <ChartSkeleton height={420} />
          ) : (
            <Plot
              data={boxplots.days_order.map((day) => ({
                type: 'box',
                y: boxplots.series[day],
                name: day,
                boxpoints: false,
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
      )}
    </div>
  )
}

export default Monitoring
