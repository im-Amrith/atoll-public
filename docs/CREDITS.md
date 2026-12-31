# Credits

Atoll itself is under the MIT licence, see `LICENSE`. It uses the work of many others.

## Typeface

The typeface is [Hanken Grotesk](https://github.com/marcologous/hanken-grotesk), under the SIL Open Font License. The licence is in `frontend/src/fonts/`.

## 3D models

All by [Kenney](https://kenney.nl), all CC0, which asks for no credit. Thank you anyway. Each licence file is next to its models in `frontend/public/world/`.

| Kit | Version | Models used |
| --- | --- | --- |
| Cube Pets | 3.0 | 16 |
| Furniture Kit | 2.0 | 19 |
| Mini Characters | 2.0 | 12 |
| Nature Kit | 2.1 | 11 |
| Pirate Kit | 2.1 | 18 |
| Survival Kit | 2.0 | 9 |

## Ideas

- [Agentshire](https://github.com/Agentshire/Agentshire) inspired the town where you can watch AIs live and work. None of its code, models or design is used.

## Models and tools

- The hosted model is Gemma (`gemma-4-26b-a4b-it`), run by [Adaption](https://adaptionlabs.ai). It is called over the web and is not part of this repository.
- The code was written with Claude Code, working from a plan by the project's author.

## In the web page

| Name | Version | Licence |
| --- | --- | --- |
| @babel/runtime | 7.29.20 | MIT |
| @react-three/fiber | 9.8.2 | MIT |
| @types/react | 19.3.4 | MIT |
| @types/react-reconciler | 0.28.9 | MIT |
| @types/webxr | 0.5.24 | MIT |
| base64-js | 1.5.1 | MIT |
| buffer | 6.0.3 | MIT |
| csstype | 3.2.4 | MIT |
| ieee754 | 1.2.1 | BSD-3-Clause |
| its-fine | 2.1.1 | MIT |
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| react-use-measure | 2.1.7 | MIT |
| scheduler | 0.28.0 | MIT |
| suspend-react | 0.1.3 | MIT |
| three | 0.188.0 | MIT |
| use-sync-external-store | 1.7.0 | MIT |
| zustand | 5.1.1 | MIT |

## In the server

Unchanged libraries, installed from PyPI. psycopg is under the LGPL: it is used as a separate library and can be replaced. `requirements.txt` also lists `httpx2-jsfetch`, which is installed only for Python inside a browser, so Atoll never installs it.

| Name | Version | Licence |
| --- | --- | --- |
| aiosqlite | 0.22.1 | MIT License |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.9.0 | MIT |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.3 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| distro | 1.9.0 | Apache License, Version 2.0 |
| fastapi | 0.170.2 | MIT |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.18.4 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| httpx2 | 2.18.4 | BSD-3-Clause AND MIT |
| idna | 3.22 | BSD-3-Clause |
| jsonpatch | 1.49 | BSD-3-Clause |
| jsonpointer | 3.13 | BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| langchain-core | 1.9.8 | MIT |
| langchain-protocol | 0.0.22 | MIT |
| langgraph | 1.3.6 | MIT |
| langgraph-checkpoint | 4.4.2 | MIT |
| langgraph-checkpoint-postgres | 3.3.1 | MIT |
| langgraph-checkpoint-sqlite | 3.2.0 | MIT |
| langgraph-prebuilt | 1.2.0 | MIT |
| langgraph-sdk | 0.4.17 | MIT |
| langsmith | 0.18.3 | MIT |
| mcp | 2.4.1 | MIT |
| mcp-types | 2.4.1 | MIT |
| meteorjson | 3.13.0 | MPL-2.0 AND (Apache-2.0 OR MIT) |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| ormsgpack | 1.13.1 | Apache-2.0 OR MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| psycopg | 3.3.11 | LGPL-3.0-only |
| psycopg-binary | 3.3.11 | LGPL-3.0-only |
| psycopg-pool | 3.3.4 | LGPL-3.0-only |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| pyjwt | 2.15.1 | MIT |
| python-multipart | 0.0.37 | Apache-2.0 |
| pywin32 | 312 | PSF |
| pyyaml | 6.0.5 | MIT |
| referencing | 0.37.0 | MIT |
| requests | 2.34.2 | Apache-2.0 |
| requests-toolbelt | 1.0.0 | Apache 2.0 |
| rpds-py | 2026.12.2 | MIT |
| sniffio | 1.3.1 | MIT OR Apache-2.0 |
| sqlalchemy | 2.1.10 | MIT |
| sqlite-vec | 0.1.9 | MIT License, Apache License, Version 2.0 |
| sse-starlette | 5.0.0 | BSD-3-Clause |
| starlette | 1.11.2 | BSD-3-Clause |
| tenacity | 9.2.1 | Apache-2.0 |
| truststore | 0.10.5 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| tzdata | 2026.6 | Apache-2.0 |
| urllib3 | 2.8.1 | MIT |
| uuid-utils | 1.3.0 | BSD-3-Clause |
| uvicorn | 0.58.0 | BSD-3-Clause |
| websockets | 17.4 | BSD-3-Clause |
| xxhash | 4.1.0 | BSD-2-Clause |
| zstandard | 0.26.0 | BSD-3-Clause |

## Only for building and testing

| Name | Version | Licence |
| --- | --- | --- |
| @types/react | 19.3.4 | MIT |
| @types/react-dom | 19.3.0 | MIT |
| @types/three | 0.188.0 | MIT |
| @vitejs/plugin-react | 6.4.0 | MIT |
| typescript | 7.1.2 | Apache-2.0 |
| vite | 8.4.6 | MIT |
| pytest | 9.2.0 | MIT |
| httpx | 0.29.0 | BSD-3-Clause |

The container starts from the official Python and Node images.
