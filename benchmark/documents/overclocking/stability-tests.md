# What counts as stable

## The rule since January 2025

A setting for daily use has to pass all three:

1. Cairn loop for 60 minutes, for the cores.
2. Latch to 400 percent, for the memory.
3. Ferry for 8 hours, for the cache and everything together.

Before 2025 I only ran the Cairn loop for 30 minutes. That was too little: a setting that failed after 41 minutes would have counted as stable.

## What each one misses

Latch never finds a cache that is too fast. Ferry does, usually in the third hour. The Cairn loop finds neither memory errors nor cache errors.

## For contests

Nothing but the run itself has to hold. A setting that lasts four minutes is fine.
