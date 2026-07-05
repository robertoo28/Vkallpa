export const businessModuleKeys = [
  'accueil',
  'parc-immobilier',
  'monitoring',
  'profils',
  'puissance-max',
  'comparaison-puissance',
  'meteo',
  'carbone',
  'comparaison-periode',
  'comparatif-batiments',
  'autoconsommation',
  'changepoints',
  'anomalies',
  'alerts',
  'reports',
  'prediction',
  'nilm',
  'admin-users',
  'admin-companies',
  'tenant-settings',
  'data-sources',
]

export const buildingA = {
  id: 'building-a',
  label: 'Campus A',
}

export const buildingB = {
  id: 'building-b',
  label: 'Campus B',
}

export const buildingsResponse = {
  items: [buildingA, buildingB],
}

export const tenantAcme = {
  id: 'tenant-1',
  tenant_id: 'acme-energy',
  name: 'Acme Energy',
  slug: 'acme-energy',
  status: 'active',
  allowed_building_ids: ['building-a', 'building-b'],
  user_count: 3,
  user_quota: 20,
}

export const tenantEnedis = {
  id: 'tenant-2',
  tenant_id: 'enedis-campus',
  name: 'Campus Enedis',
  slug: 'enedis-campus',
  status: 'active',
  allowed_building_ids: ['building-a'],
  user_count: 2,
  user_quota: 25,
}

export const tenantsResponse = {
  items: [tenantAcme, tenantEnedis],
}

export const tenantConfigResponse = {
  general: {
    timezone: 'America/Guayaquil',
    language: 'fr',
    currency: 'USD',
  },
  energy: {
    tariff_per_kwh: 0.12,
    carbon_factor_kg_per_kwh: 0.25,
    energy_unit: 'kWh',
  },
  alerts: {
    enabled: true,
    consumption_threshold_kwh: 5000,
    anomaly_notifications: true,
  },
  reports: {
    default_period: 'monthly',
    default_format: 'pdf',
    include_carbon: true,
  },
}

export const azureDataSourceResponse = {
  source_type: 'azure_blob',
  name: 'Azure Blob Storage',
  container_name: 'vkallpa-data',
  blob_prefix: 'raw/',
  default_sheet_name: 'Donnees_Detaillees',
  field_mapping: {
    timestamp: 'Date',
    energy_kwh: 'Energie_periode_kWh',
    power_kw: 'Puissance_moyenne_kW',
    site: 'Batiment',
    energy_type: 'Fluide',
    location: 'Campus',
  },
  sync_frequency: 'daily',
  connection_status: 'connected',
  last_sync_at: '2024-01-05T10:00:00.000Z',
  next_sync_at: '2024-01-06T10:00:00.000Z',
  usage_points: [],
}

export const enedisDataSourceResponse = {
  source_type: 'enedis_mock',
  name: 'Enedis',
  container_name: null,
  blob_prefix: null,
  default_sheet_name: null,
  field_mapping: {},
  sync_frequency: 'daily',
  connection_status: 'connected',
  last_sync_at: '2024-01-05T10:00:00.000Z',
  next_sync_at: '2024-01-06T10:00:00.000Z',
  usage_points: [
    {
      prm: '12345678901234',
      building_id: 'building-a',
      label: 'Campus A',
      authorization_status: 'active',
      meter_type: 'Linky',
      segment: 'C5',
      subscribed_power_kva: 36,
      address: 'Campus A',
      latitude: 43.599,
      longitude: 1.441,
    },
  ],
}

export const dataSourceFilesResponse = {
  items: [
    {
      name: 'energy-2024.xlsx',
      format: 'xlsx',
    },
  ],
}

export const syncHistoryResponse = {
  items: [
    {
      id: 'sync-1',
      status: 'completed',
      records_loaded: 48,
      trigger: 'manual',
      period_start: '2024-01-01',
      period_end: '2024-01-02',
      created_at: '2024-01-05T10:00:00.000Z',
      completed_at: '2024-01-05T10:02:00.000Z',
    },
  ],
}

