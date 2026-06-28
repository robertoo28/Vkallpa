import { useEffect, useState } from 'react'
import Plot from 'react-plotly.js'
import { apiFetch } from '../api/client.js'
import ChartSkeleton from '../components/ChartSkeleton.jsx'
import { FeedbackMessage } from '../components/PageState.jsx'

const Nilm = () => {
  const [buildings, setBuildings] = useState([])
  const [building, setBuilding] = useState('')
  const [range, setRange] = useState(null)
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [aggregation, setAggregation] = useState('Jour')
  const [data, setData] = useState(null)
  const [runLoading, setRunLoading] = useState(false)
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

  const handleRun = async () => {
    if (!building || !startDate || !endDate || runLoading) return

    setRunLoading(true)
    setError(null)

    try {
      const res = await apiFetch('/ia/nilm', {
        method: 'POST',
        body: JSON.stringify({
          aggregation,
          building,
          end_date: endDate,
          start_date: startDate,
        }),
      })
      setData(res)
    } catch {
      setError('Impossible de lancer la simulation NILM.')
    } finally {
      setRunLoading(false)
    }
  }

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
        <button
          className="btn-primary"
          disabled={runLoading || !building || !startDate || !endDate}
          onClick={handleRun}
        >
          {runLoading ? 'Simulation...' : 'Lancer la simulation'}
        </button>
      </section>

      {runLoading && (
        <>
          <section className="panel">
            <h3>Consommation totale</h3>
            <ChartSkeleton height={400} />
          </section>
          <section className="panel">
            <h3>Décomposition par composante</h3>
            <ChartSkeleton height={420} />
          </section>
          <section className="panel">
            <h3>Répartition par composante</h3>
            <ChartSkeleton height={360} />
          </section>
        </>
      )}

      {data && !runLoading && (
        <>
          <section className="panel">
            <h3>Consommation totale</h3>
            <Plot
              data={[
                {
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Total',
                  x: data.total_series.map((point) => point.timestamp),
                  y: data.total_series.map((point) => point.value),
                  line: { color: '#000', width: 3 },
                },
                {
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Reconstruction',
                  x: data.reconstruction_series.map((point) => point.timestamp),
                  y: data.reconstruction_series.map((point) => point.value),
                  line: { color: '#ff4444', width: 2, dash: 'dot' },
                },
              ]}
              layout={{
                height: 400,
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
            <h3>Décomposition par composante</h3>
            <Plot
              data={data.components.map((component) => ({
                type: 'scatter',
                mode: 'lines',
                name: component.name,
                x: component.series.map((point) => point.timestamp),
                y: component.series.map((point) => point.value),
                line: { color: component.color },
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
            <h3>Répartition par composante</h3>
            <Plot
              data={[
                {
                  type: 'pie',
                  labels: data.stats.components.map((component) => component.name),
                  values: data.stats.components.map(
                    (component) => component.total_kwh,
                  ),
                  hole: 0.4,
                },
              ]}
              layout={{
                height: 360,
                margin: { l: 20, r: 20, t: 10, b: 10 },
                paper_bgcolor: 'transparent',
                font: { color: '#0c323c' },
              }}
              config={{ displayModeBar: false }}
              style={{ width: '100%' }}
            />
          </section>
        </>
      )}
    </div>
  )
}

export default Nilm
