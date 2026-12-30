# What Proofcrow is made of

Proofcrow stands on the work of the people below. This page is written by `tools/notices.py` from the locked list of packages, and a test sees to it that nothing is missing.

## In the download itself

**uv** 0.11.32, by Astral Software Inc., which fetches everything else. It may be used under the MIT licence or the Apache licence 2.0, and Proofcrow uses it under the first:

```
MIT License

Copyright (c) 2025 Astral Software Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The app's pages use three typefaces, whose licence, the SIL Open Font License 1.1, lies beside them in `app/web/fonts`: [Atkinson Hyperlegible Next](https://github.com/googlefonts/atkinson-hyperlegible-next) and [Atkinson Hyperlegible Mono](https://github.com/googlefonts/atkinson-hyperlegible-next-mono) by the Braille Institute, and [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) by Mathieu Triay.

The app's window is made with [Tauri](https://tauri.app). Everything built into it is named with its licence in the file `window/licences.txt` of the installed version.

The Windows installer is made with [Inno Setup](https://jrsoftware.org) by Jordan Russell and Martijn Laan, and holds its setup program.

## Fetched by the installer, from their makers

Proofcrow doesn't pass these on. The installer fetches the locked versions, with Python from [python-build-standalone](https://github.com/astral-sh/python-build-standalone), and each one brings its own licence text into the `.venv` folder of the installed version. Which ones you have depends on your system and your graphics card.

| Package | Version | Licence |
|---|---|---|
| [accelerate](https://github.com/huggingface/accelerate) | 1.16.0 | Apache Software License |
| [annotated-doc](https://github.com/fastapi/annotated-doc) | 0.0.4 | MIT |
| [annotated-types](https://github.com/annotated-types/annotated-types) | 0.7.0 | MIT License |
| [anthropic](https://github.com/anthropics/anthropic-sdk-python) | 2.25.0 | Apache Software License |
| [anyio](https://github.com/agronholm/anyio) | 4.14.2 | MIT |
| [attrs](https://github.com/python-attrs/attrs) | 26.1.0 | MIT |
| [beautifulsoup4](https://www.crummy.com/software/BeautifulSoup/bs4/) | 4.14.3 | MIT License |
| [certifi](https://github.com/certifi/python-certifi) | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| [cffi](https://github.com/python-cffi/cffi) | 2.1.1 | MIT-0 |
| [charset-normalizer](https://pypi.org/project/charset-normalizer/) | 3.4.7 | MIT |
| [click](https://github.com/pallets/click/) | 8.5.1 | BSD-3-Clause |
| [colorama](https://github.com/tartley/colorama) | 0.4.6 | BSD License |
| [colorlog](https://github.com/borntyping/python-colorlog) | 6.12.0 | MIT License |
| [cryptography](https://github.com/pyca/cryptography/) | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| [cuda-bindings](https://github.com/NVIDIA/cuda-python) | 12.9.11, 13.5.1 | LicenseRef-NVIDIA-Proprietary |
| [cuda-pathfinder](https://github.com/NVIDIA/cuda-python) | 1.10.2 | LicenseRef-NVIDIA-Proprietary |
| [cuda-toolkit](https://developer.nvidia.com/cuda-toolkit) | 12.6.3, 13.2.2 | LicenseRef-NVIDIA-Proprietary |
| [defusedxml](https://github.com/tiran/defusedxml) | 0.7.1 | Python Software Foundation License |
| [deprecation](https://github.com/briancurtin/deprecation) | 2.1.0 | Apache Software License |
| [doclang](https://github.com/doclang-project/doclang) | 0.11.0 | Apache-2.0 |
| [docling-core](https://github.com/docling-project/docling-core) | 2.110.0 | MIT |
| [docling-ibm-models](https://github.com/docling-project/docling-ibm-models) | 4.0.6 | MIT |
| [docling-parse](https://github.com/docling-project/docling-parse) | 7.29.1 | MIT |
| [docling-slim](https://github.com/docling-project/docling) | 2.159.2 | MIT |
| [docstring-parser](https://github.com/rr-/docstring_parser) | 0.18.0 | MIT License |
| [et-xmlfile](https://foss.heptapod.net/openpyxl/et_xmlfile) | 2.0.0 | MIT License |
| [fastapi](https://github.com/fastapi/fastapi) | 0.168.4 | MIT |
| [filelock](https://github.com/tox-dev/filelock) | 4.7.0 | MIT |
| [filetype](https://github.com/h2non/filetype.py) | 1.2.0 | MIT License |
| [flatbuffers](https://github.com/google/flatbuffers) | 25.12.19 | Apache Software License |
| [fsspec](https://github.com/fsspec/filesystem_spec) | 2026.9.0 | BSD-3-Clause |
| [h11](https://github.com/python-hyper/h11) | 0.16.0 | MIT License |
| [hf-xet](https://github.com/huggingface/xet-core.git) | 1.8.2 | Apache-2.0 |
| [httpcore](https://github.com/encode/httpcore) | 1.0.9 | BSD-3-Clause |
| [httpcore2](https://github.com/pydantic/httpx2/blob/main/src/httpcore2) | 2.18.2 | BSD-3-Clause |
| [httpx](https://github.com/encode/httpx) | 0.28.1 | BSD License |
| [httpx2](https://github.com/pydantic/httpx2) | 2.18.2 | BSD-3-Clause |
| [huggingface-hub](https://github.com/huggingface/huggingface_hub) | 2.8.0 | Apache Software License |
| [idna](https://github.com/kjd/idna) | 3.22 | BSD-3-Clause |
| [jinja2](https://github.com/pallets/jinja/) | 3.1.6 | BSD License |
| [jiter](https://github.com/pydantic/jiter) | 0.21.0 | MIT |
| [joblib](https://github.com/joblib/joblib) | 1.5.3 | BSD-3-Clause |
| [jsonref](https://github.com/gazpachoking/jsonref) | 1.1.0 | MIT |
| [jsonschema](https://github.com/python-jsonschema/jsonschema) | 4.26.0 | MIT |
| [jsonschema-specifications](https://github.com/python-jsonschema/jsonschema-specifications) | 2025.9.1 | MIT |
| [kernels](https://github.com/huggingface/kernels) | 0.19.3 | Apache-2.0 |
| [lance-namespace](https://github.com/lance-format/lance-namespace) | 0.13.0 | Apache-2.0 |
| [lance-namespace-urllib3-client](https://github.com/lance-format/lance-namespace) | 0.13.0 | Apache-2.0 |
| [lancedb](https://github.com/lancedb/lancedb) | 0.42.1 | Apache Software License |
| [langcodes](https://github.com/georgkrause/langcodes) | 3.5.2 | MIT License |
| [latex2mathml](https://github.com/roniemartinez/latex2mathml) | 3.81.1 | MIT |
| [lxml](https://github.com/lxml/lxml) | 6.2.1 | BSD-3-Clause |
| [markdown-it-py](https://github.com/executablebooks/markdown-it-py) | 4.2.0 | MIT License |
| [markdownify](http://github.com/matthewwithanm/python-markdownify) | 1.2.2 | MIT License |
| [markupsafe](https://github.com/pallets/markupsafe/) | 3.0.3 | BSD-3-Clause |
| [mcp](https://github.com/modelcontextprotocol/python-sdk) | 2.4.1 | MIT License |
| [mcp-types](https://github.com/modelcontextprotocol/python-sdk) | 2.4.1 | MIT License |
| [mdurl](https://github.com/executablebooks/mdurl) | 0.1.2 | MIT License |
| [mpmath](https://github.com/fredrik-johansson/mpmath) | 1.3.0 | BSD License |
| [networkx](https://github.com/networkx/networkx) | 3.6.1 | BSD-3-Clause |
| [numpy](https://github.com/numpy/numpy) | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| [nvidia-cublas](https://developer.nvidia.com/cuda-zone) | 13.4.1.3, 13.4.3.11 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cublas-cu12](https://developer.nvidia.com/cuda-zone) | 12.6.4.1 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cuda-cccl](https://developer.nvidia.com/cuda-zone) | 13.3.5.0.6 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cuda-cupti](https://developer.nvidia.com/cuda-zone) | 13.2.86 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cuda-cupti-cu12](https://developer.nvidia.com/cuda-zone) | 12.6.80 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cuda-nvrtc](https://developer.nvidia.com/cuda-zone) | 13.2.86 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cuda-nvrtc-cu12](https://developer.nvidia.com/cuda-zone) | 12.6.85 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cuda-runtime](https://developer.nvidia.com/cuda-zone) | 13.2.86 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cuda-runtime-cu12](https://developer.nvidia.com/cuda-zone) | 12.6.77 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cudnn-cu12](https://developer.nvidia.com/cuda-zone) | 9.10.2.21 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cudnn-cu13](https://developer.nvidia.com/cuda-zone) | 9.28.1.4 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cufft](https://developer.nvidia.com/cuda-zone) | 12.2.0.57 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cufft-cu12](https://developer.nvidia.com/cuda-zone) | 11.3.0.4 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cufile](https://developer.nvidia.com/cuda-zone) | 1.17.1.22 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cufile-cu12](https://developer.nvidia.com/cuda-zone) | 1.11.1.6 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-curand](https://developer.nvidia.com/cuda-zone) | 10.4.2.66 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-curand-cu12](https://developer.nvidia.com/cuda-zone) | 10.3.7.77 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cusolver](https://developer.nvidia.com/cuda-zone) | 12.2.0.11 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cusolver-cu12](https://developer.nvidia.com/cuda-zone) | 11.7.1.2 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cusparse](https://developer.nvidia.com/cuda-zone) | 12.7.10.12 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cusparse-cu12](https://developer.nvidia.com/cuda-zone) | 12.5.4.2 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cusparselt-cu12](https://developer.nvidia.com/cusparselt) | 0.7.1 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-cusparselt-cu13](https://developer.nvidia.com/cusparselt) | 0.8.1.post1 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-nccl-cu12](https://developer.nvidia.com/cuda-zone) | 2.29.3 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-nccl-cu13](https://developer.nvidia.com/cuda-zone) | 2.32.3 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-nvjitlink](https://pypi.org/project/nvidia-nvjitlink/) | 13.5.79 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-nvjitlink-cu12](https://developer.nvidia.com/cuda-zone) | 12.9.86 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-nvshmem-cu12](https://developer.nvidia.com/cuda-zone) | 3.4.5 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-nvshmem-cu13](https://developer.nvidia.com/cuda-zone) | 3.8.0 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-nvtx](https://developer.nvidia.com/cuda-zone) | 13.2.86 | LicenseRef-NVIDIA-Proprietary |
| [nvidia-nvtx-cu12](https://developer.nvidia.com/cuda-zone) | 12.6.77 | LicenseRef-NVIDIA-Proprietary |
| [omegaconf](https://github.com/hydra-ecosystem/omegaconf) | 2.4.0 | BSD License |
| [onnxruntime](https://onnxruntime.ai) | 1.26.0 | MIT License |
| [opencv-python-headless](https://github.com/opencv/opencv-python) | 4.13.0.92 | Apache Software License |
| [openpyxl](https://foss.heptapod.net/openpyxl/openpyxl) | 3.1.5 | MIT License |
| [opentelemetry-api](https://github.com/open-telemetry/opentelemetry-python) | 1.45.3 | Apache-2.0 |
| [overrides](https://github.com/mkorpela/overrides) | 7.7.0 | Apache License, Version 2.0 |
| [packaging](https://github.com/pypa/packaging) | 26.4 | Apache-2.0 OR BSD-2-Clause |
| [pandas](https://github.com/pandas-dev/pandas) | 3.1.2 | BSD-3-Clause |
| [pillow](https://github.com/python-pillow/Pillow) | 13.0.0 | MIT-CMU |
| [pluggy](https://pypi.org/project/pluggy/) | 1.6.0 | MIT License |
| [protobuf](https://developers.google.com/protocol-buffers/) | 6.33.6 | 3-Clause BSD License |
| [psutil](https://github.com/giampaolo/psutil) | 7.2.2 | BSD-3-Clause |
| [pyarrow](https://github.com/apache/arrow) | 27.0.0 | Apache-2.0 |
| [pyclipper](https://github.com/fonttools/pyclipper) | 1.4.0 | OSI Approved; MIT License |
| [pycparser](https://github.com/eliben/pycparser) | 3.12 | BSD-3-Clause |
| [pydantic](https://github.com/pydantic/pydantic) | 2.13.4, 2.14.4 | MIT |
| [pydantic-core](https://github.com/pydantic/pydantic/tree/main/pydantic-core) | 2.46.4, 2.50.5 | MIT |
| [pydantic-settings](https://github.com/pydantic/pydantic-settings) | 2.16.4 | MIT |
| [pygments](https://github.com/pygments/pygments) | 2.20.0 | BSD-2-Clause |
| [pyjwt](https://github.com/jpadilla/pyjwt) | 2.15.1 | MIT |
| [pylatexenc](https://github.com/phfaist/pylatexenc) | 2.11 | MIT License |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 5.16.0 | BSD-3-Clause, Apache-2.0, dependency licenses |
| [python-dateutil](https://github.com/dateutil/dateutil) | 2.9.0.post0 | Apache Software License; BSD License |
| [python-docx](https://github.com/python-openxml/python-docx) | 1.2.0 | MIT License |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | 1.2.2 | BSD-3-Clause |
| [python-multipart](https://github.com/Kludex/python-multipart) | 0.0.37 | Apache-2.0 |
| [python-pptx](https://github.com/scanny/python-pptx) | 1.0.2 | MIT License |
| [pywin32](https://github.com/mhammond/pywin32) | 312 | Python Software Foundation License |
| [pyyaml](https://github.com/yaml/pyyaml) | 6.0.3 | MIT License |
| [rapidocr](https://pypi.org/project/rapidocr/) | 3.10.1 | Apache-2.0 |
| [referencing](https://github.com/python-jsonschema/referencing) | 0.37.0 | MIT |
| [regex](https://github.com/mrabarnett/mrab-regex) | 2026.5.9 | Apache-2.0 AND CNRI-Python |
| [requests](https://github.com/psf/requests) | 2.34.2 | Apache Software License |
| [rich](https://github.com/Textualize/rich) | 15.0.0 | MIT License |
| [rpds-py](https://github.com/crate-py/rpds) | 2026.5.1 | MIT |
| [rtree](https://github.com/Toblerity/rtree) | 1.4.1 | MIT |
| [safetensors](https://github.com/huggingface/safetensors) | 0.8.0 | Apache Software License |
| [scikit-learn](https://github.com/scikit-learn/scikit-learn) | 1.8.0 | BSD-3-Clause |
| [scipy](https://github.com/scipy/scipy) | 1.17.1 | BSD License |
| [segno](https://github.com/heuer/segno/) | 1.6.6 | BSD License |
| [sentence-transformers](https://github.com/huggingface/sentence-transformers/) | 6.3.0 | Apache-2.0 |
| [setuptools](https://github.com/pypa/setuptools) | 84.2.1 | MIT |
| [shapely](https://github.com/shapely/shapely) | 2.2.0 | BSD-3-Clause |
| [shellingham](https://github.com/sarugaku/shellingham) | 1.5.4 | ISC License (ISCL) |
| [six](https://github.com/benjaminp/six) | 1.17.0 | MIT License |
| [sniffio](https://github.com/python-trio/sniffio) | 1.3.1 | Apache Software License; MIT License |
| [soupsieve](https://github.com/facelessuser/soupsieve) | 4.1.6 | MIT |
| [sse-starlette](https://github.com/sysid/sse-starlette) | 4.0.1 | BSD-3-Clause |
| [starlette](https://github.com/Kludex/starlette) | 1.11.2 | BSD-3-Clause |
| [sympy](https://github.com/sympy/sympy) | 1.14.0 | BSD License |
| [tabulate](https://github.com/astanin/python-tabulate) | 0.10.0 | MIT |
| [threadpoolctl](https://github.com/joblib/threadpoolctl) | 3.6.0 | BSD License |
| [tokenizers](https://github.com/huggingface/tokenizers) | 0.23.3 | Apache Software License |
| [tomlkit](https://github.com/python-poetry/tomlkit) | 0.15.3 | MIT |
| [torch](https://github.com/pytorch/pytorch) | 2.14.1, 2.16.0 | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND Zlib |
| [torchvision](https://github.com/pytorch/vision) | 0.29.1, 0.29.2 | BSD |
| [tqdm](https://github.com/tqdm/tqdm) | 4.67.3 | MPL-2.0 AND MIT |
| [transformers](https://github.com/huggingface/transformers) | 5.27.1 | Apache 2.0 License |
| [triton](https://github.com/triton-lang/triton/) | 3.8.0, 3.9.0 | MIT |
| [truststore](https://github.com/sethmlarson/truststore) | 0.10.5 | MIT |
| [typer](https://github.com/fastapi/typer) | 0.26.4 | MIT |
| [typing-extensions](https://github.com/python/typing_extensions) | 4.15.0, 4.16.0 | PSF-2.0 |
| [typing-inspection](https://github.com/pydantic/typing-inspection) | 0.4.2, 0.4.5 | MIT |
| [tzdata](https://github.com/python/tzdata) | 2026.6 | Apache-2.0 |
| [urllib3](https://pypi.org/project/urllib3/) | 2.8.1 | MIT |
| [uvicorn](https://github.com/Kludex/uvicorn) | 0.48.0 | BSD-3-Clause |
| [xlsxwriter](https://github.com/jmcnamara/XlsxWriter) | 3.3.7 | BSD-2-Clause |

The packages by NVIDIA aren't open source. They are for graphics cards only, and come under the licence that each one brings, such as the [CUDA EULA](https://docs.nvidia.com/cuda/eula/index.html).

## Models

Fetched on the first use, from Hugging Face or by Ollama. A model of your own choice has terms of its own.

| Model | What for | Licence |
|---|---|---|
| [embeddinggemma-2:270m](https://ollama.com/library/embeddinggemma-2) | searches by meaning | Apache-2.0 |
| [hindsight-ai/hs-rerank-1](https://huggingface.co/hindsight-ai/hs-rerank-1) | puts what was found in order | MIT |
| [Horizon-Labs/multilingual-reranker-small](https://huggingface.co/Horizon-Labs/multilingual-reranker-small) | the same, when tuning finds it better | Apache-2.0 |
| [Horizon-Labs/multilingual-reranker-base](https://huggingface.co/Horizon-Labs/multilingual-reranker-base) | the same, when tuning finds it better | Apache-2.0 |
| [Horizon-Labs/hallucination-guard-base](https://huggingface.co/Horizon-Labs/hallucination-guard-base) | checks answers | Apache-2.0 |
| [docling-project/docling-layout-heron](https://huggingface.co/docling-project/docling-layout-heron) | finds the parts of a page | Apache-2.0 |
| [docling-project/docling-models](https://huggingface.co/docling-project/docling-models) | reads tables | CDLA-Permissive-2.0 AND Apache-2.0 |
| [PP-OCRv6, inside rapidocr](https://github.com/RapidAI/RapidOCR) | reads scans | Apache-2.0 |
| [PaddlePaddle/PaddleOCR-VL-1.8](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8) | reads difficult scans, with a graphics card | Apache-2.0 |
| [qwen3.8:27b](https://huggingface.co/Qwen/Qwen3.8-27B) | answers, when setup finds no other model | Apache-2.0 |
| [qwen3.5:9b](https://huggingface.co/Qwen/Qwen3.5-9B) | answers, when setup finds no other model | Apache-2.0 |
| [qwen3.5:4b](https://huggingface.co/Qwen/Qwen3.5-4B) | answers, when setup finds no other model | Apache-2.0 |
| [qwen3.5:2b](https://huggingface.co/Qwen/Qwen3.5-2B) | answers, when setup finds no other model | Apache-2.0 |