export const anomaliesResponse = {
  tenant_id: 'acme-energy',
  summary: {
    total: 2,
    by_status: {
      pending: 1,
      in_review: 1,
      resolved: 0,
    },
    by_severity: {
      high: 1,
      medium: 1,
      low: 0,
    },
  },
  items: [
    {
      id: 'anomaly-1',
      tenant_id: 'acme-energy',
      energy_data_id: 'energy-1',
      ingestion_run_id: 'run-1',
      timestamp: '2024-01-01T10:00:00.000Z',
      detected_at: '2024-01-01T10:05:00.000Z',
      site_id: 'building-a',
      site_label: 'Campus A',
      building_id: 'building-a',
      building_label: 'Campus A',
      severity: 'high',
      status: 'pending',
      score: 0.16,
      energy_kwh: 155.2,
      power_kw: 310.4,
      model_type: 'isolation_forest',
      model_version: 1,
      resolution_comment: null,
      resolved_at: null,
      comments: [],
    },
    {
      id: 'anomaly-2',
      tenant_id: 'acme-energy',
      energy_data_id: 'energy-2',
      ingestion_run_id: 'run-1',
      timestamp: '2024-01-01T11:00:00.000Z',
      detected_at: '2024-01-01T11:05:00.000Z',
      site_id: 'building-b',
      site_label: 'Campus B',
      building_id: 'building-b',
      building_label: 'Campus B',
      severity: 'medium',
      status: 'in_review',
      score: 0.08,
      energy_kwh: 118.4,
      power_kw: 236.8,
      model_type: 'isolation_forest',
      model_version: 1,
      resolution_comment: null,
      resolved_at: null,
      comments: [],
    },
  ],
}

export const generatedReportResponse = {
  id: 'report-2',
  tenant_id: 'acme-energy',
  tenant_name: 'Acme Energy',
  report_type: 'executive',
  format: 'pdf',
  metrics: ['consumption', 'cost', 'carbon', 'anomalies'],
  period: {
    start_date: '2024-01-01',
    end_date: '2024-01-31',
  },
  filename: 'vkallpa-acme-energy-executive.pdf',
  content_type: 'application/pdf',
  file_size: 24576,
  download_url: '/api/v1/reports/report-2/download',
  storage_url: 'https://storage.test/reports/report-2.pdf',
  status: 'generated',
  created_at: '2024-01-05T10:00:00.000Z',
}

export const reportsResponse = {
  tenant_id: 'acme-energy',
  items: [
    {
      id: 'report-1',
      tenant_id: 'acme-energy',
      tenant_name: 'Acme Energy',
      report_type: 'detailed',
      format: 'excel',
      metrics: ['consumption', 'cost', 'carbon'],
      period: {
        start_date: '2023-12-01',
        end_date: '2023-12-31',
      },
      filename: 'vkallpa-acme-energy-detailed.xlsx',
      content_type:
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      file_size: 32768,
      download_url: '/api/v1/reports/report-1/download',
      storage_url: 'https://storage.test/reports/report-1.xlsx',
      status: 'generated',
      created_at: '2024-01-03T08:00:00.000Z',
    },
  ],
}

