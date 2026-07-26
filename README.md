# KnowledgeBase AI

KnowledgeBase AI is a Google ADK agent for managing and querying Vertex AI RAG corpora. It helps users create knowledge corpora, add documents from Google Drive or Cloud Storage, inspect corpus contents, query knowledge with natural language, and safely delete documents or corpora when confirmed.

The project is designed for demo and POC environments where a lightweight ADK backend can power a knowledge-base assistant backed by Google Cloud Vertex AI RAG.

## What It Does

- Queries Vertex AI RAG corpora with natural-language questions.
- Lists available corpora in the configured Google Cloud project.
- Creates new corpora with a Vertex text-embedding model.
- Imports data from Google Drive URLs or `gs://` Cloud Storage paths.
- Provides corpus/file metadata for operators.
- Deletes individual documents or entire corpora with explicit confirmation.
- Exposes upload/download helper endpoints for local document ingestion workflows.

## Repository Layout

```text
.
|-- rag_agent/                # ADK agent package
|   |-- tools/                # Corpus, document, and query tools
|   |-- agent.py              # Root ADK agent definition
|   |-- config.py             # Environment-backed Vertex/RAG settings
|   `-- server_with_upload.py # FastAPI app with file upload helpers
|-- frontend/                 # Placeholder for external chatbot portal integration
|-- requirements.txt
|-- README.md
`-- .gitignore
```

## Prerequisites

- Python 3.9+
- Google Cloud project with billing enabled
- Vertex AI API enabled
- Application Default Credentials or a service account with Vertex AI RAG access

Enable the API:

```bash
gcloud services enable aiplatform.googleapis.com
```

Authenticate locally:

```bash
gcloud auth application-default login
```

## Local Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `rag_agent/.env` locally. This file is ignored by Git.

```env
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=<project-id>
GOOGLE_CLOUD_LOCATION=us-central1

FRONTEND_ORIGIN=http://localhost:3000
RAG_UPLOAD_BUCKET=
RAG_UPLOAD_PREFIX=rag_uploads
```

Run the ADK FastAPI app:

```bash
python rag_agent/server_with_upload.py
```

Health check:

```bash
curl http://localhost:8000/api/health
```

## Agent Tools

- `rag_query`: query a corpus for relevant context.
- `list_corpora`: list corpora available to the configured project/location.
- `create_corpus`: create a new RAG corpus.
- `add_data`: import Google Drive or GCS documents into a corpus.
- `get_corpus_info`: inspect corpus file metadata.
- `delete_document`: remove one document from a corpus.
- `delete_corpus`: remove a corpus after explicit confirmation.

## Upload Flow

`rag_agent/server_with_upload.py` includes helper endpoints:

- `POST /api/upload`: saves a supported document locally and optionally mirrors it to GCS.
- `GET /api/download`: downloads a previously uploaded file for debugging/preview.
- `GET /api/health`: reports backend health.

Supported upload extensions include `.pdf`, `.txt`, `.md`, `.csv`, `.json`, `.docx`, `.pptx`, and `.xlsx`.

When `RAG_UPLOAD_BUCKET` is set, uploaded files can be mirrored to GCS and then passed to `add_data` as `gs://` URIs.

## Safety Notes

- Do not commit `rag_agent/.env`, service-account keys, local uploads, or generated cache files.
- Use deletion tools only with explicit confirmation.
- Prefer project-specific IAM roles and least-privilege service accounts for live demos.
