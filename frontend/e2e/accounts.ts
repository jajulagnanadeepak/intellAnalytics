export const ACCOUNTS = { cfo: 'cfo@zippto.example', growth: 'growth@zippto.example', operations: 'operations@zippto.example', analyst: 'analyst@zippto.example', admin: 'admin@zippto.example' }
/** Never a default: the password is whatever `seed-demo` was run with. */
export const PASSWORD = process.env.ZIPPTO_PASSWORD ?? ''
export const stateOf = (role: keyof typeof ACCOUNTS) => `.auth/${role}.json`

export const PAGES: [string, string][] = [
  ['/app', 'Executive Overview'], ['/app/orders', 'Orders Analytics'], ['/app/night-vs-day', 'Night vs Day'], ['/app/unit-economics', 'Unit Economics'], ['/app/cities', 'City Performance'], ['/app/experiment', 'Experimentation Studio'],
  ['/app/customers', 'Customer Intelligence'], ['/app/forecast', 'Demand Forecasting'], ['/app/scenarios', 'Scenario Simulator'], ['/app/assistant', 'AI Data Assistant'], ['/app/reports', 'Reports and CFO Memo'], ['/app/data-quality', 'Data Quality Center'],
  ['/app/sql', 'SQL Explorer'], ['/app/pipeline', 'Pipeline Monitoring'], ['/app/settings', 'Settings'],
]
