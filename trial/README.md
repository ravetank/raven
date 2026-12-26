# The app's window: what the trial showed

December 26, 2026, on GitHub's Windows Server 2025 and Ubuntu 24.04 machines. A page of the app's
kind was shown in a small window made with Tauri 2.13, and pictures were taken from the first moment.

| | Windows | Linux |
| --- | --- | --- |
| Size of the program | 3.4 MB | 5.5 MB |
| First picture of the window | dark, after 0.06 s | dark |
| White at any moment | none | none |
| Words that stream in | every 0.15 s, as sent | the same |
| Stop | reaches the server at once | the same |
| Shortcuts with Ctrl and Alt | arrive | arrive |
| Dialogs, nesting, containers, popovers | there | there |
| Memory, window and web view together | about 560 MB | about 420 MB |

**The choice: Tauri.** One web interface, served by Raven itself, in this window. The same pages open in a
browser, on a phone too, and nothing has to be written twice.

What it taught:

- On Linux without a graphics card the window stayed empty until `WEBKIT_DISABLE_DMABUF_RENDERER=1`. The window now sets that itself.
- On Linux it took 26 seconds to appear, because that machine has no session bus and three questions to it ran into their time limit. To be tried again with one.
- Both web views show a PDF as a white sheet with light buttons of their own, and can't mark words in it. So the app draws the pages itself.
- Copying without a click asks for a permission on Windows. The app only copies when a button was pressed.

Not tried: Windows 10, and a computer with a real graphics card. GitHub has neither.
