# U-Boot / APPSBL dumps

## mbe70_appsbl_3f28e410.bin
- Source: Linksys **MBE70** (`linksys,mbe70`), p18 `0:APPSBL`, read-only dump via root SSH (2026-12-23).
- sha256: `3f28e410130f493214f6edb8afcc81ab664446f66757d7768125bc7d8437bf4d`, 786432 B.
- U-Boot 2016.01, built **Oct 02 2023**, CBT `[IPQ9574].[SPF12.1].[CS1]`.
- Verified present (offline string/table analysis): hush parser (`HUSH_VERSION`),
  `test` command (`minimal test like /bin/sh`), `[`, `itest`, and the full hush
  keyword set `if fi then else elif for in do done while until`.
- NOTE: this is a DIFFERENT binary from the fused retail MBE7000 APPSBL
  (sha256 `03a4684a…`, built Feb 20 2024). Same CBT line, 4 months apart. The
  retail bytes are not currently obtainable (see HARDWARE-TEST-LEARNINGS §7).