export const predictionForecastResponse = {
  tenant_id: 'acme-energy',
  filters: {
    building_id: null,
    site_id: null,
    horizon_hours: 24,
  },
  historical: [
    { timestamp: '2024-01-01T00:00:00.000Z', energy_kwh: 24 },
    { timestamp: '2024-01-01T01:00:00.000Z', energy_kwh: 26 },
    { timestamp: '2024-01-01T02:00:00.000Z', energy_kwh: 25 },
    { timestamp: '2024-01-01T03:00:00.000Z', energy_kwh: 23 },
  ],
  forecast: [
    {
      timestamp: '2024-01-01T04:00:00.000Z',
      predicted_energy_kwh: 28,
      lower_bound_kwh: 25,
      upper_bound_kwh: 31,
    },
    {
      timestamp: '2024-01-01T05:00:00.000Z',
      predicted_energy_kwh: 30,
      lower_bound_kwh: 27,
      upper_bound_kwh: 33,
    },
    {
      timestamp: '2024-01-01T06:00:00.000Z',
      predicted_energy_kwh: 34,
      lower_bound_kwh: 30,
      upper_bound_kwh: 38,
    },
  ],
  metrics: {
    mae_kwh: 2.4,
    rmse_kwh: 3.1,
    mape_pct: 7.8,
    validation_points: 12,
    historical_points: 96,
  },
  model_metadata: {
    model_type: 'random_forest_regressor',
    model_version: 1,
    trained_at: '2024-01-02T00:00:00.000Z',
    interval: '1h',
    feature_columns: [
      'hour',
      'day_of_week',
      'month',
      'is_weekend',
      'lag_1',
      'lag_24',
      'rolling_6_mean',
      'rolling_24_mean',
    ],
    training_points: 96,
    raw_record_count: 192,
    building_count: 2,
    site_count: 2,
    training_start: '2024-01-01T00:00:00.000Z',
    training_end: '2024-01-04T23:00:00.000Z',
  },
}

export const meteoSummaryResponse = {
  tenant_id: 'acme-energy',
  location: {
    site_id: 'building-a',
    label: 'Campus A',
    latitude: 43.599,
    longitude: 1.441,
    source: 'configured',
  },
  current: {
    time: '2024-01-01T10:00',
    temperature_c: 18.4,
    humidity_pct: 72,
    precipitation_mm: 0.2,
    wind_speed_kmh: 14.5,
    weather_code: 3,
  },
  hourly: [
    {
      time: '2024-01-01T10:00',
      temperature_c: 18.4,
      humidity_pct: 72,
      precipitation_mm: 0.2,
      wind_speed_kmh: 14.5,
    },
    {
      time: '2024-01-01T11:00',
      temperature_c: 19.1,
      humidity_pct: 70,
      precipitation_mm: 0,
      wind_speed_kmh: 12.2,
    },
    {
      time: '2024-01-02T10:00',
      temperature_c: 17.8,
      humidity_pct: 75,
      precipitation_mm: 1.4,
      wind_speed_kmh: 16.8,
    },
  ],
  daily: [
    {
      date: '2024-01-01',
      avg_temperature_c: 18.75,
      min_temperature_c: 18.4,
      max_temperature_c: 19.1,
      precipitation_mm: 0.2,
      max_wind_speed_kmh: 14.5,
    },
    {
      date: '2024-01-02',
      avg_temperature_c: 17.8,
      min_temperature_c: 17.8,
      max_temperature_c: 17.8,
      precipitation_mm: 1.4,
      max_wind_speed_kmh: 16.8,
    },
  ],
  source: {
    provider: 'Open-Meteo',
    dataset: 'Forecast API',
    url: 'https://api.open-meteo.com/v1/forecast',
  },
}

export const carboneSummaryResponse = {
  tenant_id: 'acme-energy',
  filters: {
    site_id: null,
    date_from: '2024-01-01',
    date_to: '2024-01-31',
  },
  period: {
    start_date: '2024-01-01',
    end_date: '2024-01-31',
  },
  totals: {
    energy_kwh: 125000,
    display_energy: 125000,
    energy_unit: 'kWh',
    carbon_kg_co2e: 31250,
    carbon_tco2e: 31.25,
    estimated_cost: 15000,
    currency: 'USD',
    building_count: 2,
    site_count: 2,
  },
  emission_factor: {
    kg_co2e_per_kwh: 0.25,
    unit: 'kgCO2e/kWh',
    source: 'tenant_config',
    reference: 'ADEME Base Carbone / Base Empreinte',
    url: 'https://data.ademe.fr/datasets/base-carboner',
  },
  sites: [
    {
      id: 'building-a',
      label: 'Campus A',
      energy_kwh: 76000,
      share_of_total: 0.608,
      carbon_kg_co2e: 19000,
      carbon_tco2e: 19,
    },
    {
      id: 'building-b',
      label: 'Campus B',
      energy_kwh: 49000,
      share_of_total: 0.392,
      carbon_kg_co2e: 12250,
      carbon_tco2e: 12.25,
    },
  ],
  source: {
    energy: 'repository',
    sites: 'repository',
  },
}

