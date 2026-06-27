import { useEffect, useState } from 'react'
import Plot from 'react-plotly.js'
import { apiFetch } from '../api/client.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'
import { FeedbackMessage } from '../components/PageState.jsx'

const buildPuissancePath = ({ building, endDate, startDate }) => {
  const params = new URLSearchParams({
    building,
    end_date: endDate,
    start_date: startDate,
  })

  return `/puissance?${params.toString()}`
}

const Puissance = () => {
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
          buildPuissancePath({ building, endDate, startDate }),
          { signal: controller.signal },
        )
        if (isCurrent) {
          setData(res)
        }
      } catch (err) {
        if (isCurrent && err.name !== 'AbortError') {
          setError('Impossible de charger la puissance.')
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

  const dates = data?.daily?.map((day) => day.date) || []
  const values = data?.daily?.map((day) => day.puissance_max_kw) || []
  const threshold = data?.threshold_kw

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

      {data?.alerts?.count > 0 && (
        <section className="alert-banner">
          Dépassements de seuil détectés : {data.alerts.count} jours
        </section>
      )}

      <section className="panel">
        <h3>Puissance maximale journalière</h3>
        {dataLoading || !data ? (
          <ChartSkeleton height={420} />
        ) : (
          <Plot
            data={[
              {
                type: 'bar',
                x: dates,
                y: values,
                marker: {
                  color: values.map((value) =>
                    threshold && value > threshold ? '#ff4444' : '#1f77b4',
                  ),
                },
              },
            ]}
            layout={{
              height: 420,
              margin: { l: 50, r: 20, t: 10, b: 40 },
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              font: { color: '#0c323c' },
              shapes: threshold
                ? [
                    {
                      type: 'line',
                      x0: 0,
                      x1: 1,
                      xref: 'paper',
                      y0: threshold,
                      y1: threshold,
                      line: { color: 'red', dash: 'dash' },
                    },
                  ]
                : [],
            }}
            config={{ displayModeBar: false }}
            style={{ width: '100%' }}
          />
        )}
      </section>

      {data && (
        <section className="kpi-grid">
          <div className="kpi">
            <p>Puissance moyenne</p>
            <strong>{data.stats.avg_power_kw.toFixed(2)} kW</strong>
          </div>
          <div className="kpi">
            <p>Puissance maximale</p>
            <strong>{data.stats.max_power_kw.toFixed(2)} kW</strong>
          </div>
          <div className="kpi">
            <p>Heure de pic fréquente</p>
            <strong>{data.stats.most_common_peak_hour ?? 'N/A'}</strong>
          </div>
          <div className="kpi">
            <p>Taux de conformité</p>
            <strong>{data.stats.conformity_rate_pct.toFixed(1)}%</strong>
          </div>
        </section>
      )}
    </div>
  )
}

export default Puissance
