# AgentDevLog Pro

Pro adds three commands on top of the free Community core. All three are
**local-only**, stdlib-only, and verified by the automated test suite
(`tests/test_v23_pro.py`).

```bash
# one-time license setup (offline signed key, no server call)
export DEVLOG_LICENSE="ADL2.…"          # or: ~/.devlog/license.txt
agentdevlog pro license --check         # → OK: pro license · <name> · 到期 <date>
```

Without a valid license, Pro commands print `PRO_REQUIRED` and exit **3**.
Free commands (`init / append / check / query / claim / release / capsule /
ack / workspace / integrate / policy / dashboard / hooks`) never check the
license and are unaffected.

## 1. `pro radar-scan` — advanced conflict analysis

Scans the whole project in three dimensions and returns a risk matrix:

| Finding kind | Severity | What it catches |
|---|---|---|
| `agent_collision` | critical | two agents writing the same files/paths right now |
| `claim_dirty_overlap` | high | a claim on files that are dirty in git (uncommitted work about to clash) |
| `stale_claim` | low | claims whose TTL expired but were never released |

```bash
agentdevlog pro radar-scan --dir .           # human-readable
agentdevlog pro radar-scan --dir . --json    # {risk_score, risk_level, findings:[…]}
```

`risk_level` ∈ `clean / watch / high / critical`; each finding carries a
concrete `hint` (who to notify, what to release).

## 2. `pro analytics` — fleet historical report

Turns the append-only log into management numbers:

```bash
agentdevlog pro analytics --dir . [--json]
```

- entries, span days, entries/day, per-agent workload
- state distribution (GO / WIP / BLOCKED / HOLD), open WIP count and **median WIP age**
- handover count (`state:GO` entries) and estimated time saved —
  **transparent formula**: `handovers × 10 min` (conservative end of the
  8–15 min context-rebuild baseline), printed with every report; adjust freely.
- last-10-days activity histogram

## 3. `pro watch` — automation workflow

Periodic sweep loop for teams that want the log self-maintaining:

```bash
agentdevlog pro watch --dir . --interval 300        # daemon-ish loop
agentdevlog pro watch --dir . --once --out notes/   # single tick (CI / cron)
```

Each tick: expires stale claims, flags zombie sessions, appends a digest to
`DEVLOG.notes/watch-<stamp>.md`. `--once` makes it cron/Task-Scheduler friendly
and deterministic for testing.

## License scheme (why it cannot be self-issued)

- Format: `ADL2.<b64url(payload)>.<b64url(sig)>`, payload
  `{"n":"<name>","t":"pro","e":"YYYY-MM-DD"|"never"}`.
- Signature: RSA-FDH over `MGF1(SHA256("ADL2|"+payload), 256B)` (top bit
  cleared so the representative is < n), 2048-bit key, verified locally with
  `pow(sig, 65537, n)` against the embedded public modulus.
- The **private exponent never ships** — there is no `issue` API in the
  product module (asserted by `test_no_self_issue_api`), so editing the source
  cannot mint keys. Issuance is a separate private script held by the vendor.

## Testing

```bash
python -X utf8 tests/test_v23_pro.py      # 11 tests: license valid/tampered/payload-swap/
                                          # expired/garbage/no-self-issue, gate exit 3,
                                          # radar/analytics/watch against a real git repo
```

Fixtures `tests/fixtures/license_valid.txt` (expires 2099) and
`license_expired.txt` (expired 2000) are public keys safe to commit.
