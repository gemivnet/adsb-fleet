# Per-site aggregator feed clients (scaffold — not wired up yet)

Each site should eventually appear at FR24, ADSBExchange, FlightAware, etc.
as **its own station** with its own key, stats page, and map location. That
means one feed-client instance per site per aggregator — never a shared
client fed by merged data, which is the invariant this whole layout defends.

The hub's existing native services (`fr24feed.service`, `fr24uat-feed.service`,
`adsbexchange-stats.service`) continue to serve the **home** site unchanged.
This directory is the growth path for the remote sites.

## Intended layout

One directory per site, one docker-compose per site (per-site containers keep
the many per-aggregator config formats and their keys cleanly separated):

```
feeds/
├── kcxp/
│   ├── .env                 # gitignored: FR24_KEY, ADSBX_UUID, PIAWARE_FEEDER_ID, coords
│   ├── .env.example
│   └── docker-compose.yml   # fr24feed + adsbexchange + piaware (+ mlat clients)
└── <site>/...
```

Every container in a site's compose file points at **that site's** hub-local
beast-reduce port `32001 + N*10` (host networking or `host.docker.internal`),
with that site's key and that site's surveyed coordinates. MLAT clients in
particular must carry the exact per-site coords or their results are garbage.

Suggested images (wiedehopf/sdr-enthusiasts maintained):

- `ghcr.io/sdr-enthusiasts/docker-flightradar24`
- `ghcr.io/sdr-enthusiasts/docker-adsbexchange`
- `ghcr.io/sdr-enthusiasts/docker-piaware`

## Before wiring anything up

- **Ask first** — adopting Docker on the hub is an explicit decision, not a
  side effect of adding a site (see the repo conventions).
- Register each site with each aggregator to get per-site keys; record which
  key belongs to which SITE_ID in the site's gitignored `.env`.
- UAT/978: for dual-band sites the ingest already folds 978 into the site
  stream; aggregators that want native UAT (FR24 UAT) would need the node's
  raw 30978 forwarded per site — design that when first needed.
