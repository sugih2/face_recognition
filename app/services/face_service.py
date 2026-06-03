import io
import numpy as np
from PIL import Image
from deepface import DeepFace
from loguru import logger

MODEL_NAME       = "Facenet512"
DETECTOR_BACKEND = "retinaface"
# DETECTOR_BACKEND = "opencv"
MIN_FACE_SIZE    = (80, 80)
MIN_CONFIDENCE = 0.85


class FaceService:

    @staticmethod
    def _validate_image_quality(img: Image.Image) -> dict:
        """
        Validasi kualitas foto sebelum dikirim ke RetinaFace.
        Return: {"valid": True} atau {"valid": False, "reason": "..."}
        """
        img_array = np.array(img)

        # 1. Validasi resolusi
        w, h = img.size
        if w < MIN_RESOLUTION_W or h < MIN_RESOLUTION_H:
            return {
                "valid" : False,
                "reason": f"Resolusi foto terlalu kecil ({w}x{h}px). Minimal {MIN_RESOLUTION_W}x{MIN_RESOLUTION_H}px."
            }

        if w > MAX_RESOLUTION_W or h > MAX_RESOLUTION_H:
            return {
                "valid" : False,
                "reason": f"Resolusi foto terlalu besar ({w}x{h}px). Maksimal {MAX_RESOLUTION_W}x{MAX_RESOLUTION_H}px."
            }

        # 2. Validasi kecerahan (brightness)
        gray       = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY)
        brightness = float(np.mean(gray))

        if brightness < MIN_BRIGHTNESS:
            return {
                "valid" : False,
                "reason": f"Foto terlalu gelap (brightness: {brightness:.1f}). Pastikan pencahayaan cukup."
            }

        if brightness > MAX_BRIGHTNESS:
            return {
                "valid" : False,
                "reason": f"Foto terlalu terang/overexposed (brightness: {brightness:.1f}). Hindari cahaya langsung ke kamera."
            }

        # 3. Validasi ketajaman (sharpness) — blur detection
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        if sharpness < MIN_SHARPNESS:
            return {
                "valid" : False,
                "reason": f"Foto terlalu buram (sharpness: {sharpness:.1f}). Pastikan kamera fokus dan tidak goyang."
            }

        # 4. Validasi kontras — foto flat/monoton
        contrast = float(np.std(gray))
        if contrast < 20:
            return {
                "valid" : False,
                "reason": "Kontras foto terlalu rendah. Pastikan ada perbedaan cahaya antara wajah dan background."
            }

        logger.debug(
            f"[validate] ✓ Resolusi: {w}x{h}, "
            f"Brightness: {brightness:.1f}, "
            f"Sharpness: {sharpness:.1f}, "
            f"Contrast: {contrast:.1f}"
        )

        return {"valid": True}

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

            if confidence < MIN_CONFIDENCE:
                logger.warning(f"[extract_single] Confidence terlalu rendah: {confidence:.4f}")
                return FaceService._error_result(
                    f"Kualitas deteksi wajah rendah ({round(confidence * 100, 1)}%). "
                    "Pastikan seluruh wajah terlihat jelas dan tidak ada yang terhalangi."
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
                "Wajah tidak terdeteksi pada foto. Pastikan mengikuti panduan dan peraturan absensi."
            )
        except Exception as e:
            logger.error(f"[extract_single] Error tidak terduga: {e}")
            return FaceService._error_result(f"Gagal memproses gambar: {str(e)}")

    @staticmethod
    def extract_batch(images_bytes: list) -> dict:
        total = len(images_bytes)
        logger.info(f"[extract_batch] Mulai proses {total} foto...")

        embeddings      = []
        confidences     = []
        failed_indices  = []
        failed_reasons  = []

        for idx, image_bytes in enumerate(images_bytes):
            logger.info(f"[extract_batch] Memproses foto {idx+1}/{total}...")
            result = FaceService.extract_single(image_bytes)

            if result["success"]:
                embeddings.append(result["embedding"])
                confidences.append(result["confidence"])
                logger.success(
                    f"[extract_batch] Foto {idx+1}/{total} OK "
                    f"(confidence={result['confidence']:.4f}, detector={result.get('detector', 'unknown')})"
                )
            else:
                failed_indices.append(idx)
                failed_reasons.append({
                    "foto"   : idx + 1,
                    "alasan" : result["error"],
                })
                logger.warning(
                    f"[extract_batch] Foto {idx+1}/{total} GAGAL - {result['error']}"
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
                "failed_reasons": failed_reasons,
                "error"         : "Semua foto gagal di-extract. Pastikan wajah terlihat jelas, pencahayaan cukup, dan tidak ada objek yang menghalangi wajah.",
                "message"       : None,
            }

        if failed_indices:
            detail_pesan = " | ".join([
                f"Foto {f['foto']}: {f['alasan']}"
                for f in failed_reasons
            ])

            logger.warning(f"[extract_batch] Detail gagal: {detail_pesan}")

            return {
                "embeddings"    : [],
                "confidences"   : [],
                "model_used"    : MODEL_NAME,
                "total_input"   : total,
                "total_success" : len(embeddings),
                "failed_indices": failed_indices,
                "failed_reasons": failed_reasons,
                "error"         : f"Enrollment gagal. {detail_pesan}. Silakan ulangi pengambilan foto.",
                "message"       : None,
            }

        avg_confidence = sum(confidences) / len(confidences)
        logger.success(
            f"[extract_batch] Batch selesai. "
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
            "failed_reasons": [],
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