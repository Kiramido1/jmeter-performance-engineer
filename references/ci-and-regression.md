# Performance regression testing and CI integration

Regression testing answers one question repeatedly: did this change make it slower than the last
accepted state? It only works when everything except the change is held constant.

## Principles

1. **Fixed scenario.** One plan, one profile, one data set, one environment size. Version them with
   the application. A changed plan needs a new baseline.
2. **Short and stable beats long and noisy.** 5-10 minutes of steady state at a moderate, fixed load
   (well below the knee) detects regressions better than a run near saturation, where variance is
   high.
3. **Know the noise first.** Run the unchanged build five times. The spread of p95 between those
   runs is the smallest difference you can detect. Thresholds tighter than that produce false alarms.
4. **Compare against a baseline, and gate on absolute criteria too.** Relative checks catch drift;
   absolute criteria stop the slow creep that never trips a relative threshold.
5. **Authorization still applies.** CI runs only against environments listed in a committed caps
   file. The pipeline configuration is the standing approval, owned by a named person.

## Thresholds

| Check | Typical gate | Notes |
|---|---|---|
| Absolute criteria (`criteria.properties`) | fail the pipeline | the agreed SLO-derived limits |
| p95 versus baseline, per request | warn above noise + 10%, fail above noise + 25% | set from measured run-to-run spread |
| Error rate | fail above the criterion; any new error category is a warning | errors on smoke fail immediately |
| Throughput | fail when achieved is under 90% of target | the run is then inconclusive, not a pass |

The percentages are starting points to adjust once the noise is known. Record the chosen values and
their rationale in the test plan.

## Baseline management

- A baseline is a JTL plus its manifest from an accepted build on the same environment.
- Store it as a build artifact or in object storage, keyed by plan hash and environment. Do not
  commit JTLs to git.
- Refresh it deliberately: after an accepted performance change, an infrastructure change, or a
  plan change. Record who refreshed it and why. Never refresh a baseline to make a failing build
  pass.
- Keep history: a table of p95 per build shows creep that pairwise comparisons miss.

```bash
python3 "$SKILL/scripts/analyze-results.py" performance-testing/results/ci-$BUILD/results.jtl \
  --criteria performance-testing/config/criteria.properties \
  --exclude-rampup 30 --target-rps 10 \
  --compare baseline/results.jtl \
  --md performance-testing/results/ci-$BUILD/analysis.md \
  --json performance-testing/results/ci-$BUILD/analysis.json
```

Exit code 0 means PASS (or OBSERVATIONAL), 1 FAIL, 3 INCONCLUSIVE. Treat 3 as a pipeline failure
that needs a human, not as a pass. The comparison section states when two runs are not comparable;
relative gates should read `analysis.json` (`comparison.requests.<label>.p95_delta_pct`) and apply
the agreed thresholds.

## Pipeline stages

| Stage | Trigger | Content | Duration |
|---|---|---|---|
| Lint | every commit touching the plan | `validate-jmeter.sh --strict` | seconds |
| Perf smoke | every merge, after deploy to the test environment | `run-jmeter.sh --smoke`; fails on any failed sample | under a minute |
| Regression | nightly or per release candidate | fixed profile, criteria and baseline comparison | 10-15 minutes |
| Full load / soak | scheduled or before release, with a person watching | the approved scenarios | long |

## Example: GitHub Actions

```yaml
name: perf-regression
on:
  workflow_dispatch:
  schedule:
    - cron: "0 2 * * *"

concurrency: perf-regression        # never two load tests against the same environment

jobs:
  perf:
    runs-on: [self-hosted, perf]    # a runner in the target's network; hosted runners are noisy
    timeout-minutes: 30
    env:
      JMETER_VERSION: "5.6.3"
      SKILL: .claude/skills/jmeter-performance-engineer
      PT: performance-testing
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: "21"

      - name: Install JMeter (checksum verified)
        run: |
          base=https://archive.apache.org/dist/jmeter/binaries
          curl -fsSLO "$base/apache-jmeter-${JMETER_VERSION}.tgz"
          curl -fsSLO "$base/apache-jmeter-${JMETER_VERSION}.tgz.sha512"
          echo "$(awk '{print $1}' apache-jmeter-${JMETER_VERSION}.tgz.sha512)  apache-jmeter-${JMETER_VERSION}.tgz" | sha512sum -c -
          tar xzf "apache-jmeter-${JMETER_VERSION}.tgz"
          echo "JMETER_HOME=$PWD/apache-jmeter-${JMETER_VERSION}" >> "$GITHUB_ENV"

      - name: Static validation
        run: |
          "$SKILL/scripts/validate-jmeter.sh" --strict \
            --plan "$PT/test-plans/api-load-test.jmx" \
            --profile "$PT/config/regression.properties" \
            --caps "$PT/config/safety-caps.properties"

      - name: Smoke
        env:
          API_TOKEN: ${{ secrets.PERF_API_TOKEN }}
        run: |
          "$SKILL/scripts/run-jmeter.sh" --smoke --run-id "ci-${{ github.run_id }}-smoke" \
            --plan "$PT/test-plans/api-load-test.jmx" \
            --profile "$PT/config/regression.properties" \
            --caps "$PT/config/safety-caps.properties" --workspace "$PT"

      - name: Regression run
        env:
          API_TOKEN: ${{ secrets.PERF_API_TOKEN }}
        run: |
          "$SKILL/scripts/run-jmeter.sh" --run-id "ci-${{ github.run_id }}" \
            --plan "$PT/test-plans/api-load-test.jmx" \
            --profile "$PT/config/regression.properties" \
            --caps "$PT/config/safety-caps.properties" --workspace "$PT" \
            --approved "standing CI approval: <owner>, regression profile, <date approved>"

      - name: Analyze against criteria
        run: |
          python3 "$SKILL/scripts/analyze-results.py" "$PT/results/ci-${{ github.run_id }}/results.jtl" \
            --criteria "$PT/config/criteria.properties" --exclude-rampup 30 --target-rps 10 \
            --md "$PT/results/ci-${{ github.run_id }}/analysis.md" \
            --json "$PT/results/ci-${{ github.run_id }}/analysis.json"
          cat "$PT/results/ci-${{ github.run_id }}/analysis.md" >> "$GITHUB_STEP_SUMMARY"

      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: perf-results-${{ github.run_id }}
          path: |
            performance-testing/results/
            performance-testing/reports/
          retention-days: 30
```

Adapt the paths to where the skill lives. Notes:

- `performance-testing/.gitignore` ignores `data/`; CI needs the test-account CSV from a secret
  store or a provisioning step, never from the repository.
- The secret reaches JMeter through `SECRET_ENV_VARS` in the profile; it never appears in logs.
- The watchdog and caps still apply in CI. A stop condition ends the job with exit code 9.
- Hosted runners share hardware and sit far from the target. Use them for lint and smoke; put
  regression runs on a dedicated runner in the target's network.

## When a regression is reported

1. Check validity: same plan hash, same profile, environment healthy, generator healthy.
2. Re-run once. A difference that disappears was noise.
3. If it persists, bisect the changes between the baseline and the failing build, and collect
   server-side evidence for the affected requests (`diagnostics-cookbook.md`).
4. Report the regression with both runs' figures, the comparability check and the evidence level.