export const alertRulesResponse = {
  tenant_id: 'acme-energy',
  items: [
    {
      id: 'alert-rule-1',
      tenant_id: 'acme-energy',
      name: 'Pico consumo campus',
      condition_type: 'consumption_threshold',
      threshold: 120,
      severity: null,
      channels: ['in_app', 'email'],
      recipients: ['ops@acme.test'],
      active: true,
      trigger_count: 2,
      last_triggered_at: '2024-01-05T10:00:00.000Z',
      created_at: '2024-01-01T10:00:00.000Z',
      updated_at: '2024-01-05T10:00:00.000Z',
    },
  ],
}

export const notificationSummaryResponse = {
  unread_count: 1,
  total_count: 1,
}

export const notificationsResponse = {
  items: [
    {
      id: 'notification-1',
      tenant_id: 'acme-energy',
      alert_rule_id: 'alert-rule-1',
      alert_rule_name: 'Pico consumo campus',
      condition_type: 'consumption_threshold',
      recipient: 'admin',
      title: 'Alerta V-Kallpa: Pico consumo campus',
      body: 'Consumo sobre umbral en Campus A: valor detectado 155.20.',
      event_key: 'energy:acme-energy:consumption_threshold:building-a:2024-01-05',
      event_timestamp: '2024-01-05T10:00:00.000Z',
      event_value: 155.2,
      event_severity: null,
      site_id: 'building-a',
      site_label: 'Campus A',
      read_at: null,
      created_at: '2024-01-05T10:01:00.000Z',
    },
  ],
  summary: notificationSummaryResponse,
}

export const adminUser = {
  id: 'user-1',
  username: 'admin',
  full_name: 'Roberto Alvarado',
  role: 'vkallpa_admin',
  module_permissions: businessModuleKeys,
  company: null,
}

export const companyAdminUser = {
  id: 'user-2',
  username: 'admin@acme.test',
  full_name: 'Acme Admin',
  role: 'company_admin',
  module_permissions: businessModuleKeys.filter(
    (moduleKey) => moduleKey !== 'admin-companies',
  ),
  company: tenantAcme,
}

export const companyUser = {
  id: 'user-3',
  username: 'user@acme.test',
  full_name: 'Acme User',
  role: 'company_user',
  module_permissions: ['accueil', 'monitoring'],
  company: tenantAcme,
}

export const adminUserItem = {
  ...adminUser,
  status: 'active',
  effective_module_permissions: businessModuleKeys,
  effective_building_ids: ['building-a', 'building-b'],
  allowed_building_ids: ['building-a', 'building-b'],
}

export const companyAdminUserItem = {
  ...companyAdminUser,
  status: 'active',
  effective_module_permissions: businessModuleKeys.filter(
    (moduleKey) => moduleKey !== 'admin-companies',
  ),
  effective_building_ids: ['building-a', 'building-b'],
  allowed_building_ids: ['building-a', 'building-b'],
}

export const companyUserItem = {
  ...companyUser,
  status: 'active',
  effective_module_permissions: ['accueil', 'monitoring'],
  effective_building_ids: ['building-a'],
  allowed_building_ids: ['building-a'],
}

export const loginResponse = {
  access_token: 'access-token',
  refresh_token: 'refresh-token',
  user: adminUser,
}

export const usersResponse = {
  items: [adminUserItem, companyAdminUserItem, companyUserItem],
}

export const clone = (value) => JSON.parse(JSON.stringify(value))

export const buildQuotaUsers = (count) =>
  Array.from({ length: count }, (_, index) => ({
    ...companyUserItem,
    id: `quota-user-${index + 1}`,
    username: `quota-${index + 1}@acme.test`,
    full_name: `Quota User ${index + 1}`,
  }))

