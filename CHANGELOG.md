# Changelog

## 0.1.0

First release.

- `complete()` completes the flow record of a gauge: missing days, the years after it closed, and
  the years before it opened. It finds the gauges that can help and loads their flows.
- `at()` estimates the flow at a place that never had a gauge.
- `fill()` does it with your own tables.
- Every estimated day is marked and has a range. `hide` tests the estimates on measured years.
- `gauges()` lists 78,459 gauges in 27 countries, and tells when many of them opened and closed.
