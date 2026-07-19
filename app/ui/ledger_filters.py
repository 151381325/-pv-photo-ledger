from dataclasses import dataclass

from app.domain.models import PhotoRecord


@dataclass(frozen=True, slots=True)
class LedgerFilters:
    date: str = ""
    project_name: str = ""
    area: str = ""
    array_name: str = ""
    process: str = ""
    archive_status: str = ""
    keyword: str = ""


def filter_photos(
    photos: tuple[PhotoRecord, ...],
    filters: LedgerFilters,
) -> tuple[PhotoRecord, ...]:
    keyword = filters.keyword.strip().casefold()
    return tuple(
        photo
        for photo in photos
        if (not filters.date or photo.captured_at[:10] == filters.date)
        and (not filters.project_name or photo.project_name == filters.project_name)
        and (not filters.area or photo.area == filters.area)
        and (not filters.array_name or photo.array_name == filters.array_name)
        and (not filters.process or photo.process == filters.process)
        and (not filters.archive_status or photo.archive_status == filters.archive_status)
        and (
            not keyword
            or any(
                keyword in value.casefold()
                for value in (
                    photo.original_file_name,
                    photo.description,
                    photo.notes,
                )
            )
        )
    )