export const accueilSummaryResponse = {
  total_annual_kwh: 125000,
  monthly_avg_kwh: 10416,
  daily_avg_kwh: 342,
  estimated_cost_eur: 15000,
  table: [
    {
      building: 'Campus A',
      consumption_kwh: 76000,
      level: 0,
    },
    {
      building: 'Campus B',
      consumption_kwh: 49000,
      level: 1,
    },
  ],
}

export const dashboardSummaryResponse = {
  kpis: {
    total_kwh: 125000,
  },
  charts: {
    consumption_by_building: [{ batiment: 'Campus A', kwh: 76000 }],
    usage_distribution: [{ usage: 'HVAC', kwh: 32000 }],
    hours_distribution: [
      { label: 'Heures ouvrees', kwh: 90000 },
      { label: 'Hors heures', kwh: 35000 },
    ],
    fluid_distribution: [{ fluide: 'Electricite', kwh: 125000 }],
  },
  table: [
    {
      compteur: 'MTR-001',
      batiment: 'Campus A',
      fluide: 'Electricite',
      usage: 'HVAC',
      consommation_kwh: 76000,
    },
  ],
}

export const kpiResponse = {
  total_consumption_kwh: 125000,
  display_consumption: 125000,
  energy_unit: 'kWh',
  estimated_cost: 15000,
  currency: 'USD',
  tariff_per_kwh: 0.12,
  carbon_tco2e: 31.25,
  carbon_kg_co2e: 31250,
  building_count: 2,
  period: {
    start_date: '2024-01-01',
    end_date: '2024-01-31',
  },
}

export const heatmapResponse = {
  source: 'repository',
  energy_unit: 'kWh',
  total_consumption_kwh: 200000,
  site_count: 2,
  center: {
    latitude: 43.6045,
    longitude: 1.4465,
  },
  period: {
    start_date: '2024-01-01',
    end_date: '2024-01-31',
  },
  sites: [
    {
      id: 'building-b',
      label: 'Campus B',
      latitude: 43.61,
      longitude: 1.452,
      location_source: 'configured',
      level: 'red',
      relative_consumption: 1,
      share_of_total: 0.6,
      total_consumption_kwh: 120000,
      display_consumption: 120000,
      period: {
        start_date: '2024-01-01',
        end_date: '2024-01-31',
      },
    },
    {
      id: 'building-a',
      label: 'Campus A',
      latitude: 43.599,
      longitude: 1.441,
      location_source: 'configured',
      level: 'green',
      relative_consumption: 0.35,
      share_of_total: 0.4,
      total_consumption_kwh: 80000,
      display_consumption: 80000,
      period: {
        start_date: '2024-01-01',
        end_date: '2024-01-31',
      },
    },
  ],
}

export const trendsResponse = {
  energy_unit: 'kWh',
  last_24h: {
    points: [
      {
        timestamp: '2024-01-01T00:00:00.000Z',
        consumption_kwh: 25,
        display_consumption: 25,
      },
      {
        timestamp: '2024-01-01T01:00:00.000Z',
        consumption_kwh: 28,
        display_consumption: 28,
      },
    ],
  },
  weekly: {
    current_week_start: '2024-01-01',
    current_week_end: '2024-01-07',
    points: [
      {
        label: 'Lun',
        current_date: '2024-01-01',
        previous_date: '2023-12-25',
        current_display_consumption: 900,
        previous_display_consumption: 850,
      },
    ],
  },
}

export const buildingRangeResponse = {
  min_date: '2024-01-01',
  max_date: '2024-01-07',
}

export const monitoringGraphsResponse = {
  series: [
    { timestamp: '2024-01-01T00:00:00.000Z', value: 25 },
    { timestamp: '2024-01-02T00:00:00.000Z', value: 32 },
  ],
  vacances: [],
}

export const monitoringHeatmapResponse = {
  hours: ['00:00', '01:00'],
  days: ['Lun', 'Mar'],
  values: [
    [1, 2],
    [3, 4],
  ],
}

export const monitoringCalendarResponse = {
  daily: [
    { date: '2024-01-01', value: 25 },
    { date: '2024-01-02', value: 28 },
  ],
  stats: {
    days: 2,
    mean: 26.5,
    max: 28,
    min: 25,
  },
}

