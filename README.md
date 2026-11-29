# tester

Concurrent HTTP workload runner in `flood.py`. Dependencies are listed in
`requirements.txt`. No host or request list is bundled with the source.

Intended use: load testing only my own website.

## Bounded capacity probe

`own_site_probe.py` is a separate, standard-library-only capacity probe. It
does not change `flood.py`. Use it against a site you administer, starting at
the default two requests per second:

```sh
python3 own_site_probe.py --origin https://your-site.example \
  --path / --path /health --json-out capacity-result.json
```

It measures response codes, errors, throughput, and p50/p95 latency. It never
follows redirects, uses no proxy, verifies HTTPS certificates, and sends only
GET requests to paths on the specified origin. The hard ceilings are 20
requests per second, 20 concurrent requests, two minutes, and 2,000 total
requests. It stops scheduling new requests if at least a quarter of 20 or more
completed requests return 429 or 5xx. No external site is contacted by the
test suite: `python3 -m unittest test_own_site_probe.py` uses local loopback.

The probe does not prove that the site can withstand higher-volume traffic or
that real visitors remain unaffected. Compare its output with server-side
latency, resource use, and error logs before increasing the load.
