const BAR_HEIGHTS = ['48%', '68%', '38%', '82%', '56%', '72%', '44%', '64%']
const GRID_LINES = ['18%', '34%', '50%', '66%', '82%']

const ChartSkeleton = ({ height = 420, label = 'Chargement du graphique...' }) => {
  return (
    <div
      className="chart-skeleton"
      role="status"
      aria-label={label}
      style={{ minHeight: `${height}px` }}
    >
      <div className="chart-skeleton-axis y-axis" aria-hidden="true" />
      <div className="chart-skeleton-axis x-axis" aria-hidden="true" />
      <div className="chart-skeleton-grid-lines" aria-hidden="true">
        {GRID_LINES.map((top) => (
          <span key={top} style={{ top }} />
        ))}
      </div>
      <div className="chart-skeleton-bars" aria-hidden="true">
        {BAR_HEIGHTS.map((barHeight, index) => (
          <span key={`${barHeight}-${index}`} style={{ height: barHeight }} />
        ))}
      </div>
      <div className="chart-skeleton-line" aria-hidden="true" />
    </div>
  )
}

export default ChartSkeleton
