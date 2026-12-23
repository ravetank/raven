# Studio notes

## Cabling, March 2026

Tern 3 main outputs go to Dunlin 4 inputs 3 and 4. The Tern 3 can put out +18 dBu and the Dunlin takes +20 dBu, so there is no need to turn the Tern down.

Tern 1 goes through the small mixer, because it is unbalanced and hums on the long cable.

## Sync that finally works

The Sandpiper is the master. It sends 24 pulses on its clock output. Tern 2 is set to 24, not 48. When it was on 48 it ran at half speed.

The Tern 3 follows MIDI clock from the computer instead, so I only have one analogue cable.

## Power supply mix-up

I wrote TERN 1 ONLY on the 9 V supply with a paint pen. It is the only centre negative supply in the room.

## Patches I keep going back to

- Tern 2, user 114: Wet Slate. The pad from the second track of the winter set.
- Tern 3, user 0402: Glass Oar. Needs the shimmer reverb, so the project has to stay at 48 kHz.
- Tern 1, user 31: Brass Teeth.

## Things to fix

- Sandpiper pad 7 triggers twice. Try the RETRIGGER setting first.
- The Tern 1 shows E01 every time it is turned on.
- Headphone hum on the Tern 2, serial T2-04417, whenever USB is plugged in.
