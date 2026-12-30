# Varn Kestrel X90: BIOS release notes

Varn, its boards and every other product in these notes are invented for Proofcrow's benchmark.

## 0.80, 12 March 2024

First version for sale. Memory up to DDR4-3200. The DIMM voltage can be set up to 1.50 V.

## 1.10, 9 July 2024

- Memory up to DDR4-3400.
- The Orrin 7 6850 starts with the right cache multiplier.

## 1.22, 22 November 2024

- Memory up to DDR4-4000 on revision 2 boards. Revision 1 boards stay at DDR4-3600.
- The DIMM voltage can be set up to 1.65 V.

## 1.30, 14 February 2025

- Newer microcode, asked for by the processor's maker.
- Known problem: above DDR4-3400 the board doesn't start with command rate 1T and stops at code 55. Use 2T.

## 1.41, 30 June 2025

- Command rate 1T works again above DDR4-3400.
- Known problem: after sleep, adaptive core voltage is 40 mV higher than what was set.

## 2.00, 3 November 2025

- The core voltage after sleep is right again.
- Fan header CHA3 can control pumps.
- After this version the board can't go back to one older than 1.41.
