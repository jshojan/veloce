# Original N64 SP DMA register corpus

This MIT licensed Python assembler emits an original marked N64 cartridge,
without SDK, firmware or commercial bytes. Guest code initializes RAM and SP
byte ramps (with a distinct IMEM pattern), writes SP transfer registers and
captures actual first, interior, and last bytes, final SP and RDRAM pointers, both length aliases, status, full and busy into
register-output files. Guest code contains no expected data or pass verdict.

All **94,112/94,112 cases** match **1,035,232 guest values**. The 65,536 single-row cases cover both directions ×
both SP banks × start offsets 0, 8, 4080 and 4088 × every 12-bit raw length.
Another 12,288 cases cover all 256 row counts for eight-byte rows
and skips of 0, 8, and 16 bytes across the same directions, banks, and starts.
A further 16,288 cases cover the remaining aligned skips at 2 and 256 rows.
The ROM checks endpoints, one interior byte, and register readback.
For multirow transfers it samples byte three of row floor(count / 2),
using distinct RAM source data to test the selected interior offset.
Source/destination low address bits are deliberately nonzero. Lengths round up
to eight-byte multiples; bank crossing wraps within the selected 4 KiB bank.
The host oracle uses arithmetic independently of the core and assembler helpers.
An executed length-bit mutation fails all 416 reduced cases. Eleven field mutations
fail one row each, and seven invalid streams produce ERROR. Strict identity,
domain, width, count, completion and trailer checks reject incomplete output.
Raw observations and reports remain under `build/artifacts/owned/n64_sp_dma/`;
source/image hashes are in the manifest.

The ROM measures transfer endpoints and the declared control fields. The C++
component additionally checks all transferred bytes and untouched RAM/bank guards
for that length/bank/direction domain. It checks 262,144 transfers covering every
8-bit count × every aligned 12-bit skip × both directions, with eight-byte rows.
These row tests do not exhaust the independent length × count × skip product.
It also checks real CPU-cache staleness, state replay, bounds/stride rejection,
interrupts and loaded-plugin integration.

```bash
python3 tests/roms-src/build.py --original-only --check
cmake --build build --target veloce n64_plugin n64_sp_test -j
ctest --test-dir build -R '^n64_(sp_dma|sp_test)$' --output-on-failure
```

Behavior follows the [RSP programmer guide](https://bukosek.si/hardware/collection/sgi-o2/n64-rsp-programmers-guide.pdf)
and author's [DMA hardware tests](https://github.com/thelemmy/nemu64-test/blob/main/src/tests/sp_memory/dma.rs).
External test code was read, not copied or executed here. Transfers settle
synchronously; busy/full queues and physical clocks are not modeled. DMA outside
implemented RAM and non-eight-byte skips reject atomically. Other address/length
readback profiles, open-bus values, unaligned skip behavior and physical validation remain
pending. RSP execution, graphics/audio and retail playability remain unverified.

The guest seeds the interior destination before each transfer so a repeated
case cannot pass using stale data. With an isolated N64 plugin modified to
skip row floor(count / 2) for transfers longer than two rows, the grader
rejected all 20,336 affected cases. The regular plugin passed all 94,112.

Pass `--skip-middle-row-mutant /path/to/isolated/bin/veloce` to check the
same fault again. Put the modified N64 plugin in that frontend's sibling
`cores/` directory. The runner starts each frontend in its own binary
directory, saves the mutant's raw output and JSON verdict separately, and
checks every field against the fault oracle. The 20,336 affected cases
must retain the seeded interior destination byte, while all other captures
must match the regular transfer.

For strided writes with more than one row, the guest seeds and captures
the first byte between the first two rows. The capture verifies that
the DMA leaves that gap byte intact.
