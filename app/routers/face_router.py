from fastapi import APIRouter, File, UploadFile, HTTPException, Request
from fastapi.responses import JSONResponse
from loguru import logger
from typing import List, Optional

from app.services.face_service import FaceService

router = APIRouter()

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/jpg"}
MAX_FILE_SIZE_BYTES   = 5 * 1024 * 1024


def _validate_image(file: UploadFile) -> None:
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Format tidak didukung: {file.content_type}. Gunakan JPG/PNG."
        )


@router.post("/extract-single")
async def extract_single(photo: UploadFile = File(...)):
    _validate_image(photo)
    image_bytes = await photo.read()
    size_kb = len(image_bytes) // 1024
    if len(image_bytes) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=422, detail="Ukuran foto maksimal 5MB.")
    logger.info(f"[/extract-single] {photo.filename} ({size_kb}KB)")
    result = FaceService.extract_single(image_bytes)
    if not result["success"]:
        logger.warning(f"[/extract-single] Gagal: {result['error']}")
        return JSONResponse(content={"success": False, "message": result["error"], "data": None}, status_code=200)
    logger.success(f"[/extract-single] ✓ Confidence: {result['confidence']}")
    return {"success": True, "message": result["message"], "data": {"embedding": result["embedding"], "confidence": result["confidence"], "face_count": result["face_count"]}}


@router.post("/extract-batch")
async def extract_batch(request: Request):
    """
    Terima multipart form-data dengan key 'photos[]' atau 'photos'
    dari Laravel Http::attach()
    """
    form    = await request.form()
    photos  = form.getlist("photos[]") or form.getlist("photos")

    logger.info(f"[/extract-batch] Form keys: {list(form.keys())}")
    logger.info(f"[/extract-batch] Jumlah foto diterima: {len(photos)}")

    if not photos:
        logger.warning("[/extract-batch] Tidak ada foto diterima.")
        return JSONResponse(content={
            "success": False,
            "message": "Tidak ada foto yang diterima. Pastikan key 'photos[]' atau 'photos' digunakan.",
            "data": None,
        }, status_code=422)

    if len(photos) < 3:
        return JSONResponse(content={
            "success": False,
            "message": f"Minimal 3 foto diperlukan, diterima {len(photos)} foto.",
            "data": None,
        }, status_code=422)

    if len(photos) > 5:
        return JSONResponse(content={
            "success": False,
            "message": "Maksimal 5 foto untuk enrollment.",
            "data": None,
        }, status_code=422)

    images_bytes = []
    total_kb     = 0

    for photo in photos:
        content  = await photo.read()
        size_kb  = len(content) // 1024
        total_kb += size_kb

        if photo.content_type not in ALLOWED_CONTENT_TYPES:
            return JSONResponse(content={
                "success": False,
                "message": f"Format '{photo.filename}' tidak didukung. Gunakan JPG/PNG.",
                "data": None,
            }, status_code=422)

        if len(content) > MAX_FILE_SIZE_BYTES:
            return JSONResponse(content={
                "success": False,
                "message": f"Foto '{photo.filename}' melebihi batas 5MB ({size_kb}KB).",
                "data": None,
            }, status_code=422)

        logger.debug(f"[/extract-batch] File: {photo.filename} ({size_kb}KB)")
        images_bytes.append(content)

    logger.info(f"[/extract-batch] Total: {total_kb}KB, mulai proses {len(images_bytes)} foto...")

    result = FaceService.extract_batch(images_bytes)

    if result["error"]:
        logger.warning(f"[/extract-batch] Gagal: {result['error']}")
        return JSONResponse(content={
            "success"       : False,
            "message"       : result["error"],
            "total_input"   : result["total_input"],
            "total_success" : result["total_success"],
            "failed_indices": result["failed_indices"],
            "data"          : None,
        }, status_code=422)

    logger.success(f"[/extract-batch] ✓ {result['total_success']}/{result['total_input']} berhasil")

    return {
        "success"       : True,
        "message"       : result["message"],
        "total_input"   : result["total_input"],
        "total_success" : result["total_success"],
        "failed_indices": result["failed_indices"],
        "model_used"    : result["model_used"],
        "data"          : {
            "embeddings" : result["embeddings"],
            "confidences": result["confidences"],
        }
    }