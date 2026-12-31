# Plan

1. **Feasibility** (done, see [design notes](design-notes.md#feasibility-results)).
2. **Engine and model** (done on public recordings, see [benchmark](benchmark.md)). Still to do:
   measure with the real satellite microphone and tune the threshold.
3. **Design** (done, see [design notes](design-notes.md)).
4. **Recognition and enrollment by talking** (done in 0.1.0, see [testing](testing.md)).
5. **Next**: first installation on a real home, latency on its hardware, accuracy with its voices.

Every change to the home instance needs a backup, a confirmation and a way back.

## Hosting candidates still to measure

1. An add-on on the Home Assistant host.
2. Another machine on the local network.
3. A cloud container service, such as Cloud Run, if local is too slow. Not tried.
