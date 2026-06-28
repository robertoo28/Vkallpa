import { useEffect, useState } from 'react'
import Plot from 'react-plotly.js'
import { apiFetch } from '../api/client.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'
import { FeedbackMessage } from '../components/PageState.jsx'

const buildComparisonPath = ({
  aggregation,
  endDate,
  metric,
  normalize,
  selected,
  startDate,
}) => {
  const params = new URLSearchParams()
  selected.forEach((building) => params.append('buildings', building))
  params.append('start_date', startDate)
  params.append('end_date', endDate)
  params.append('metric', metric)
  params.append('aggregation', aggregation)
  params.append('normalize', normalize)

  return `/traitement/batiments?${params.toString()}`
}

const Batiments = () => {
  const [buildings, setBuildings] = useState([])
  const [selected, setSelected] = useState([])
  const [range, setRange] = useState(null)
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [metric, setMetric] = useState('Energie')
  const [aggregation, setAggregation] = useState('Jour')
  const [normalize, setNormalize] = useState(false)
  const [data, setData] = useState(null)
  const [compareLoading, setCompareLoading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    apiFetch('/buildings')
      .then((res) => {
        setBuildings(res.items)
        const initial = res.items.slice(0, 2).map((building) => building.id)
        setSelected(initial)
        if (res.items.length) {
          return apiFetch(`/buildings/${encodeURIComponent(res.items[0].id)}/range`)
        }
        return null
      })
      .then((res) => {
        if (!res) return
        setRange(res)
        setStartDate(res.min_date)
        setEndDate(res.max_date)
      })
      .catch(() => setError('Impossible de charger les bâtiments.'))
  }, [])

  const handleCompare = async () => {
    if (!selected.length || !startDate || !endDate || compareLoading) return

    setCompareLoading(true)
    setError(null)

    try {
      const res = await apiFetch(
        buildComparisonPath({
          aggregation,
          endDate,
          metric,
          normalize,
          selected,
          startDate,
        }),
      )
      setData(res)
    } catch {
      setError('Impossible de charger la comparaison.')
    } finally {
      setCompareLoading(false)
    }
  }

  return (
    <div className="page">
      {error && <FeedbackMessage variant="error">{error}</FeedbackMessage>}

      <section className="panel filters">
        <div>
          <label>Bâtiments (multi)</label>
          <select
            multiple
            value={selected}
            onChange={(e) =>
              setSelected(Array.from(e.target.selectedOptions, (opt) => opt.value))
            }
          >
            {buildings.map((building) => (
              <option key={building.id} value={building.id}>
                {building.label}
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
          <label>Métrique</label>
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
          </select>
        </div>
        <div className="toggle">
          <label>Normaliser</label>
          <input
            type="checkbox"
            checked={normalize}
            onChange={(e) => setNormalize(e.target.checked)}
          />
        </div>
        <button
          className="btn-primary"
          disabled={compareLoading}
          onClick={handleCompare}
        >
          {compareLoading ? 'Comparaison...' : 'Comparer'}
        </button>
      </section>

      {compareLoading && (
        <section className="panel">
          <h3>Analyse temporelle comparative</h3>
          <ChartSkeleton height={420} />
        </section>
      )}

      {data && !compareLoading && (
        <>
          {data.missing_superficies.length > 0 && (
            <FeedbackMessage variant="warning">
              Superficies manquantes: {data.missing_superficies.join(', ')}
            </FeedbackMessage>
          )}
          <section className="panel">
            <h3>Analyse temporelle comparative</h3>
            <Plot
              data={data.series.map((serie) => ({
                type: 'scatter',
                mode: 'lines+markers',
                name: serie.label,
                x: serie.points.map((point) => point.timestamp),
                y: serie.points.map((point) => point.value),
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
          </section>
          <section className="panel">
            <h3>Insights</h3>
            <div className="table">
              <div className="table-row table-header">
                <span>Bâtiment</span>
                <span>Total</span>
                <span>Moyenne</span>
                <span>Puissance moy</span>
                <span>Superficie</span>
              </div>
              {data.insights.ranked.map((row) => (
                <div key={row.label} className="table-row">
                  <span>{row.label}</span>
                  <span>{row.total_energy.toFixed(2)}</span>
                  <span>{row.mean_energy.toFixed(2)}</span>
                  <span>{row.mean_power.toFixed(2)} kW</span>
                  <span>{row.superficie ?? 'N/A'}</span>
                </div>
              ))}
            </div>
          </section>
        </>
      )}
    </div>
  )
}

export default Batiments
