# Tern 3 owner's manual

## Welcome

Thank you for choosing the Tern 3. Halden Instruments introduced it in 2023. It plays up to 32 notes at once and can hold four different sounds at a time. This manual covers how to connect it, how to make and keep sounds, how to use the sequencer, and what to do when something goes wrong.

Halden Instruments and all its products are invented for Proofcrow's benchmark.

## What is in the box

- Tern 3 synthesizer
- Power supply
- One cable for the computer connection
- This manual
- Warranty card

Keep the box. If the Tern 3 has to be sent for repair, it should travel in its own packaging.

## Safety

Use only the power supply that came with the Tern 3, or one with the same rating. Keep the instrument away from water. Don't open the case: there are no parts inside that you can adjust, and the maker's warranty ends if the seal is broken. Use it at room temperatures of 0 to 40 °C.

## Connecting power

The Tern 3 needs USB-C power delivery, 20 V, at least 45 W. It draws 28 W at most. A supply with a different rating can damage the instrument or make it restart when many notes sound at once.

Connect the supply to the instrument first and to the wall second. Turn on the Tern 3 before the amplifier, and turn off the amplifier before the Tern 3, to avoid a loud thump.

## Audio connections

The Tern 3 has four balanced 6.35 mm jacks (main left/mono, main right, and a second pair). The highest output level is +18 dBu. When only the left/mono jack is used, both sides are mixed into it.

Headphones go into one 6.35 mm and one 3.5 mm jack on the front edge. The headphone level follows the volume knob.

Two balanced inputs on the back can be used as an oscillator, so that outside sound goes through the filters and effects.

## Computer connection

The computer connection is USB-C, MIDI and audio with 12 channels out and 4 in. No driver is needed on current systems. The converters run at 96 kHz, 24 bit.

The delay from pressing a key to hearing the sound is 1.9 ms, measured at the main output.

## MIDI

The Tern 3 has MIDI IN, OUT and THRU on 5-pin sockets. It listens on channel 1 to 4, one for each part, and 16 as the global channel when it leaves the factory. To change the channel, open the MIDI page and turn the dial.

Local control is On by default. Turn it off when a computer sends the Tern 3's own notes back to it, or every note will sound twice.

## Keyboard and pedals

The keyboard has 61 keys with polyphonic aftertouch. There is two jacks, each for a sustain, switch or expression pedal. The Tern 3 works out which way round a pedal is wired when it is turned on, so don't hold the pedal down at that moment.

## Pitch bend and tuning

The pitch bend range is set for each part, 0 to 48 semitones. The whole instrument can be tuned from 400 to 480 Hz for the A above middle C. The factory setting is 440 Hz.

The Tern 3 needs no warm-up before its tuning is steady.

## How a sound is made

Each voice has three oscillators, each analogue-style, wavetable or sample, and a noise source. They pass through two filters in series or side by side, each low-pass, high-pass, band-pass, notch or comb, and then through the amplifier. Two envelopes and two slow oscillators can move almost any setting.

## Voices and parts

The Tern 3 can sound 32 notes at the same time. It has four parts, each with its own sound, and shares the voices between them as they are needed. When all voices are in use, the quietest note is dropped first, and the lowest note is kept.

## Patches

The Tern 3 holds 2048 patches, and 1536 of those places are for your own sounds. Factory patches are locked. Save a copy to change one.

To keep a sound, tap the patch name on the screen, choose SAVE AS, then pick a slot.

## Effects

The Tern 3 runs six effects at a time: two for each part, plus a shared delay and a shared reverb. The longest delay time is 5 seconds. The reverb types are: room, hall, plate, spring and shimmer.

Effect settings are saved with the patch.

## Sequencer

The sequencer has eight tracks of up to 128 steps. 512 patterns can be stored. The tempo runs from 20 to 400 beats per minute.

Press REC to record steps one at a time, or REC and PLAY together to record while the pattern runs.

## Arpeggiator

The arpeggiator has 24 patterns, over one to four octaves. It follows the sequencer's tempo. Turn on HOLD to keep it running after you let go of the keys.

## Clock and sync

The Tern 3 can follow a MIDI clock or an analogue clock. The analogue clock input accepts 1, 2, 4, 24 or 48 pulses per quarter note, set for each clock jack. If patterns drift against other gear, check that both sides use the same number.

## Stuck notes

If a note won't stop, tap HOME three times. That sends a note-off for every key and resets the pedals. If it happens often, look for a loop in the MIDI cabling, or turn local control off.

## Moving patches to a computer

The Tern 3 sends and receives patches as system exclusive messages that begin with F0 00 21 7E 03. A different model ignores them, so patches from another Tern can't be loaded this way.

## Updating the system

Download the file tern3.hup from Halden Instruments. The Tern 3 is updated over the internet from the SYSTEM page, or from a USB stick formatted as exFAT. The update takes about four minutes. Don't switch it off during the update. Your own patches are kept, but make a copy first.

## Factory reset

To put everything back to the way it left the factory, turn the Tern 3 off, hold HOME for five seconds while connecting power, and turn it on. Keep holding until the display says RESET. This erases your own patches and patterns. There is no way to undo it.

## Memory battery

The Tern 3 has no memory battery. Sounds are kept without power. A capacitor keeps the clock running for up to 14 days.

## Care

Wipe the Tern 3 with a dry, soft cloth. Don't use cleaning sprays, alcohol or solvents on the panel or the screen. If a knob crackles, turn it from end to end about twenty times with the power off.

## Specifications

- Notes at once: 32
- Parts: 4
- Keys: 61, polyphonic aftertouch
- Patches: 2048
- Sequencer: 8 x 128 steps, 512 patterns
- Converters: 96 kHz, 24 bit
- Highest output level: +18 dBu
- Power: USB-C power delivery, 20 V, at least 45 W
- Size: 960 x 305 x 90 mm
- Weight: 6.2 kg

## Warranty

The Tern 3 has a warranty of three years from the day it was bought. Keep the receipt. The warranty doesn't cover worn knobs and keys, damage from the wrong power supply, or damage in transport.

## Error messages

### E01

The clock has lost the time, because the Tern 3 was without power for more than 14 days. Set it on the SYSTEM page. No sounds are lost.

### E02

The sample can't be loaded. Samples must be WAV files at up to 96 kHz and no longer than 60 seconds.

### E05

The network password is wrong.

### E09

The USB-C supply can't give 45 W. The Tern 3 still runs, but the screen is dimmed and only 16 notes sound at once.
