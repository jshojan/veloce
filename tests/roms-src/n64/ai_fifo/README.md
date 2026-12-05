# Original N64 AI FIFO register corpus

This MIT licensed assembler emits an original marked cartridge with no SDK,
firmware or commercial bytes. Guest instructions write the audio-interface
registers and stream actual register observations into a host-owned file. There
are no expected results or pass verdicts in the cartridge.

All **2,304/2,304 cases** match **62,208 guest values**: raw lengths 0–255 and 32 upper boundary values ×
DMA enable clear/set × MI mask clear/set × a second buffer absent/present.
Each row captures length, selected status fields, MI source, all four write-only
length mirrors and CPU Cause. Reserved high bits are supplied to length/control
writes. COUNT/WC/BC and analog/serial timing are unscored. DMA is frozen while
printing; the prior FIFO drains before the next case. This domain is not the
entire independent length/address/rate/queue product. The component separately
checks every 18-bit length and aligned 24-bit address field.

The independent host oracle uses arithmetic rather than CPU or assembler field
helpers. An executed length mutation fails all 128 reduced cases. Twenty-seven field
mutations each fail one row; seven malformed streams produce ERROR. Identity,
domain, count, widths, completion and trailer validation reject incomplete output.
Raw files/reports are under `build/artifacts/owned/n64_ai_fifo/`; source/image
hashes are in the ROM manifest.

```bash
python3 tests/roms-src/build.py --original-only --check
cmake --build build --target veloce n64_plugin n64_ai_test -j
ctest --test-dir build -R '^n64_(ai_fifo|ai_test)$' --output-on-failure
```

The functional model follows [AI documentation](https://n64brew.dev/wiki/Audio_Interface?action=raw)
and [libdragon register definitions](https://libdragon.dev/ref/group__lowlevel).
Physical IRQ/FIFO latency, status clock fields, serial-bit corruption, analog
behavior, dynamic rate phases, full RSP audio and retail compatibility remain
unverified. The original program tests the declared profile; it has not been
run on a physical console.

After the initial captures, the guest acknowledges the AI interrupt and
writes a third length. It records the resulting front length, selected
status fields, and MI source. This covers a new buffer starting on an
empty FIFO, a second buffer being queued, and a write while both slots
are occupied. The guest then acknowledges the interrupt again and starts DMA. For a full
FIFO it waits for FULL to clear and captures the promoted buffer length,
status and reasserted MI interrupt. For a single buffer it waits for BUSY
to clear and checks that no new interrupt arrives. These observations cover
FIFO transitions in the functional model. PCM content and physical timing
are outside this check.

The promotion capture also records CPU Cause with the AI mask clear and
set. After acknowledging AI again, the guest records MI source and CPU
Cause to verify that both pending bits clear.

After acknowledging the promotion interrupt, the guest resumes DMA and
waits for the final buffer to finish. It captures LENGTH, selected STATUS
bits, MI source, and CPU Cause to check that the FIFO drains without
reasserting the interrupt.

Each FIFO poll has a guest-side iteration limit. If the FIFO stalls, the
ROM writes a stage-specific diagnostic to the result file and terminates.
The runner exercises this by disabling sample advancement with a buffer
still queued and requiring the final-drain timeout diagnostic.

With a buffer pending, the guest disables DMA, sets the DAC divider to
zero, and waits through 1,024 loop iterations. It captures LENGTH,
selected STATUS bits, and the MI source before resuming DMA. This checks
that a running sample clock does not advance the disabled transfer.

The optional `--ignore-dma-enable-mutant /path/to/isolated/bin/veloce`
check runs the reduced ROM against a core that ignores DMA enable in its
sample tick. To reproduce the fault, remove the `!control` condition in
`AudioInterface::tick` in a separate build and place that plugin in
`cores/` beside the isolated executable. The runner starts each frontend
in its binary directory and records the isolated result separately.
All 128 reduced cases must disagree with the baseline oracle.
