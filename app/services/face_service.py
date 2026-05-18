import io
import numpy as np
from PIL import Image
from deepface import DeepFace
from loguru import logger

MODEL_NAME       = "Facenet512"
DETECTOR_BACKEND = "retinaface"
MIN_FACE_SIZE    = (80, 80)


class FaceService:

    @staticmethod
    def warmup_model() -> None:
        try:
            dummy = np.zeros((160, 160, 3), dtype=np.uint8)
            DeepFace.represent(
                img_path=dummy,
                model_name=MODEL_NAME,
                detector_backend="skip",
                enforce_detection=False,
            )
            logger.info(f"✓ Model {MODEL_NAME} berhasil di-load ke memory.")
        except Exception as e:
            logger.warning(f"⚠ Warmup model gagal, akan di-load saat request pertama: {e}")

    @staticmethod
    def extract_single(image_bytes: bytes) -> dict:
        logger.info(f"[extract_single] Memproses gambar {len(image_bytes)//1024}KB...")

        try:
            img = Image.open(io.BytesIO(image_bytes))
            if img.mode != "RGB":
                img = img.convert("RGB")

            logger.debug(f"[extract_single] Ukuran gambar: {img.size}, mode: {img.mode}")

            results = DeepFace.represent(
                img_path=np.array(img),
                model_name=MODEL_NAME,
                detector_backend=DETECTOR_BACKEND,
                enforce_detection=True,
                align=True,
            )

            if not results:
                logger.warning("[extract_single] Tidak ada wajah terdeteksi.")
                return FaceService._error_result("Tidak ada wajah terdeteksi pada foto.")

            if len(results) > 1:
                logger.warning(f"[extract_single] Terdeteksi {len(results)} wajah.")
                return FaceService._error_result(
                    f"Terdeteksi {len(results)} wajah dalam foto. Pastikan hanya 1 wajah dalam frame."
                )

            face_data   = results[0]
            embedding   = face_data["embedding"]
            confidence  = face_data.get("face_confidence", 1.0)
            facial_area = face_data.get("facial_area", {})

            logger.debug(f"[extract_single] facial_area: {facial_area}, confidence: {confidence:.4f}")

            if not FaceService._is_face_large_enough(facial_area):
                logger.warning(f"[extract_single] Wajah terlalu kecil: {facial_area}")
                return FaceService._error_result(
                    "Wajah terlalu kecil atau terlalu jauh dari kamera. Dekatkan wajah ke kamera."
                )

            logger.success(
                f"[extract_single] ✓ Embedding berhasil. "
                f"Confidence: {confidence:.4f}, "
                f"Ukuran wajah: {facial_area.get('w')}x{facial_area.get('h')}px"
            )

            return {
                "success"    : True,
                "embedding"  : embedding,
                "confidence" : round(confidence, 4),
                "face_count" : 1,
                "error"      : None,
                "message"    : "Wajah berhasil dideteksi dan embedding berhasil di-extract.",
            }

        except ValueError as e:
            logger.warning(f"[extract_single] Wajah tidak terdeteksi (ValueError): {e}")
            return FaceService._error_result(
                "Wajah tidak terdeteksi pada foto. Pastikan pencahayaan cukup dan wajah terlihat jelas."
            )
        except Exception as e:
            logger.error(f"[extract_single] Error tidak terduga: {e}")
            return FaceService._error_result(f"Gagal memproses gambar: {str(e)}")

    @staticmethod
    def extract_batch(images_bytes: list) -> dict:
        total = len(images_bytes)
        logger.info(f"[extract_batch] Mulai proses {total} foto...")

        embeddings     = []
        confidences    = []
        failed_indices = []

        for idx, image_bytes in enumerate(images_bytes):
            logger.info(f"[extract_batch] Memproses foto {idx+1}/{total}...")
            result = FaceService.extract_single(image_bytes)

            if result["success"]:
                embeddings.append(result["embedding"])
                confidences.append(result["confidence"])
                logger.success(
                    f"[extract_batch] ✓ Foto {idx+1}/{total} OK "
                    f"(confidence={result['confidence']:.4f})"
                )
            else:
                failed_indices.append(idx)
                logger.warning(
                    f"[extract_batch] ✗ Foto {idx+1}/{total} GAGAL — {result['error']}"
                )

        logger.info(
            f"[extract_batch] Selesai: {len(embeddings)} berhasil, "
            f"{len(failed_indices)} gagal dari {total} foto."
        )

        if not embeddings:
            return {
                "embeddings"    : [],
                "confidences"   : [],
                "model_used"    : MODEL_NAME,
                "total_input"   : total,
                "total_success" : 0,
                "failed_indices": failed_indices,
                "error"         : "Semua foto gagal di-extract. Pastikan wajah terlihat jelas, pencahayaan cukup, dan tidak ada objek yang menghalangi wajah.",
                "message"       : None,
            }

        if len(embeddings) < 2:
            return {
                "embeddings"    : [],
                "confidences"   : [],
                "model_used"    : MODEL_NAME,
                "total_input"   : total,
                "total_success" : len(embeddings),
                "failed_indices": failed_indices,
                "error"         : f"Hanya {len(embeddings)} dari {total} foto berhasil diproses. Minimal 2 foto valid diperlukan untuk enrollment.",
                "message"       : None,
            }

        avg_confidence = sum(confidences) / len(confidences)
        logger.success(
            f"[extract_batch] ✓ Batch selesai. "
            f"{len(embeddings)}/{total} foto valid. "
            f"Rata-rata confidence: {avg_confidence:.4f}"
        )

        return {
            "embeddings"    : embeddings,
            "confidences"   : confidences,
            "model_used"    : MODEL_NAME,
            "total_input"   : total,
            "total_success" : len(embeddings),
            "failed_indices": failed_indices,
            "error"         : None,
            "message"       : f"{len(embeddings)} dari {total} foto berhasil diproses. Rata-rata confidence: {round(avg_confidence * 100, 2)}%",
        }

    @staticmethod
    def _is_face_large_enough(facial_area: dict) -> bool:
        w = facial_area.get("w", 999)
        h = facial_area.get("h", 999)
        return w >= MIN_FACE_SIZE[0] and h >= MIN_FACE_SIZE[1]

    @staticmethod
    def _error_result(message: str) -> dict:
        return {
            "success"   : False,
            "embedding" : None,
            "confidence": None,
            "face_count": 0,
            "error"     : message,
            "message"   : None,
        }