export const monitoringBoxplotsResponse = {
  days_order: ['Lundi', 'Mardi'],
  series: {
    Lundi: [20, 22, 25],
    Mardi: [24, 27, 30],
  },
}

export const profilesResponse = {
  profiles: {
    daily_profile: [
      {
        Jour_Semaine: 'Lundi',
        Heure: '00:00',
        Energie_periode_kWh: 12,
      },
    ],
    weekly_month_profile: [
      {
        Mois: 'Janvier',
        Jour_Semaine: 'Lundi',
        Energie_periode_kWh: 120,
      },
    ],
    monthly_year_profile: [
      {
        Annee: 2024,
        Mois: 'Janvier',
        Energie_periode_kWh: 1200,
      },
    ],
  },
}

export const powerResponse = {
  daily: [
    {
      date: '2024-01-01',
      puissance_max_kw: 84,
    },
  ],
  threshold_kw: 100,
  alerts: {
    count: 0,
  },
  stats: {
    avg_power_kw: 70,
    max_power_kw: 84,
    most_common_peak_hour: 15,
    conformity_rate_pct: 99,
  },
}

export const powerComparisonResponse = {
  series: [
    {
      date: '2024-01-07',
      points: [
        {
          hour_float: 0,
          power_kw: 10,
        },
      ],
    },
  ],
}

export const periodComparisonResponse = {
  metrics: {
    names: ['Periode A', 'Periode B'],
    total_evolution_pct: 8,
    avg_daily_evolution_pct: 5,
    max_evolution_pct: 10,
    total_consumption: [1200, 1296],
    avg_daily_consumption: [171, 185],
    max_consumption: [220, 242],
  },
}

export const buildingComparisonResponse = {
  missing_superficies: [],
  series: [
    {
      label: 'Campus A',
      points: [{ timestamp: '2024-01-01T00:00:00.000Z', value: 25 }],
    },
  ],
  insights: {
    ranked: [
      {
        label: 'Campus A',
        total_energy: 1200,
        mean_energy: 171,
        mean_power: 42,
        superficie: 1000,
      },
    ],
  },
}

export const nilmResponse = {
  total_series: [{ timestamp: '2024-01-01T00:00:00.000Z', value: 25 }],
  reconstruction_series: [
    { timestamp: '2024-01-01T00:00:00.000Z', value: 24 },
  ],
  components: [
    {
      name: 'HVAC',
      color: '#1f77b4',
      series: [{ timestamp: '2024-01-01T00:00:00.000Z', value: 10 }],
    },
  ],
  stats: {
    components: [{ name: 'HVAC', total_kwh: 10 }],
  },
}

Cypress.Commands.add('loginByApi', (response = loginResponse) => {
  cy.window().then((win) => {
    win.localStorage.setItem('vk_access_token', response.access_token)
    win.localStorage.setItem('vk_refresh_token', response.refresh_token)
  })
})

Cypress.Commands.add('visitAuthenticated', (path, user = adminUser) => {
  cy.intercept('GET', '/api/v1/auth/me', user).as('me')
  cy.visit(path, {
    onBeforeLoad(win) {
      win.localStorage.setItem('vk_access_token', loginResponse.access_token)
      win.localStorage.setItem('vk_refresh_token', loginResponse.refresh_token)
    },
  })
  cy.wait('@me')
})

Cypress.Commands.add('stubAdminCatalog', (options = {}) => {
  const tenants = options.tenants || tenantsResponse
  const buildings = options.buildings || buildingsResponse
  const users = options.users || usersResponse

  cy.intercept('GET', '/api/v1/tenants', tenants).as('tenants')
  cy.intercept('GET', '/api/v1/admin/companies', tenants).as('companies')
  cy.intercept({ method: 'GET', pathname: '/api/v1/buildings' }, buildings).as(
    'buildings',
  )
  cy.intercept('GET', '/api/v1/buildings/*/range', buildingRangeResponse).as(
    'buildingRange',
  )
  cy.intercept('GET', '/api/v1/users', users).as('users')
  cy.intercept(
    'GET',
    '/api/v1/notifications/summary*',
    notificationSummaryResponse,
  ).as('notificationSummary')
})

