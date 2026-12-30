# Tern 2 owner's manual

## Welcome

Thank you for choosing the Tern 2. Halden Instruments introduced it in 2018. It plays up to 16 notes at once and can hold two different sounds at a time. This manual covers how to connect it, how to make and keep sounds, how to use the sequencer, and what to do when something goes wrong.

Halden Instruments and all its products are invented for Proofcrow's benchmark.

## What is in the box

- Tern 2 synthesizer
- Power supply
- One cable for the computer connection
- This manual
- Warranty card

Keep the box. If the Tern 2 has to be sent for repair, it should travel in its own packaging.

## Safety

Use only the power supply that came with the Tern 2, or one with the same rating. Keep the instrument away from water. Don't open the case: there are no parts inside that you can adjust, and the maker's warranty ends if the seal is broken. Use it at room temperatures of 5 to 40 °C.

## Connecting power

The Tern 2 needs 12 V DC, 2 A, centre positive. It draws 19 W at most. A supply with a different rating can damage the instrument or make it restart when many notes sound at once.

Connect the supply to the instrument first and to the wall second. Turn on the Tern 2 before the amplifier, and turn off the amplifier before the Tern 2, to avoid a loud thump.

## Audio connections

The Tern 2 has two balanced 6.35 mm jacks (left/mono and right). The highest output level is +10 dBu. When only the left/mono jack is used, both sides are mixed into it.

Headphones go into one 6.35 mm jack on the front edge. The headphone level follows the volume knob.

A stereo 3.5 mm input on the back mixes into the output. It can't be sent through the filter.

## Computer connection

The computer connection is USB type B, MIDI and stereo audio. No driver is needed on current systems. The converters run at 48 kHz, 24 bit.

The delay from pressing a key to hearing the sound is 3.1 ms, measured at the main output.

## MIDI

The Tern 2 has MIDI IN, OUT and THRU on 5-pin sockets. It listens on channel 1 for part A and 2 for part B when it leaves the factory. To change the channel, open the MIDI page and turn the dial.

Local control is On by default. Turn it off when a computer sends the Tern 2's own notes back to it, or every note will sound twice.

## Keyboard and pedals

The keyboard has 61 keys with channel aftertouch. There is one jack for a sustain pedal and one for an expression pedal. The Tern 2 works out which way round a pedal is wired when it is turned on, so don't hold the pedal down at that moment.

## Pitch bend and tuning

The pitch bend range is 2 semitones. The whole instrument can be tuned from 415 to 466 Hz for the A above middle C. The factory setting is 440 Hz.

The Tern 2 needs no warm-up before its tuning is steady.

## How a sound is made

Each voice has two wavetable oscillators, a sub oscillator and a noise source. They pass through a multimode filter: 12 or 24 dB low-pass, high-pass and band-pass, and then through the amplifier. Two envelopes and two slow oscillators can move almost any setting.

## Voices and parts

The Tern 2 can sound 16 notes at the same time. It has two parts, each with its own sound, and shares the voices between them as they are needed. When all voices are in use, the quietest note is dropped first, and the lowest note is kept.

## Patches

The Tern 2 holds 512 patches, and 256 of those places are for your own sounds. Factory patches can be overwritten, and brought back from the RESTORE menu.

To keep a sound, hold WRITE for one second, name the patch, then press ENTER.

## Effects

The Tern 2 runs three effects at a time, in any order. The longest delay time is 1.4 seconds. The reverb types are: room, hall and plate.

Effect settings are saved with the patch.

## Sequencer

The sequencer has two tracks of up to 64 steps. 128 patterns can be stored. The tempo runs from 30 to 300 beats per minute.

Press REC to record steps one at a time, or REC and PLAY together to record while the pattern runs.

## Arpeggiator

The arpeggiator has 12 patterns, over one to four octaves. It follows the sequencer's tempo. Turn on HOLD to keep it running after you let go of the keys.

## Clock and sync

The Tern 2 can follow a MIDI clock or an analogue clock. The analogue clock input accepts 24 or 48 pulses per quarter note, set in the clock menu. If patterns drift against other gear, check that both sides use the same number.

## Stuck notes

If a note won't stop, press SHIFT and STOP together. That sends a note-off for every key and resets the pedals. If it happens often, look for a loop in the MIDI cabling, or turn local control off.

## Moving patches to a computer

The Tern 2 sends and receives patches as system exclusive messages that begin with F0 00 21 7E 02. A different model ignores them, so patches from another Tern can't be loaded this way.

## Updating the system

Download the file TERN2.BIN from Halden Instruments. The Tern 2 is updated from a USB stick formatted as FAT32. The update takes about three minutes. Don't switch it off during the update. Your own patches are kept, but make a copy first.

## Factory reset

To put everything back to the way it left the factory, turn the Tern 2 off, hold SHIFT and MENU, and turn it on. Keep holding until the display says RESET. This erases your own patches and patterns. There is no way to undo it.

## Memory battery

Memory is kept by a CR2032 coin cell in a holder. It lasts about seven years.

## Care

Wipe the Tern 2 with a dry, soft cloth. Don't use cleaning sprays, alcohol or solvents on the panel or the screen. If a knob crackles, turn it from end to end about twenty times with the power off.

## Specifications

- Notes at once: 16
- Parts: 2
- Keys: 61, channel aftertouch
- Patches: 512
- Sequencer: 2 x 64 steps, 128 patterns
- Converters: 48 kHz, 24 bit
- Highest output level: +10 dBu
- Power: 12 V DC, 2 A, centre positive
- Size: 945 x 290 x 92 mm
- Weight: 5.6 kg

## Warranty

The Tern 2 has a warranty of two years from the day it was bought. Keep the receipt. The warranty doesn't cover worn knobs and keys, damage from the wrong power supply, or damage in transport.

## Error messages

### E01

The memory battery is low. Turn the Tern 2 off, open the small door underneath and fit a new CR2032. You have about two minutes before the memory is lost.

### E02

The USB stick can't be read. Format it as FAT32.

### E05

The two parts together need more effects than there are. Turn one effect off.

### E09

The power supply gives too little current. Use the supply that came with the instrument.
