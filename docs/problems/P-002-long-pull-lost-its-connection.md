# P-002: A long pull lost its connection

| Field | Value |
| --- | --- |
| Status | Closed, 22 December 2026 |
| Part | Capture |
| Found | 22 December 2026, during the first live capture |
| Guard | `tests/test_live.py::test_transport_retries_dropped_connections` |

## Identify

The first full pull lost its connection (reset by the peer) after 150 pages, which ended the capture.

## Diagnose

Each HTTP request was tried once. A pull of about 190 MB in hundreds of requests over the public internet will meet a transient reset sooner or later. Root cause: no retry at the request level.

## Design

Restart the whole pull on any error: rejected, because it repeats minutes of work and can fail again. Retry each request with backoff, then reject the source as `SOURCE_UNREACHABLE`: chosen, because it recovers from short faults and still fails clearly on a real outage.

## Push through

Each request (count, page or download) is tried several times, waiting `backoff_seconds`, then twice that, before the source is rejected. Pages run three at a time. The next capture completed in about three minutes.

## Never again

A test drops connections in a fake transport and checks that the request is retried. Lesson: a network call in a scheduled job needs a retry policy and a clear failure.