Cypress.Commands.add('stubAnalyticsScreens', () => {
  cy.intercept('GET', '/api/v1/accueil/summary', accueilSummaryResponse)
  cy.intercept(
    'GET',
    '/api/v1/dashboard-multi/summary*',
    dashboardSummaryResponse,
  ).as('dashboardSummary')
  cy.intercept('GET', '/api/v1/analytics/kpis*', kpiResponse).as('analyticsKpis')
  cy.intercept('GET', '/api/v1/analytics/heatmap*', heatmapResponse).as('heatmap')
  cy.intercept('GET', '/api/v1/analytics/trends*', trendsResponse).as(
    'analyticsTrends',
  )
  cy.intercept('GET', '/api/v1/monitoring/graphs*', monitoringGraphsResponse)
  cy.intercept('GET', '/api/v1/monitoring/heatmap*', monitoringHeatmapResponse)
  cy.intercept('GET', '/api/v1/monitoring/calendar*', monitoringCalendarResponse)
  cy.intercept('GET', '/api/v1/monitoring/boxplots*', monitoringBoxplotsResponse)
  cy.intercept('GET', '/api/v1/profils*', profilesResponse)
  cy.intercept('GET', '/api/v1/puissance*', powerResponse)
  cy.intercept(
    'GET',
    '/api/v1/monitoring/comparaison-puissance*',
    powerComparisonResponse,
  ).as('powerComparison')
  cy.intercept(
    'GET',
    '/api/v1/traitement/comparaison-periode*',
    periodComparisonResponse,
  ).as('periodComparison')
  cy.intercept(
    'GET',
    '/api/v1/traitement/batiments*',
    buildingComparisonResponse,
  ).as('buildingComparison')
  cy.intercept('POST', '/api/v1/ia/nilm', nilmResponse)
})

Cypress.Commands.add('stubTenantConfiguration', () => {
  cy.intercept('GET', '/api/v1/tenants/*/config', tenantConfigResponse).as(
    'tenantConfig',
  )
})

Cypress.Commands.add('stubAzureDataSource', () => {
  cy.intercept(
    { method: 'GET', pathname: '/api/v1/data-sources' },
    azureDataSourceResponse,
  )
  cy.intercept(
    { method: 'GET', pathname: '/api/v1/data-sources/files' },
    dataSourceFilesResponse,
  )
  cy.intercept(
    { method: 'GET', pathname: '/api/v1/data-sources/sync/history' },
    { items: [] },
  )
})

Cypress.Commands.add('stubAnomalies', (response = anomaliesResponse) => {
  cy.intercept('GET', '/api/v1/anomalies*', response).as('anomalies')
})

Cypress.Commands.add('stubReports', (response = reportsResponse) => {
  cy.intercept('GET', '/api/v1/reports*', response).as('reports')
})

Cypress.Commands.add('stubPrediction', (response = predictionForecastResponse) => {
  cy.intercept('GET', '/api/v1/prediction/forecast*', response).as(
    'predictionForecast',
  )
})

Cypress.Commands.add('stubMeteo', (response = meteoSummaryResponse) => {
  cy.intercept('GET', '/api/v1/meteo/summary*', response).as('meteoSummary')
})

Cypress.Commands.add('stubCarbone', (response = carboneSummaryResponse) => {
  cy.intercept('GET', '/api/v1/carbone/summary*', response).as('carboneSummary')
})

Cypress.Commands.add('stubAlerts', (response = alertRulesResponse) => {
  cy.intercept('GET', '/api/v1/alerts*', response).as('alerts')
  cy.intercept(
    'GET',
    '/api/v1/notifications/summary*',
    notificationSummaryResponse,
  ).as('notificationSummary')
  cy.intercept(
    { method: 'GET', pathname: '/api/v1/notifications' },
    notificationsResponse,
  ).as('notifications')
})
