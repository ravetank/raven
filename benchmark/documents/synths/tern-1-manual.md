# Tern 1 owner's manual

## Welcome

Thank you for choosing the Tern 1. Halden Instruments introduced it in 2014. It plays up to 8 notes at once and can hold one sound at a time. This manual covers how to connect it, how to make and keep sounds, how to use the sequencer, and what to do when something goes wrong.

Halden Instruments and all its products are invented for Proofcrow's benchmark.

## What is in the box

- Tern 1 synthesizer
- Power supply
- One cable for the computer connection
- This manual
- Warranty card

Keep the box. If the Tern 1 has to be sent for repair, it should travel in its own packaging.

## Safety

Use only the power supply that came with the Tern 1, or one with the same rating. Keep the instrument away from water. Don't open the case: there are no parts inside that you can adjust, and the maker's warranty ends if the seal is broken. Use it at room temperatures of 5 to 35 °C.

## Connecting power

The Tern 1 needs 9 V DC, 1.5 A, centre negative. It draws 11 W at most. A supply with a different rating can damage the instrument or make it restart when many notes sound at once.

Connect the supply to the instrument first and to the wall second. Turn on the Tern 1 before the amplifier, and turn off the amplifier before the Tern 1, to avoid a loud thump.

## Audio connections

The Tern 1 has two unbalanced 6.35 mm jacks (left/mono and right). The highest output level is +4 dBu. When only the left/mono jack is used, both sides are mixed into it.

Headphones go into one 6.35 mm jack on the back. The headphone level follows the volume knob.

The Tern 1 has no audio input.

## Computer connection

The computer connection is USB type B, MIDI only. No driver is needed on current systems. The converters run at 44.1 kHz, 16 bit.

The delay from pressing a key to hearing the sound is 4.8 ms, measured at the main output.

## MIDI

The Tern 1 has MIDI IN, OUT and THRU on 5-pin sockets. It listens on channel 1 when it leaves the factory. To change the channel, open the MIDI page and turn the dial.

Local control is On by default. Turn it off when a computer sends the Tern 1's own notes back to it, or every note will sound twice.

## Keyboard and pedals

The keyboard has 49 keys with no aftertouch. There is one jack for a sustain pedal. The Tern 1 works out which way round a pedal is wired when it is turned on, so don't hold the pedal down at that moment.

## Pitch bend and tuning

The pitch bend range is 2 semitones. The whole instrument can be tuned from 432 to 448 Hz for the A above middle C. The factory setting is 440 Hz.

The Tern 1 needs ten minutes before its tuning is steady.

## How a sound is made

Each voice has two analogue-style oscillators and a noise source. They pass through a 24 dB low-pass filter, and then through the amplifier. Two envelopes and two slow oscillators can move almost any setting.

## Voices and parts

The Tern 1 can sound 8 notes at the same time. It plays one sound at a time. When all voices are in use, the quietest note is dropped first, and the lowest note is kept.

## Patches

The Tern 1 holds 128 patches, and 64 of those places are for your own sounds. Factory patches can't be overwritten.

To keep a sound, press WRITE, choose a user slot with the dial, then press WRITE again.

## Effects

The Tern 1 runs one effect at a time: chorus, delay or reverb. The longest delay time is 680 ms. The reverb types are: hall only.

Effect settings are saved with the patch.

## Sequencer

The sequencer has one track of up to 16 steps. 32 patterns can be stored. The tempo runs from 40 to 240 beats per minute.

Press REC to record steps one at a time, or REC and PLAY together to record while the pattern runs.

## Arpeggiator

The arpeggiator has 6 patterns, over one to four octaves. It follows the sequencer's tempo. Turn on HOLD to keep it running after you let go of the keys.

## Clock and sync

The Tern 1 can follow a MIDI clock or an analogue clock. The analogue clock input accepts 24 pulses per quarter note. If patterns drift against other gear, check that both sides use the same number.

## Stuck notes

If a note won't stop, press SHIFT and PLAY together. That sends a note-off for every key and resets the pedals. If it happens often, look for a loop in the MIDI cabling, or turn local control off.

## Moving patches to a computer

The Tern 1 sends and receives patches as system exclusive messages that begin with F0 00 21 7E 01. A different model ignores them, so patches from another Tern can't be loaded this way.

## Updating the system

Download the file TERN1.SYS from Halden Instruments. The Tern 1 is updated as a MIDI system exclusive file sent from a computer at the normal speed. The transfer takes about eleven minutes. Don't switch it off during the update. Your own patches are kept, but make a copy first.

## Factory reset

To put everything back to the way it left the factory, turn the Tern 1 off, hold WRITE and OCTAVE DOWN, and turn it on. Keep holding until the display says RESET. This erases your own patches and patterns. There is no way to undo it.

## Memory battery

Memory is kept by a CR2032 coin cell that is soldered in place. It lasts about five years.

## Care

Wipe the Tern 1 with a dry, soft cloth. Don't use cleaning sprays, alcohol or solvents on the panel or the screen. If a knob crackles, turn it from end to end about twenty times with the power off.

## Specifications

- Notes at once: 8
- Parts: 1
- Keys: 49, no aftertouch
- Patches: 128
- Sequencer: 1 x 16 steps, 32 patterns
- Converters: 44.1 kHz, 16 bit
- Highest output level: +4 dBu
- Power: 9 V DC, 1.5 A, centre negative
- Size: 780 x 262 x 88 mm
- Weight: 4.1 kg

## Warranty

The Tern 1 has a warranty of two years from the day it was bought. Keep the receipt. The warranty doesn't cover worn knobs and keys, damage from the wrong power supply, or damage in transport.

## Error messages

### E01

The memory battery is low. Copy your patches to a computer and have the battery replaced by a service centre, because it is soldered in.

### E02

The last MIDI transfer was damaged. Send the file again.

### E05

The keyboard doesn't answer. Turn the Tern 1 off for a minute. If the error returns, it needs service.

### E09

The instrument is too hot. Turn it off and let it cool for half an hour.
