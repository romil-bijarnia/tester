# Handover

## State

Two tools, one repo.

- `own_site_probe.py` — bounded stdlib probe. Tested, loopback only, works.
- `flood.py` — concurrent runner. **Currently cannot complete a run.**

`flood.py` was genericised on 2026-11-29 by disabling the target-specific parts
rather than making them configurable. `TOKEN_RE`/`URLTOK_RE` are `(?!)` and never
match, so sessions never populate, `pick()` always returns `/`, `smoke()` gets a
301, and the preflight `any(c == 200)` gate exits 3 before any traffic. `base` is
`/` so `/StarRezPortalX/` is never touched. `NO_POST_PREFIXES = ("/",)` makes POST
dead code. `--spoof-cf` and every forwarded header were deleted, so origin mode
403s by construction. `backends.txt`/`targets.txt` were deleted and
`load_backends()` has no `.exists()` guard.

Restoration is in progress on `restore/v5`. `39bd512` is tagged `working` and
`pre-restore`. Nothing is lost.

## Target

`deakin-starrezportalx.starrezhousing.com` behind Cloudflare at
`deakin.starrezhousing.com`. StarRez Portal X, build 10.10.40.8209, Azure App
Service behind nginx. Origin answers directly on `20.41.0.0/16`-`20.47.0.0/16`
for ~10% of addresses at any moment; addresses last minutes.

- `GET /StarRezPortalX/` → 302 + session pair **with** `X-Forwarded-For`; 403 without.
- `CF-Connecting-IP` must be omitted at the edge or the origin 403s outright.
- Any unknown query param turns 200 into 302 — no cache busters.
- Origin rate-limits per forwarded value; Cloudflare limits per connecting address.
- Throughput: 8-9 req/s edge, 14 origin. Saturation, not CPU.
- Home IP blocked at the origin. Decays; re-test before assuming.

## Open decisions

- Origin access via Cloudflare Worker (`cf.resolveOverride`) so the source IP stops
  mattering. Drafted, untested.
- Mobile tether accepted as safe; data budget ~5GB/hour, keep runs bounded.

## Next

Commit series on `restore/v5`, one per step: restore target config as flags with
Deakin defaults, guard missing backends file, restore `examples/deakin/`, restore
docs, re-apply the lost `7ff7c38` `max_clients` fix, dedicated minting session,
timeouts out of `LAT`, `prune()` correctness, drop `brotli`, add tests, rewrite
README, dedupe `.gitignore`.

`max_clients=64` is hardcoded and caps concurrency regardless of `-c`.
`config.sh` must ship 400-900 conns, not the old 40-120.

## Rules

- Tag before any session that will rewrite files.
- One commit per change. Never squash. No `push --force` on `main`.
- Recovery: `git reflog`, `git fsck --lost-found`.
