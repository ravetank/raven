# RAVEN — Next Session Brief

> Feed this file to Claude Sonnet at the start of each session.
> The README.md covers full architecture, script reference, and troubleshooting.
> This file covers live state, immediate priorities, and pending work.

---

## What Raven Is

Local RAG platform on MASAMUNE (WSL2 Ubuntu 24.04). Exposes an OpenAI-compatible
API at `localhost:8765` that Open WebUI, SillyTavern, and RisuAI connect to.
Full architecture in README.md. Code at: https://github.com/jacksonstrut/raven

**Active model:** Mistral Small 3 24B v3.1 Instruct EXL3 5bpw via TabbyAPI (Windows :5000)
**Embedding:** qwen3-embedding:0.6b via Ollama (WSL2)
**Reranker:** cross-encoder/ms-marco-MiniLM-L-6-v2 on cuda:1 (RTX 3090)

---

## Grok Build Is Our Research Minion

Jackson has a free month of Grok Build (xAI's agentic coding tool, 2M context).
It's been used successfully for corpus research — finding PDF URLs, YouTube channel
URLs, and documentation sources. It is NOT used for code changes (too risky on the
live codebase). Use it for research/discovery tasks, bring results back to Claude.

**Prompts already run:**
- ✅ Prompt 1: PDF manual URLs for all gear
- ✅ Prompt 2: YouTube channel URLs for all relevant creators
- ⏳ Prompt 3 (pending): Pioneer/DJ gear PDF URLs
- ⏳ Prompt 4 (pending): Software docs with no PDF (loopMIDI, Bome, VB-Audio, Nestdrop, AEON)
- ⏳ Prompt 5 (pending): Verify YouTube channel handles + missing channels

---

## Current Corpus State

Run this to see live vector counts:
```bash
cd ~/projects/rag
uv run python -c "
import chromadb
from config.settings import CHROMA_DIR
client = chromadb.PersistentClient(path=str(CHROMA_DIR))
for col in sorted(client.list_collections(), key=lambda c: c.count(), reverse=True):
    print(f'{col.count():>6} vectors — {col.name}')
"
```

| Collection | Status | Source |
|---|---|---|
| `streamerbot_docs` | ✅ ingested | docs.streamer.bot (2272 pages) |
| `audacity_manual` | ✅ ingested | manual.audacityteam.org |
| `hardware_manuals` | ✅ ingested | K:\...\Hardware-Manuals-&-Guides (82 files) |
| `ableton_yt` | ✅ ingested | 492 Ableton tutorial transcripts |
| `sammi_docs` | ✅ ingested | sammi.solutions/docs |
| `jack_docs` | ✅ ingested | jackaudio.org |
| `risuai_docs` | ✅ ingested | deepwiki.com/kwaroran/RisuAI |
| `risuai_github` | ✅ ingested | GitHub issues/discussions/releases (503 items) |
| `obs_studio` | ✅ ingested | deepwiki.com/obsproject/obs-studio |
| `obs_docs` | ✅ ingested | docs.obsproject.com |

---

## YouTube Channels — Metadata Fetched, Transcripts Pending

These channels have been identified. Metadata fetch + title curation + transcript
download still needed for all of them.

```bash
# Get metadata + print titles for curation:
uv run python yt_fetch_metadata.py --channel "URL" --out channel_metadata.json --print-titles > channel_titles.txt
# Then curate titles.txt (delete what you don't want)
# Then fetch transcripts:
uv run python yt_fetch_transcripts.py --metadata channel_metadata.json --titles channel_titles.txt --out data/raw/channel_name
# Then ingest:
uv run python -m app.ingest --corpus channel_name
```

**Channel list (from Grok research):**
```
https://www.youtube.com/@REAPERMania/videos          # Kenny Gioia — gold standard Reaper tutorials
https://www.youtube.com/@loopop/videos               # Synth deep dives
https://www.youtube.com/@unfa00/videos               # Linux audio / JACK
https://www.youtube.com/@UnitE808/videos             # Roland TR-8S deep dives
https://www.youtube.com/@choppedstrandaudio4561/videos
https://www.youtube.com/@umonox/videos               # TR-8S comprehensive
https://www.youtube.com/@RickyTinez/videos           # E-RM Multiclock / DAW sync
https://www.youtube.com/@sweetwater/videos
https://www.youtube.com/@Crossfader/videos           # DJ workflows
https://www.youtube.com/@digitaldjtips/videos
https://www.youtube.com/@sonicstate/videos
https://www.youtube.com/@mattingramsound/videos      # Behringer X32
https://www.youtube.com/@ArturiaOfficial/videos
https://www.youtube.com/@rolandglobal/videos
https://www.youtube.com/@genelec/videos
https://www.youtube.com/@dbxprofessional/videos
https://www.youtube.com/@ikmultimedia/videos
https://www.youtube.com/@Akai_Pro/videos
https://www.youtube.com/@ReloopDJcom/videos
https://www.youtube.com/c/RolandSupportChannel/videos  # Product tutorials with subtitles
https://www.youtube.com/c/exeldro/videos             # OBS plugin author (highly technical)
https://www.youtube.com/channel/UC7NKXtXdTBfrBnP0LRrHEFg/videos  # Magic Music Visuals
```

**Note:** OBS Project channel already has metadata fetched.
Ableton channel: 695 videos, 492 transcripts downloaded, ✅ ingested.

---

## PDFs Still To Download

All PDFs from K:\ get processed via:
```bash
TORCH_DEVICE="cuda:1" uv run python preprocess.py --input /mnt/k/path/to/folder --out data/raw/corpus_name
uv run python -m app.ingest --corpus corpus_name
```

**Already have locally (K:\):** All Roland hardware, Arturia Beatstep Pro, Behringer X32
(+ FX tutorials), DBX 266XL, E-RM Multiclock, Genelecs, KRK Rokit, IK Uno Synth,
Ableton 11 manual (process this next session).

**Still to download:**
- Roland TR-8S Reference Manual v3.00 (separate from Owner's Manual — huge, worth having)
- Roland Fantom-X8 Parameter Guide (separate from Owner's Manual)
- Pioneer CDJ-3000 manual
- Pioneer DJM-V10 manual
- Rekordbox manual
- Bome MIDI Translator Pro manual (`https://download.bome.com/manuals/miditranslator_manual.pdf`)
- VB-Audio Voicemeeter Potato manual (`https://vb-audio.com/Voicemeeter/VoicemeeterPotato_UserManual.pdf`)
- VB-Audio Matrix manual (`https://vb-audio.com/Matrix/`)
- Allen & Heath ZED-14 user guide
- Apogee Quartet user guide
- Rane SL3 operator's manual
- DBX DriveRack PA2 manual
- AKAI APC40 MkII user guide
- Native Instruments Maschine MK2 manual
- Ableton Push 2 manual
- M-Audio ProFire 610 user guide

---

## GitHub Repos To Scrape

```bash
cd ~/projects/rag
uv run python github_scraper.py --repo theroyallab/tabbyAPI --out tabbyapi_github
uv run python github_scraper.py --repo ollama/ollama --out ollama_github
uv run python github_scraper.py --repo mmpneo/curses --out curses_github
```

Then ingest each:
```bash
uv run python -m app.ingest --corpus tabbyapi_github --collection tabbyapi_github
uv run python -m app.ingest --corpus ollama_github --collection ollama_github
uv run python -m app.ingest --corpus curses_github --collection curses_github
```

---

## DeepWikis To Scrape

```bash
cd ~/projects/rag
uv run python scraper.py --url https://deepwiki.com/theroyallab/tabbyAPI --out tabbyapi_wiki
uv run python scraper.py --url https://deepwiki.com/ollama/ollama --out ollama_wiki
uv run python scraper.py --url https://deepwiki.com/obsproject/obs-websocket --out obs_websocket_wiki
```

---

## OBS Plugin Corpus

Batch scraper is ready. Still needs the `obs_plugins.txt` input file to be built.
Format:
```
# Plugin Name
https://obsproject.com/forum/resources/plugin-name.1234/
https://github.com/author/obs-plugin (optional)
```
Jackson has ~50 plugins identified. Run:
```bash
uv run python batch_scraper.py --input obs_plugins.txt --dry-run  # verify first
uv run python batch_scraper.py --input obs_plugins.txt --out data/raw/obs_plugins
uv run python -m app.ingest --corpus obs_plugins
```

---

## Pending Code Work

### HIGH PRIORITY: Multi-collection query endpoint
Currently each ChromaDB collection is a separate "model" in Open WebUI. A query
only searches ONE collection at a time. The multi-collection endpoint queries ALL
collections simultaneously, fuses results via RRF, reranks globally, and returns
one synthesized answer. This is the single biggest remaining architectural gap.

Add to `app/api.py`: a `/v1/chat/completions` mode that accepts
`"model": "all"` (or similar) and fans out to all collections.

### Recursive ingest support
`app/ingest.py` currently only reads flat directories (`glob("*.md")`).
Needs `rglob` for subdirectories. Also needs to accept `.txt` files
(preprocess.py outputs .txt, not .md).
**Partial fix applied:** `.txt` support added to glob. Recursive still pending.

### Re-ingest all existing collections with new chunk settings
CHUNK_SIZE changed from 600 → 1000, CHUNK_OVERLAP from 80 → 150.
All collections ingested before this session used old chunk sizes.
Re-ingest each with `--reset` when corpus is complete:
```bash
uv run python -m app.ingest --corpus kwaroran_RisuAI --reset
# repeat for each collection
```

### LightRAG for hardware/benchmark corpus
PC hardware data (10 years benchmarks, BIOS modding, OC results) is relationship-
heavy — better served by a knowledge graph than chunk retrieval. LightRAG is the
planned architecture. Not started. Do after main corpus is complete.

### Personal development projects
raver-bot, StreamGate, and other active projects to be ingested once main corpus
is stable. High value: lets RAG answer questions about Jackson's own codebase.

---

## Recent Config Changes (committed this session)

```python
# config/settings.py — current values
DENSE_TOP_K         = 20      # was 12
SPARSE_TOP_K        = 20      # was 12
RERANK_TOP_N        = 10      # was 6 (increased per ChatGPT recommendation, agreed)
CHUNK_SIZE          = 1000    # was 600
CHUNK_OVERLAP       = 150     # was 80
RERANKER_DEVICE     = "cuda:1"  # RTX 3090 — via CUDA_DEVICE_ORDER=PCI_BUS_ID
MAX_NEW_TOKENS      = 1024    # was 4096
```

**CUDA environment (WSL2):**
- `CUDA_DEVICE_ORDER=PCI_BUS_ID` set system-wide (Windows + WSL2)
- cuda:0 = GTX 1070, cuda:1 = RTX 3090 — consistent everywhere
- `CUDA_VISIBLE_DEVICES=0` removed from `.zshenv` (was incorrectly hiding 3090)
- Ollama service still has `CUDA_VISIBLE_DEVICES=0` (correct — locks it to 1070)
- RAG service has `CUDA_VISIBLE_DEVICES=0,1` (correct — can see both)
- `TORCH_DEVICE="cuda:1"` prefix required for `preprocess.py` runs

**LD_LIBRARY_PATH** set in `.zshenv` pointing to nvidia pip package lib dirs.
The broken `.zshrc` line (`$CUDA_HOME/lib64`) has been commented out.

---

## Known Issues / Watch Points

- surya-ocr 0.14.1 requires transformers>=4.51.2,<=4.53.4 (pinned in pyproject.toml)
  Upgrading surya requires torch>=2.7.0 which isn't available yet for our setup
- preprocess.py must be run with `TORCH_DEVICE="cuda:1"` prefix (or TabbyAPI unloaded)
- The portproxy for WSL2 ports 8765 and 3000 is managed by Windows Task Scheduler
  (`C:\Scripts\update-wsl2-portproxy.ps1`) — runs at logon
- Open WebUI 401 errors = stale browser session, hard refresh or incognito fixes it

---

## Services Quick Reference

```bash
sudo systemctl status rag.service
sudo systemctl restart rag.service
journalctl -u rag.service -f

systemctl --user status open-webui.service
systemctl --user restart open-webui.service

sudo systemctl status ollama.service
```

Access: Open WebUI → http://localhost:3000