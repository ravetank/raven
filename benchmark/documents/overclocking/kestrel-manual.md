# Varn Kestrel X90 manual

## Memory slots

The board has eight slots on four channels. With four modules, use the grey slots, A1 to D1. With eight modules the highest speed the maker promises is DDR4-2933.

## Revisions

The revision is printed next to the 24-pin connector. Revision 1 was sold until August 2024. Revision 2 has thicker copper under the memory slots.

## Power

The board has two 8-pin processor connectors. One of them is enough up to 300 W. Above that, both have to be connected.

## Codes on the display

| Code | Meaning | First thing to try |
|---|---|---|
| 00 | The processor doesn't start | Clear the settings, then check the pins of the socket |
| 55 | Memory not found or not trained | Lower the memory speed or use command rate 2T |
| 79 | The clock chip gives no signal | Take the battery out for ten minutes |
| b4 | A USB device blocks the start | Unplug everything but the keyboard |

## Switches at the edge

- SLOW holds the processor at 1.2 GHz while it is on. It is meant for setting up runs with dry ice.
- LN2 raises the limits of the core voltage from 1.70 V to 1.95 V and turns off the overheating protection. Don't use it with a fan or water.

## Clearing the settings

Press the CLR button on the back for five seconds with the power off. Profiles that were saved in the board stay there.
