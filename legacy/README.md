# Legacy code

Files in this folder are **not** imported by the running application. They are kept for historical reference only.

The active backend lives in [src/](../src/). The active UI is at [static/index.html](../static/index.html).

## Contents

| Item | Origin |
|------|--------|
| `api.py`, `database.py` | Pre-refactor monolithic FastAPI + SQLAlchemy |
| `ai_inference.py`, `camera_stream.py`, `logic_engine.py` | Old AI worker components |
| `sandbox_server.py` | HuggingFace Spaces sandbox launcher |
| `gitattributes` | Old git attributes file |
| `old-ui/` | Earlier UI iteration |
| `old-deploy/` | HF Spaces deploy artifacts |
| `clone/` | Cloned sandbox / pipeline-diagram source |
| `reference/iam-ai-gateway/` | Reference repo used as architectural blueprint |

**Do not import from this folder.** If you need something here, copy it into `src/` and adapt it.
