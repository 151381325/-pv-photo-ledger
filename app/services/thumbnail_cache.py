from pathlib import Path

from PIL import Image, ImageOps


class ThumbnailCache:
    def __init__(self, cache_root: Path) -> None:
        self._root = cache_root.resolve()

    def _thumb_path(self, photo_id: str) -> Path:
        """Return the cache path for a photo_id, guarding against traversal."""
        safe = photo_id.replace("\\", "/").lstrip("/")
        candidate = (self._root / f"{safe}.jpg").resolve()
        try:
            if not candidate.is_relative_to(self._root):
                raise ValueError(f"缓存路径越界: {photo_id}")
        except ValueError:
            raise ValueError(f"缓存路径越界: {photo_id}") from None
        return candidate

    def create(self, photo_id: str, source_path: Path) -> Path:
        thumb_path = self._thumb_path(photo_id)
        thumb_path.parent.mkdir(parents=True, exist_ok=True)

        with Image.open(source_path) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((320, 320))
            img = img.convert("RGB")
            img.save(thumb_path, "JPEG", quality=75)

        return thumb_path

    def read(self, photo_id: str) -> Path:
        thumb_path = self._thumb_path(photo_id)
        if not thumb_path.is_file():
            raise FileNotFoundError(f"缩略图不存在: {photo_id}")
        return thumb_path

    def delete(self, photo_id: str) -> None:
        try:
            thumb_path = self._thumb_path(photo_id)
        except ValueError:
            return  # path traversal attempt — silently reject
        thumb_path.unlink(missing_ok=True)
