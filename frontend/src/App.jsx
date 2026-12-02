import { useEffect, useState } from 'react'

const REFRESH_MS = 5000
const REQUEST_TIMEOUT_MS = 4000
const labels = {
  reachable: 'Reachable',
  unreachable: 'No ICMP reply',
  unknown: 'Unknown',
}

async function readApi(path, signal) {
  const response = await fetch(path, { signal, cache: 'no-store' })
  if (!response.ok) {
    throw new Error(`Request failed (HTTP ${response.status})`)
  }
  return response.json()
}

function useDashboard() {
  const [data, setData] = useState(null)
  const [connection, setConnection] = useState('loading')

  useEffect(() => {
    let stopped = false
    let request
    let nextPoll

    async function refresh() {
      request = new AbortController()
      const deadline = window.setTimeout(() => request.abort(), REQUEST_TIMEOUT_MS)
      try {
        const [devices, arp] = await Promise.allSettled([
          readApi('/api/devices', request.signal),
          readApi('/api/discovery/arp', request.signal),
        ])
        if (stopped) return

        if (devices.status === 'fulfilled') {
          setData({
            devices: devices.value,
            arp: arp.status === 'fulfilled' ? arp.value : null,
            arpError: arp.status === 'rejected',
            updatedAt: new Date(),
          })
          setConnection('connected')
        } else {
          setConnection('unavailable')
        }
      } finally {
        window.clearTimeout(deadline)
        if (!stopped) nextPoll = window.setTimeout(refresh, REFRESH_MS)
      }
    }

    refresh()
    return () => {
      stopped = true
      window.clearTimeout(nextPoll)
      request?.abort()
    }
  }, [])

  return { data, connection }
}

function Time({ value }) {
  return value ? <time dateTime={value}>{new Date(value).toLocaleString()}</time> : '—'
}

function DeviceCard({ device }) {
  const { reachability, system } = device
  const ping = reachability.last_attempt
  const latestSystem = system?.last_attempt
  const systemSample = latestSystem?.metrics ? latestSystem : system?.last_successful
  const metrics = systemSample?.metrics
  const latency = ping?.latency_ms == null
    ? '—'
    : `${ping.latency_less_than ? '<' : ''}${ping.latency_ms} ms`

  return (
    <article className="panel device-card">
      <div className="card-heading">
        <div>
          <h3>{device.label}</h3>
          <p className="muted device-address">{device.id} · {device.ipv4}</p>
        </div>
        <span className={`status ${reachability.stale ? 'stale' : reachability.status}`}>
          {labels[reachability.status]}{reachability.stale ? ' · stale' : ''}
        </span>
      </div>
      <dl className="readings">
        <div><dt>Latency</dt><dd>{latency}</dd></div>
        <div><dt>Last ping</dt><dd><Time value={ping?.attempted_at} /></dd></div>
        {system && <>
          <div><dt>CPU</dt><dd>{metrics ? `${metrics.cpu_percent}%` : '—'}</dd></div>
          <div><dt>RAM used</dt><dd>{metrics ? `${metrics.ram_percent}%` : '—'}</dd></div>
        </>}
      </dl>
      {reachability.status === 'unknown' && ping?.error && <p className="notice">{ping.error}</p>}
      {system && (
        <div className="system-note">
          <p className={system.stale || latestSystem?.error ? 'notice' : 'muted'}>
            {system.stale && 'Stale · '}
            {systemSample ? (
              <>{latestSystem?.metrics ? 'System sample' : 'Last good system sample'} · <Time value={systemSample.attempted_at} /></>
            ) : 'Waiting for a system sample'}
          </p>
          {latestSystem?.error && <p className="notice">{latestSystem.error}</p>}
        </div>
      )}
    </article>
  )
}

function LanDiscovery({ reading }) {
  const current = reading.last_attempt
  const sample = current?.neighbors != null ? current : reading.last_successful
  return (
    <section className="panel discovery" aria-labelledby="discovery-title">
      <h2 id="discovery-title">LAN discovery</h2>
      <p className="muted">Windows ARP cache · {reading.network}</p>
      {current?.error && <p className="notice">{current.error}</p>}
      {sample ? (
        <>
          <p>{sample.neighbors.length} cached {sample.neighbors.length === 1 ? 'neighbor' : 'neighbors'}</p>
          <p className="muted">
            {reading.stale && 'Stale · '}
            {sample === current ? 'Last read' : 'Last good read'} · <Time value={sample.attempted_at} />
          </p>
        </>
      ) : current?.error ? null : <p>Waiting for the first ARP read.</p>}
    </section>
  )
}

export function App() {
  const { data, connection } = useDashboard()
  return (
    <main>
      <header className="page-heading">
        <h1>Homelab NMS</h1>
        <p className={connection === 'unavailable' ? 'notice' : 'muted'} role="status">
          {connection === 'loading' && 'Connecting to the monitor…'}
          {connection === 'connected' && 'Monitor connected'}
          {connection === 'unavailable' && (data
            ? 'Monitor unavailable. Showing the last dashboard response.'
            : 'Monitor unavailable. Start the backend and leave this page open to retry.')}
        </p>
        {data && <p className="muted">Dashboard updated · <Time value={data.updatedAt.toISOString()} /></p>}
      </header>

      {data && (
        <section aria-labelledby="devices-title">
          <h2 id="devices-title">Devices</h2>
          {data.devices.length ? (
            <div className="device-grid">
              {data.devices.map((device) => <DeviceCard key={device.id} device={device} />)}
            </div>
          ) : <p className="muted">No devices are configured.</p>}
        </section>
      )}

      {data?.arp && data.arp.status !== 'disabled' && <LanDiscovery reading={data.arp} />}
      {data?.arpError && <p className="notice">Couldn’t load LAN discovery.</p>}
    </main>
  )
}
