import os
import re
import uuid
import uvicorn
from typing import Optional

from fastapi import UploadFile, File, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from google.adk.cli.fast_api import get_fast_api_app

# Optional (repo already has it)
from google.cloud import storage  # type: ignore

# ✅ Load .env from THIS folder (rag_agent/)
try:
    from dotenv import load_dotenv  # type: ignore

    HERE = os.path.dirname(os.path.abspath(__file__))
    load_dotenv(os.path.join(HERE, ".env"))
    print("[server] Loaded .env from:", os.path.join(HERE, ".env"))
except Exception as e:
    print("[server] dotenv not loaded (ok if env already set):", e)

HERE = os.path.dirname(os.path.abspath(__file__))

# --------------------------------------------------------------------------------------
# 1) Build the ADK FastAPI app
#    agents_dir should be the directory that CONTAINS the agent package folder (rag_agent/)
# --------------------------------------------------------------------------------------
AGENTS_DIR = os.getenv("ADK_AGENTS_DIR") or os.path.abspath(os.path.join(HERE, ".."))

app = get_fast_api_app(
    agents_dir=AGENTS_DIR,
    web=False,
)

# --------------------------------------------------------------------------------------
# 2) CORS for custom frontend at localhost:3000
# --------------------------------------------------------------------------------------
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --------------------------------------------------------------------------------------
# 3) Upload directory
# --------------------------------------------------------------------------------------
ATTACHMENT_FILE_DIR = os.getenv("ATTACHMENT_FILE_DIR") or os.path.join(HERE, "attachment_files")
UPLOAD_DIR = os.path.join(ATTACHMENT_FILE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# --------------------------------------------------------------------------------------
# 4) Optional GCS upload settings (recommended for Vertex AI RAG import)
# --------------------------------------------------------------------------------------
# Your add_data tool supports:
# - Google Drive URLs
# - GCS URIs (gs://bucket/path)
#
# So if you want "upload -> directly usable in add_data", set:
#   RAG_UPLOAD_BUCKET=<your-bucket>
# Optional:
#   RAG_UPLOAD_PREFIX=rag_uploads
RAG_UPLOAD_BUCKET = (os.getenv("RAG_UPLOAD_BUCKET") or "").strip()
RAG_UPLOAD_PREFIX = (os.getenv("RAG_UPLOAD_PREFIX") or "rag_uploads").strip()

print("[server] FILE =", __file__)
print("[server] CWD =", os.getcwd())
print("[server] AGENTS_DIR =", AGENTS_DIR)
print("[server] FRONTEND_ORIGIN =", FRONTEND_ORIGIN)
print("[server] ATTACHMENT_FILE_DIR =", ATTACHMENT_FILE_DIR)
print("[server] UPLOAD_DIR =", UPLOAD_DIR)
print("[server] RAG_UPLOAD_BUCKET =", RAG_UPLOAD_BUCKET or "(not set)")
print("[server] RAG_UPLOAD_PREFIX =", RAG_UPLOAD_PREFIX)

# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------
_ALLOWED_DOC_EXTS = {
    ".pdf",
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".docx",
    ".pptx",
    ".xlsx",
}

def _safe_filename(name: str) -> str:
    # Keep extension; sanitize base name
    name = os.path.basename(name or "upload")
    name = re.sub(r"[^a-zA-Z0-9._-]+", "_", name)
    return name[:180] if len(name) > 180 else name

def _upload_to_gcs(local_path: str, dest_name: str) -> str:
    """
    Upload local file to GCS and return gs:// URI.
    Requires Application Default Credentials (gcloud auth application-default login)
    and google-cloud-storage installed (already in your requirements.txt).
    """
    if not RAG_UPLOAD_BUCKET:
        raise RuntimeError("RAG_UPLOAD_BUCKET is not set; cannot upload to GCS.")

    client = storage.Client()
    bucket = client.bucket(RAG_UPLOAD_BUCKET)
    blob = bucket.blob(dest_name)
    blob.upload_from_filename(local_path)

    return f"gs://{RAG_UPLOAD_BUCKET}/{dest_name}"

# --------------------------------------------------------------------------------------
# 5) Upload endpoint
#    - Saves file locally
#    - Optionally uploads to GCS to produce a gs:// URI usable by add_data tool
# --------------------------------------------------------------------------------------
@app.post("/api/upload")
async def upload(file: UploadFile = File(...), upload_to_gcs: Optional[bool] = True):
    """
    Upload a document to backend; optionally mirror it to GCS for Vertex AI RAG ingestion.

    Query params:
      upload_to_gcs=true/false (default true)

    Returns:
      {
        ok: true,
        originalName: "...",
        filename: "...",
        filePath: "...",         # absolute path on backend
        size: 12345,
        gcs: {
          enabled: true/false,
          gsUri: "gs://bucket/prefix/...",
          objectName: "prefix/..."
        }
      }
    """
    try:
        original = file.filename or "upload"
        ext = os.path.splitext(original)[1].lower()

        if ext not in _ALLOWED_DOC_EXTS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '{ext}'. Allowed: {sorted(_ALLOWED_DOC_EXTS)}",
            )

        safe_original = _safe_filename(original)
        unique = uuid.uuid4().hex
        stored_name = f"{unique}_{safe_original}"
        local_path = os.path.join(UPLOAD_DIR, stored_name)

        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Empty file.")

        with open(local_path, "wb") as f:
            f.write(content)

        gcs_info = {"enabled": False, "gsUri": None, "objectName": None, "error": None}

        # If bucket is set and upload_to_gcs is true => upload
        if upload_to_gcs and RAG_UPLOAD_BUCKET:
            try:
                object_name = f"{RAG_UPLOAD_PREFIX.rstrip('/')}/{stored_name}"
                gs_uri = _upload_to_gcs(local_path, object_name)
                gcs_info = {"enabled": True, "gsUri": gs_uri, "objectName": object_name, "error": None}
            except Exception as e:
                # Don’t fail the whole upload; return local file + error for GCS
                gcs_info = {"enabled": True, "gsUri": None, "objectName": None, "error": str(e)}

        return {
            "ok": True,
            "originalName": original,
            "filename": stored_name,
            "filePath": local_path,
            "size": len(content),
            "gcs": gcs_info,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# --------------------------------------------------------------------------------------
# 6) Download endpoint (debug / preview)
# --------------------------------------------------------------------------------------
@app.get("/api/download")
async def download(filename: str):
    try:
        filename = os.path.basename(filename)  # security

        candidates = [
            os.path.join(UPLOAD_DIR, filename),
            os.path.join(ATTACHMENT_FILE_DIR, filename),
            os.path.join(HERE, filename),
        ]

        file_path = next((p for p in candidates if os.path.isfile(p)), None)

        if not file_path:
            return JSONResponse(
                status_code=404,
                content={
                    "error": "File not found",
                    "filename": filename,
                    "debug": {
                        "cwd": os.getcwd(),
                        "AGENTS_DIR": AGENTS_DIR,
                        "ATTACHMENT_FILE_DIR": ATTACHMENT_FILE_DIR,
                        "UPLOAD_DIR": UPLOAD_DIR,
                        "searched": candidates,
                        "listing_uploads": os.listdir(UPLOAD_DIR) if os.path.isdir(UPLOAD_DIR) else "missing",
                    },
                },
            )

        return FileResponse(file_path, filename=filename)

    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

# --------------------------------------------------------------------------------------
# 7) (Optional) Simple health endpoint for frontend
# --------------------------------------------------------------------------------------
@app.get("/api/health")
async def health():
    return {
        "ok": True,
        "frontend_origin": FRONTEND_ORIGIN,
        "gcs_bucket_set": bool(RAG_UPLOAD_BUCKET),
        "agents_dir": AGENTS_DIR,
    }

# --------------------------------------------------------------------------------------
# 8) Run
# --------------------------------------------------------------------------------------
if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
