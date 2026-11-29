# Finding the origin

The direct-origin path was rebuilt out from under this tool on 2026-11-26. This
records what the estate looks like and how the origin is located, so the next
person doesn't repeat the dead ends.

## What changed

- `20.40.177.193` was decommissioned. It serves the StarRez placeholder page and
  404s every tenant vhost. RapidDNS lists 314 hostnames that used to live there.
- The DNS record for `deakin-starrezportalx` was never repointed.
- The estate moved to `20.41.0.0/16` - `20.47.0.0/16`. Addresses there answer for
  the Deakin vhost and mint tokens, but only sometimes and only briefly.

## The SNI trap

Sending `Host:` alone finds nothing. On a shared box with hundreds of
`server_name` entries, nginx selects the vhost from TLS SNI first; without SNI
you land on the default server, which serves a blog and ignores the header.

Always use `--resolve`, which sends correct SNI while dialling a chosen IP.

## Never match a bare 302

`302` alone accepts the wrong box. Many addresses return
`302 -> https://dataexplorer.azure.com?...&database=StarRezPortalX`; the URL
contains the word, so a substring match passes them too. A real origin returns a
**relative** path.

Match `^location: /StarRezPortalX/` and nothing else. `hunt.sh` does.

## Scanning

    ./hunt.sh
    OUT=hunt2.txt RANGES="20.46" PAR=400 ./hunt.sh

`-P 400 -m 3` completes handshakes. `-P 1500 -m 1` looks faster and finds less,
because loaded Azure front ends miss a one-second deadline.

## Addresses are not stable

Roughly 10% of a sample answer at any moment, and a given address answers for
minutes then stops. A fixed list rots within the hour. Probe fresh before every
run, and keep a sweep going so the reserve never empties.

## The origin denies by source address

A blocked source IP gets `403` at the socket, before headers are read. Spoofing
`X-Forwarded-For` does not help. `403` means wait or change address, not change
the header.

## Header quirks, as of 2026-11-29

- `X-Forwarded-For` is no longer required at the origin; a request without it
  still returns 302. Keep sending it anyway, it keys the rate limiter.
- `CF-Connecting-IP` is now **fatal** at the origin, direct or not. Sending it
  returns 403. `flood.py` no longer sends it.
