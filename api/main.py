import hashlib
import json
import logging
import mimetypes
import os
import re
import smtplib
import ssl
import uuid
import warnings
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from io import BytesIO
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from google.auth.transport import requests as google_auth_requests
from google.api_core.exceptions import GoogleAPICallError
from google.auth.exceptions import DefaultCredentialsError
from google.cloud import firestore, storage
from google.oauth2 import id_token as google_id_token
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener
from pydantic import BaseModel, EmailStr, Field, ValidationError, TypeAdapter
from urllib.parse import quote as url_quote


register_heif_opener()

logger = logging.getLogger(__name__)
MAX_PHOTOS = 3
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_GALLERY_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_GALLERY_OUTPUT_BYTES = 500 * 1024
MAX_CONTACT_REQUEST_BYTES = 16 * 1024 * 1024
MAX_IMAGE_DIMENSION = 1600
JPEG_QUALITY = 82
EMAIL_RATE_LIMIT = 3
EMAIL_RATE_WINDOW = timedelta(hours=1)
CONTACT_NOTIFICATION_EMAIL = "rob@americantreecareco.com"
DEFAULT_GALLERY_ADMIN_EMAIL = "rob@americantreecareco.com"
GALLERY_DIRECTORY = Path(__file__).resolve().parents[1] / "images" / "gallery"
GALLERY_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
RAUL_GALLERY_ITEM_ID = "raul-hernandez"
HIDDEN_RAUL_ITEM_MARKER = ".raul-hernandez-hidden"
SERVICES_CONTENT_FILE = Path(__file__).with_name("services.json")
SERVICES_CONTENT_BLOB = "site-services.json"


class SiteTab(BaseModel):
    id: str
    label: str


class GalleryItem(BaseModel):
    image: str | None = None
    alt: str | None = None
    quote: str | None = None
    attribution: str | None = None
    listed: bool = True
    order: int | None = None


class GalleryMetadata(BaseModel):
    alt: str | None = Field(default=None, max_length=300)
    quote: str | None = Field(default=None, max_length=1000)
    attribution: str | None = Field(default=None, max_length=200)
    listed: bool = True
    order: int | None = Field(default=None, ge=0)


class GalleryListingUpdate(BaseModel):
    listed: bool


class GalleryAdminConfig(BaseModel):
    clientId: str


class GalleryAdminSession(BaseModel):
    email: str


class ServicesContent(BaseModel):
    services: str = Field(min_length=1, max_length=10000)


class SiteContent(BaseModel):
    businessName: str
    services: str
    gallery: list[GalleryItem]
    email: str
    phone: str
    displayPhone: str
    tagline: str
    taglineDetail: str
    copyrightYear: int
    tabs: list[SiteTab]


class ContactReceipt(BaseModel):
    message: str
    referenceId: str
    emailSent: bool


class EmailDeliveryError(Exception):
    pass


app = FastAPI(title="American Tree Care API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200", "http://127.0.0.1:4200"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def limit_contact_request_size(request: Request, call_next):
    if request.url.path == "/api/contact":
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                request_size = int(content_length)
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid request size."},
                )
            if request_size > MAX_CONTACT_REQUEST_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "The contact request is too large."},
                )
    return await call_next(request)


SITE_CONTENT = SiteContent(
    businessName="American Tree Care",
    services=(
        "We focus on tree pruning, removals, and plant healthcare. "
        "Our approach is holistic because tree health depends on the health of the surrounding soil and plants. "
        "We offer a full range of services to maintain and improve the health and beauty of your trees and property. "
        "We provide full inspections to identify potential hazards and recommend the best course of action during any free estimation visit. "
        "We prefer the actions that prevent problems and promote long-term tree health before problems arise. "
        "We will be there in an emergency. "
        "We are a licensed and insured ISA Certified Arborist service promoting beauty in Golden, CO and the surrounding area."
    ),
    gallery=[
        GalleryItem(
            quote="Rob is a very good climber. It was amazing to watch how he pruned my apple tree lowering every limb on ropes.",
            attribution="Raul Hernandez",
        ),
    ],
    email="rob@americantreecareco.com",
    phone="+13033040036",
    displayPhone="(303) 304-0036",
    tagline="Quality arboriculture",
    taglineDetail="At reasonable prices",
    copyrightYear=2026,
    tabs=[
        SiteTab(id="contact", label="Contact"),
        SiteTab(id="services", label="Services"),
        SiteTab(id="gallery", label="Gallery"),
    ],
)


def get_gallery_bucket() -> storage.Bucket | None:
    bucket_name = os.getenv("GALLERY_BUCKET")
    return storage.Client().bucket(bucket_name) if bucket_name else None


def load_services_text() -> str:
    bucket = get_gallery_bucket()
    if bucket:
        blob = bucket.blob(SERVICES_CONTENT_BLOB)
        if not blob.exists():
            return SITE_CONTENT.services
        services_data = blob.download_as_bytes()
    elif SERVICES_CONTENT_FILE.is_file():
        services_data = SERVICES_CONTENT_FILE.read_bytes()
    else:
        return SITE_CONTENT.services

    try:
        payload = json.loads(services_data)
        return ServicesContent.model_validate(payload).services
    except (json.JSONDecodeError, UnicodeDecodeError, ValidationError) as error:
        raise HTTPException(
            status_code=500,
            detail="Saved services content is invalid.",
        ) from error


def save_services_text(content: ServicesContent) -> ServicesContent:
    services = content.services.strip()
    if not services:
        raise HTTPException(status_code=422, detail="Services text cannot be empty.")
    saved_content = ServicesContent(services=services)
    serialized = saved_content.model_dump_json()

    bucket = get_gallery_bucket()
    if bucket:
        bucket.blob(SERVICES_CONTENT_BLOB).upload_from_string(
            serialized,
            content_type="application/json",
        )
    else:
        SERVICES_CONTENT_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary_file = SERVICES_CONTENT_FILE.with_name(
            f".{SERVICES_CONTENT_FILE.name}.{uuid.uuid4().hex}.tmp"
        )
        try:
            temporary_file.write_text(serialized, encoding="utf-8")
            temporary_file.replace(SERVICES_CONTENT_FILE)
        finally:
            if temporary_file.exists():
                temporary_file.unlink()
    return saved_content


def is_raul_quote_hidden(bucket: storage.Bucket | None) -> bool:
    if bucket:
        return bucket.blob(HIDDEN_RAUL_ITEM_MARKER).exists()
    return (GALLERY_DIRECTORY / HIDDEN_RAUL_ITEM_MARKER).is_file()


def set_raul_quote_hidden(hidden: bool, bucket: storage.Bucket | None) -> None:
    if bucket:
        marker = bucket.blob(HIDDEN_RAUL_ITEM_MARKER)
        if hidden:
            marker.upload_from_string("", content_type="text/plain")
        elif marker.exists():
            marker.delete()
        return

    marker_path = GALLERY_DIRECTORY / HIDDEN_RAUL_ITEM_MARKER
    if hidden:
        GALLERY_DIRECTORY.mkdir(parents=True, exist_ok=True)
        marker_path.touch()
    elif marker_path.exists():
        marker_path.unlink()


def load_gallery_metadata(filename: str, bucket: storage.Bucket | None) -> GalleryMetadata:
    sidecar_name = f"{Path(filename).stem}.json"
    if bucket:
        sidecar_blob = bucket.blob(sidecar_name)
        return (
            GalleryMetadata.model_validate_json(sidecar_blob.download_as_bytes())
            if sidecar_blob.exists()
            else GalleryMetadata()
        )

    sidecar_path = GALLERY_DIRECTORY / sidecar_name
    return (
        GalleryMetadata.model_validate_json(sidecar_path.read_text(encoding="utf-8"))
        if sidecar_path.is_file()
        else GalleryMetadata()
    )


def next_gallery_order() -> int:
    listed_items = load_gallery_items()
    return max(
        (item.order for item in listed_items if item.order is not None),
        default=-1,
    ) + 1


def load_gallery_items(include_unlisted: bool = False) -> list[GalleryItem]:
    bucket = get_gallery_bucket()
    raul_quote_hidden = is_raul_quote_hidden(bucket)
    raul_metadata = load_gallery_metadata(f"{RAUL_GALLERY_ITEM_ID}.png", bucket)
    items = []
    if not raul_quote_hidden or include_unlisted:
        default_quote = SITE_CONTENT.gallery[0]
        items.append(
            default_quote.model_copy(
                update={
                    "alt": raul_metadata.alt or default_quote.alt,
                    "quote": raul_metadata.quote or default_quote.quote,
                    "attribution": raul_metadata.attribution or default_quote.attribution,
                    "listed": not raul_quote_hidden,
                    "order": raul_metadata.order if raul_metadata.order is not None else 0,
                }
            )
        )
    if bucket:
        image_names = sorted(
            (
                blob.name
                for blob in bucket.list_blobs()
                if "/" not in blob.name
                and Path(blob.name).suffix.lower() in GALLERY_IMAGE_EXTENSIONS
            ),
            key=str.casefold,
        )
    else:
        if not GALLERY_DIRECTORY.is_dir():
            raise FileNotFoundError(f"Gallery directory does not exist: {GALLERY_DIRECTORY}")
        image_names = sorted(
            (
                path.name
                for path in GALLERY_DIRECTORY.iterdir()
                if path.is_file() and path.suffix.lower() in GALLERY_IMAGE_EXTENSIONS
            ),
            key=str.casefold,
        )

    fallback_order = 1
    for image_name in image_names:
        metadata = load_gallery_metadata(image_name, bucket)
        item_order = metadata.order if metadata.order is not None else fallback_order
        fallback_order += 1
        if not metadata.listed and not include_unlisted:
            continue
        alt = metadata.alt or Path(image_name).stem.replace("-", " ").replace("_", " ").capitalize()
        item = GalleryItem(
            image=f"/api/gallery/image/{url_quote(image_name, safe='')}",
            alt=alt,
            quote=metadata.quote,
            attribution=metadata.attribution,
            listed=metadata.listed,
            order=item_order,
        )
        if Path(image_name).stem == RAUL_GALLERY_ITEM_ID:
            existing_quote = next(
                (index for index, gallery_item in enumerate(items) if gallery_item.image is None),
                None,
            )
            if existing_quote is not None:
                items[existing_quote] = item.model_copy(
                    update={
                        "quote": metadata.quote or items[existing_quote].quote,
                        "attribution": metadata.attribution or items[existing_quote].attribution,
                        "order": item_order if metadata.order is not None else items[existing_quote].order,
                    }
                )
            else:
                items.append(item)
        else:
            items.append(item)
    return sorted(
        items,
        key=lambda item: (
            not item.listed,
            item.order if item.order is not None else 0,
            item.image or "",
        ),
    )


@app.get("/api/site", response_model=SiteContent)
def get_site_content() -> SiteContent:
    return SITE_CONTENT.model_copy(
        update={
            "services": load_services_text(),
            "gallery": load_gallery_items(),
        }
    )


def validate_gallery_filename(filename: str) -> str:
    if (
        not filename
        or "/" in filename
        or "\\" in filename
        or Path(filename).name != filename
        or Path(filename).suffix.lower() not in GALLERY_IMAGE_EXTENSIONS
    ):
        raise HTTPException(status_code=404, detail="Gallery photo not found.")
    return filename


def require_gallery_admin(
    authorization: str | None = Header(default=None),
) -> str:
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    allowed_email = os.getenv("GALLERY_ADMIN_EMAIL", DEFAULT_GALLERY_ADMIN_EMAIL).strip().casefold()
    if not client_id:
        raise HTTPException(status_code=503, detail="Gallery administration is not configured.")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in with the allowed Google account.")

    try:
        claims = google_id_token.verify_oauth2_token(
            authorization.removeprefix("Bearer ").strip(),
            google_auth_requests.Request(),
            client_id,
        )
    except ValueError as error:
        raise HTTPException(status_code=401, detail="Google sign-in token is invalid or expired.") from error

    email = str(claims.get("email", "")).casefold()
    if claims.get("email_verified") is not True or email != allowed_email:
        raise HTTPException(status_code=403, detail="This Google account is not allowed to manage the gallery.")
    return email


@app.get("/api/admin/config", response_model=GalleryAdminConfig)
def get_gallery_admin_config() -> GalleryAdminConfig:
    return GalleryAdminConfig(clientId=os.getenv("GOOGLE_CLIENT_ID", ""))


@app.get("/api/admin/gallery", response_model=list[GalleryItem])
def get_admin_gallery(
    _: str = Depends(require_gallery_admin),
) -> list[GalleryItem]:
    return load_gallery_items(include_unlisted=True)


@app.get("/api/admin/services", response_model=ServicesContent)
def get_admin_services(
    _: str = Depends(require_gallery_admin),
) -> ServicesContent:
    return ServicesContent(services=load_services_text())


@app.put("/api/admin/services", response_model=ServicesContent)
def update_admin_services(
    content: ServicesContent,
    _: str = Depends(require_gallery_admin),
) -> ServicesContent:
    return save_services_text(content)


@app.get("/api/admin/session", response_model=GalleryAdminSession)
def get_gallery_admin_session(
    admin_email: str = Depends(require_gallery_admin),
) -> GalleryAdminSession:
    return GalleryAdminSession(email=admin_email)


def save_gallery_metadata(filename: str, metadata: GalleryMetadata) -> None:
    sidecar_name = f"{Path(filename).stem}.json"
    bucket = get_gallery_bucket()
    if bucket:
        bucket.blob(sidecar_name).upload_from_string(
            metadata.model_dump_json(indent=2),
            content_type="application/json",
        )
    else:
        (GALLERY_DIRECTORY / sidecar_name).write_text(
            metadata.model_dump_json(indent=2),
            encoding="utf-8",
        )


def gallery_image_media_type(filename: str) -> str:
    if Path(filename).suffix.lower() == ".webp":
        return "image/webp"
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


@app.get("/api/gallery/image/{filename}")
def get_gallery_image(filename: str) -> Response:
    filename = validate_gallery_filename(filename)
    bucket = get_gallery_bucket()
    if bucket:
        blob = bucket.blob(filename)
        if not blob.exists():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
        image_data = blob.download_as_bytes()
    else:
        image_path = GALLERY_DIRECTORY / filename
        if not image_path.is_file():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
        image_data = image_path.read_bytes()

    return Response(
        content=image_data,
        media_type=gallery_image_media_type(filename),
        headers={"Cache-Control": "public, max-age=0, must-revalidate"},
    )


def normalize_gallery_image_data(image_data: bytes) -> bytes:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(image_data)) as source:
                if source.format in {"EPS", "PDF", "PS"}:
                    raise HTTPException(status_code=415, detail="Choose a raster image file.")
                source.seek(0)
                source.load()
                image = ImageOps.exif_transpose(source)
                has_alpha = "A" in image.getbands() or image.info.get("transparency") is not None
                image = image.convert("RGBA" if has_alpha else "RGB")

                for max_dimension in (MAX_IMAGE_DIMENSION, 1280, 1024, 800, 640, 512, 400):
                    resized = image.copy()
                    resized.thumbnail(
                        (max_dimension, max_dimension),
                        Image.Resampling.LANCZOS,
                    )
                    for quality in (82, 74, 66, 58, 50, 42, 34, 26):
                        output = BytesIO()
                        resized.save(
                            output,
                            format="WEBP",
                            quality=quality,
                            method=4,
                        )
                        image_data = output.getvalue()
                        if len(image_data) <= MAX_GALLERY_OUTPUT_BYTES:
                            return image_data
    except HTTPException:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        ValueError,
    ) as error:
        raise HTTPException(
            status_code=400,
            detail="The selected file is not a supported or valid image.",
        ) from error
    raise HTTPException(
        status_code=413,
        detail="This image could not be reduced below 500 KB.",
    )


@app.post("/api/admin/gallery", response_model=GalleryItem)
async def upload_gallery_image(
    photo: UploadFile = File(...),
    alt: str | None = Form(default=None),
    quote: str | None = Form(default=None),
    attribution: str | None = Form(default=None),
    existing_item: str | None = Form(default=None),
    _: str = Depends(require_gallery_admin),
) -> GalleryItem:
    raw_filename = (photo.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not raw_filename:
        raise HTTPException(status_code=400, detail="Choose an image file.")
    if existing_item:
        if existing_item != RAUL_GALLERY_ITEM_ID:
            raise HTTPException(status_code=400, detail="That gallery item cannot be attached to a photo.")
        stem = existing_item
    else:
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", Path(raw_filename).stem).strip("-_").lower()
        if not stem:
            raise HTTPException(status_code=400, detail="The photo needs a valid filename.")

    image_data = await photo.read(MAX_GALLERY_UPLOAD_BYTES + 1)
    if len(image_data) > MAX_GALLERY_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Choose an image smaller than 25 MB.")
    image_data = normalize_gallery_image_data(image_data)
    filename = f"{stem}.webp"

    bucket = get_gallery_bucket()
    image_path = GALLERY_DIRECTORY / filename
    if not bucket:
        GALLERY_DIRECTORY.mkdir(parents=True, exist_ok=True)
    existing_images = load_gallery_items(include_unlisted=True)
    if any(
        item.image is not None
        and Path(item.image.rsplit("/", 1)[-1]).stem == stem
        for item in existing_images
    ):
        raise HTTPException(status_code=409, detail="A gallery photo with that name already exists.")
    existing_metadata = load_gallery_metadata(filename, bucket) if existing_item else GalleryMetadata()
    if existing_item:
        current_quote = next(
            (item for item in load_gallery_items() if item.image is None),
            None,
        )
        order = current_quote.order if current_quote is not None else next_gallery_order()
    else:
        order = next_gallery_order()

    if bucket:
        image_blob = bucket.blob(filename)
        sidecar_blob = bucket.blob(f"{Path(filename).stem}.json")
        if image_blob.exists() or (sidecar_blob.exists() and not existing_item):
            raise HTTPException(status_code=409, detail="A gallery item with that filename already exists.")
        content_type = gallery_image_media_type(filename)
        image_blob.upload_from_string(image_data, content_type=content_type)
    else:
        if image_path.exists() or (image_path.with_suffix(".json").exists() and not existing_item):
            raise HTTPException(status_code=409, detail="A gallery item with that filename already exists.")
        image_path.write_bytes(image_data)

    metadata = GalleryMetadata(
        alt=(alt or "").strip() or (
            existing_metadata.alt if existing_item and existing_metadata.alt else
            "Raul Hernandez's apple tree" if existing_item == RAUL_GALLERY_ITEM_ID else
            Path(filename).stem.replace("-", " ").capitalize()
        ),
        quote=(quote or "").strip() or (
            existing_metadata.quote if existing_item and existing_metadata.quote else
            SITE_CONTENT.gallery[0].quote if existing_item == RAUL_GALLERY_ITEM_ID else None
        ),
        attribution=(attribution or "").strip() or (
            existing_metadata.attribution if existing_item and existing_metadata.attribution else
            SITE_CONTENT.gallery[0].attribution if existing_item == RAUL_GALLERY_ITEM_ID else None
        ),
        listed=True,
        order=order,
    )
    save_gallery_metadata(filename, metadata)
    if existing_item == RAUL_GALLERY_ITEM_ID:
        set_raul_quote_hidden(False, bucket)
    return GalleryItem(
        image=f"/api/gallery/image/{url_quote(filename, safe='')}",
        alt=metadata.alt,
        quote=metadata.quote,
        attribution=metadata.attribution,
        listed=metadata.listed,
        order=metadata.order,
    )


@app.delete("/api/admin/gallery/{filename}")
def unlist_gallery_item(
    filename: str,
    _: str = Depends(require_gallery_admin),
) -> dict[str, str]:
    bucket = get_gallery_bucket()
    if filename == RAUL_GALLERY_ITEM_ID:
        if is_raul_quote_hidden(bucket):
            raise HTTPException(status_code=404, detail="Gallery item not found.")
        metadata = load_gallery_metadata(f"{RAUL_GALLERY_ITEM_ID}.png", bucket)
        save_gallery_metadata(
            f"{RAUL_GALLERY_ITEM_ID}.png",
            metadata.model_copy(update={"listed": False}),
        )
        set_raul_quote_hidden(True, bucket)
        return {"message": "Gallery item removed from the gallery listing."}

    filename = validate_gallery_filename(filename)
    if bucket:
        image_blob = bucket.blob(filename)
        if not image_blob.exists():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
    else:
        image_path = GALLERY_DIRECTORY / filename
        if not image_path.is_file():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
    metadata = load_gallery_metadata(filename, bucket)

    save_gallery_metadata(filename, metadata.model_copy(update={"listed": False}))
    if Path(filename).stem == RAUL_GALLERY_ITEM_ID:
        set_raul_quote_hidden(True, bucket)
    return {"message": "Gallery item removed from the gallery listing. Files were kept."}


@app.put("/api/admin/gallery/{filename}/listing")
def update_gallery_listing(
    filename: str,
    listing: GalleryListingUpdate,
    _: str = Depends(require_gallery_admin),
) -> dict[str, bool]:
    bucket = get_gallery_bucket()
    if filename == RAUL_GALLERY_ITEM_ID:
        was_hidden = is_raul_quote_hidden(bucket)
        metadata = load_gallery_metadata(f"{RAUL_GALLERY_ITEM_ID}.png", bucket)
        order = (
            next_gallery_order()
            if listing.listed and was_hidden
            else metadata.order
        )
        save_gallery_metadata(
            f"{RAUL_GALLERY_ITEM_ID}.png",
            metadata.model_copy(update={"listed": listing.listed, "order": order}),
        )
        set_raul_quote_hidden(not listing.listed, bucket)
        return {"listed": listing.listed}

    filename = validate_gallery_filename(filename)
    if bucket:
        if not bucket.blob(filename).exists():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
    else:
        if not (GALLERY_DIRECTORY / filename).is_file():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
    metadata = load_gallery_metadata(filename, bucket)
    order = (
        next_gallery_order()
        if listing.listed and not metadata.listed
        else metadata.order
    )

    save_gallery_metadata(
        filename,
        metadata.model_copy(update={"listed": listing.listed, "order": order}),
    )
    if Path(filename).stem == RAUL_GALLERY_ITEM_ID:
        set_raul_quote_hidden(not listing.listed, bucket)
    return {"listed": listing.listed}


@app.put("/api/admin/gallery/{filename}/image")
async def replace_gallery_image(
    filename: str,
    photo: UploadFile = File(...),
    _: str = Depends(require_gallery_admin),
) -> dict[str, str]:
    filename = validate_gallery_filename(filename)
    image_data = await photo.read(MAX_GALLERY_UPLOAD_BYTES + 1)
    if len(image_data) > MAX_GALLERY_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Choose an image smaller than 25 MB.")
    image_data = normalize_gallery_image_data(image_data)
    target_filename = f"{Path(filename).stem}.webp"

    bucket = get_gallery_bucket()
    if bucket:
        image_blob = bucket.blob(filename)
        if not image_blob.exists():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
        target_blob = bucket.blob(target_filename)
        if target_filename != filename and target_blob.exists():
            raise HTTPException(status_code=409, detail="A WebP gallery photo with that name already exists.")
        target_blob.upload_from_string(image_data, content_type="image/webp")
        if target_filename != filename:
            try:
                image_blob.delete()
            except GoogleAPICallError as error:
                try:
                    target_blob.delete()
                except GoogleAPICallError:
                    logger.exception("Unable to roll back a gallery photo replacement.")
                raise HTTPException(
                    status_code=502,
                    detail="Unable to remove the previous gallery photo during replacement.",
                ) from error
    else:
        source_path = GALLERY_DIRECTORY / filename
        target_path = GALLERY_DIRECTORY / target_filename
        if not source_path.is_file():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
        if target_filename != filename and target_path.exists():
            raise HTTPException(status_code=409, detail="A WebP gallery photo with that name already exists.")
        temporary_path = target_path.with_name(f".{target_filename}.{uuid.uuid4().hex}.tmp")
        try:
            temporary_path.write_bytes(image_data)
            temporary_path.replace(target_path)
            if target_filename != filename:
                source_path.unlink()
        except OSError as error:
            if temporary_path.exists():
                temporary_path.unlink()
            if target_filename != filename and target_path.exists():
                target_path.unlink()
            raise HTTPException(
                status_code=500,
                detail="Unable to replace the gallery photo.",
            ) from error

    return {
        "message": "Gallery photo replaced.",
        "image": f"/api/gallery/image/{url_quote(target_filename, safe='')}",
    }


@app.delete("/api/admin/gallery/{filename}/permanent")
def delete_gallery_image_permanently(
    filename: str,
    _: str = Depends(require_gallery_admin),
) -> dict[str, str]:
    filename = validate_gallery_filename(filename)
    bucket = get_gallery_bucket()
    sidecar_name = f"{Path(filename).stem}.json"
    if bucket:
        image_blob = bucket.blob(filename)
        if not image_blob.exists():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
        image_blob.delete()
        sidecar_blob = bucket.blob(sidecar_name)
        if sidecar_blob.exists():
            sidecar_blob.delete()
    else:
        image_path = GALLERY_DIRECTORY / filename
        if not image_path.is_file():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
        sidecar_path = GALLERY_DIRECTORY / sidecar_name
        try:
            image_path.unlink()
            if sidecar_path.is_file():
                sidecar_path.unlink()
        except OSError as error:
            raise HTTPException(
                status_code=500,
                detail="Unable to permanently delete the gallery photo.",
            ) from error
    if Path(filename).stem == RAUL_GALLERY_ITEM_ID:
        set_raul_quote_hidden(True, bucket)
    return {"message": "Gallery photo and wording permanently deleted."}


@app.put("/api/admin/gallery/{filename}", response_model=GalleryItem)
def update_gallery_metadata(
    filename: str,
    metadata: GalleryMetadata,
    _: str = Depends(require_gallery_admin),
) -> GalleryItem:
    filename = validate_gallery_filename(filename)
    bucket = get_gallery_bucket()
    if bucket:
        if not bucket.blob(filename).exists():
            raise HTTPException(status_code=404, detail="Gallery photo not found.")
    elif not (GALLERY_DIRECTORY / filename).is_file():
        raise HTTPException(status_code=404, detail="Gallery photo not found.")

    existing_metadata = load_gallery_metadata(filename, bucket)
    metadata = GalleryMetadata(
        alt=(metadata.alt or "").strip() or Path(filename).stem.replace("-", " ").capitalize(),
        quote=(metadata.quote or "").strip() or None,
        attribution=(metadata.attribution or "").strip() or None,
        listed=existing_metadata.listed,
        order=existing_metadata.order,
    )
    save_gallery_metadata(filename, metadata)
    return GalleryItem(
        image=f"/api/gallery/image/{url_quote(filename, safe='')}",
        alt=metadata.alt,
        quote=metadata.quote,
        attribution=metadata.attribution,
        listed=metadata.listed,
        order=metadata.order,
    )


@app.get("/api/health")
def get_health() -> dict[str, str]:
    return {"status": "ok"}


def get_firestore_client() -> firestore.Client:
    return firestore.Client()


def get_contact_bucket() -> storage.Bucket:
    bucket_name = os.getenv("CONTACT_UPLOAD_BUCKET")
    if not bucket_name:
        raise HTTPException(
            status_code=503,
            detail="The contact form is not configured yet.",
        )
    return storage.Client().bucket(bucket_name)


def email_document_id(email: str) -> str:
    return hashlib.sha256(email.encode("utf-8")).hexdigest()


def updated_rate_limit_state(
    current: dict[str, object] | None,
    now: datetime,
) -> dict[str, object] | None:
    current = current or {}
    window_start = current.get("window_started_at")
    raw_count = current.get("submission_count", 0)
    count = raw_count if isinstance(raw_count, int) else 0

    if isinstance(window_start, datetime) and now - window_start < EMAIL_RATE_WINDOW:
        if count >= EMAIL_RATE_LIMIT:
            return None
        count += 1
    else:
        window_start = now
        count = 1

    return {
        "window_started_at": window_start,
        "submission_count": count,
        "expires_at": now + EMAIL_RATE_WINDOW,
    }


def reserve_email_submission(client: firestore.Client, email: str) -> bool:
    rate_ref = client.collection("contactSubmissionRateLimits").document(
        email_document_id(email)
    )
    now = datetime.now(timezone.utc)

    @firestore.transactional
    def update_rate_limit(transaction: firestore.Transaction) -> bool:
        snapshot = rate_ref.get(transaction=transaction)
        current = snapshot.to_dict() if snapshot.exists else None
        updated_state = updated_rate_limit_state(current, now)
        if updated_state is None:
            return False
        transaction.set(rate_ref, updated_state)
        return True

    return update_rate_limit(client.transaction())


def resize_photo(data: bytes) -> tuple[bytes, str, str, int, int] | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                image_format = source.format
                if image_format not in {"JPEG", "PNG", "WEBP"}:
                    return None
                source.load()
                image = ImageOps.exif_transpose(source)
                image.thumbnail(
                    (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION),
                    Image.Resampling.LANCZOS,
                )
                width, height = image.size
                output = BytesIO()

                if image_format == "JPEG":
                    image.convert("RGB").save(
                        output,
                        format="JPEG",
                        quality=JPEG_QUALITY,
                        optimize=True,
                        progressive=True,
                    )
                    return output.getvalue(), "image/jpeg", ".jpg", width, height
                if image_format == "PNG":
                    image.save(output, format="PNG", optimize=True)
                    return output.getvalue(), "image/png", ".png", width, height

                mode = "RGBA" if "A" in image.getbands() else "RGB"
                image.convert(mode).save(
                    output,
                    format="WEBP",
                    quality=JPEG_QUALITY,
                    method=6,
                )
                return output.getvalue(), "image/webp", ".webp", width, height
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        ValueError,
    ):
        return None


def send_contact_email(
    name: str,
    address: str,
    phone: str,
    email: str,
    description: str,
    photo_data: list[tuple[bytes, str, str, int, int]],
) -> None:
    smtp_host = os.getenv("SMTP_HOST")
    smtp_username = os.getenv("SMTP_USERNAME")
    smtp_password = os.getenv("SMTP_PASSWORD")
    from_address = os.getenv("SMTP_FROM", smtp_username or "")
    try:
        smtp_port = int(os.getenv("SMTP_PORT", "587"))
    except ValueError as error:
        raise EmailDeliveryError("SMTP_PORT must be a number.") from error

    if (
        smtp_host is None
        or smtp_username is None
        or smtp_password is None
        or not from_address
    ):
        raise EmailDeliveryError("SMTP configuration is incomplete.")
    if not 1 <= smtp_port <= 65535:
        raise EmailDeliveryError("SMTP_PORT is outside the valid range.")

    message = EmailMessage()
    message["Subject"] = "New estimate request"
    message["From"] = from_address
    message["To"] = CONTACT_NOTIFICATION_EMAIL
    message["Reply-To"] = email
    message.set_content(
        f"Name: {name}\n"
        f"Phone: {phone}\n"
        f"Email: {email}\n"
        f"Property address: {address}\n\n"
        f"How can we help?\n{description}\n"
    )
    for index, (content, content_type, extension, _, _) in enumerate(photo_data, 1):
        subtype = content_type.split("/", maxsplit=1)[1]
        message.add_attachment(
            content,
            maintype="image",
            subtype=subtype,
            filename=f"customer-photo-{index}{extension}",
        )

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(smtp_username, smtp_password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        raise EmailDeliveryError("SMTP could not send the contact notification.") from error


def is_valid_phone_number(phone: str) -> bool:
    if not re.fullmatch(r"\+?[0-9\s().-]+", phone):
        return False
    digits = re.sub(r"\D", "", phone)
    return 7 <= len(digits) <= 15


def remove_uploaded_objects(bucket: storage.Bucket, object_names: list[str]) -> None:
    for object_name in object_names:
        try:
            bucket.blob(object_name).delete()
        except GoogleAPICallError:
            logger.exception("Unable to clean up a failed contact photo upload.")


def save_contact_records(
    client: firestore.Client,
    normalized_email: str,
    submission_id: str,
    customer_data: dict[str, object],
    submission_data: dict[str, object],
    photo_records: list[dict[str, object]],
) -> int:
    customer_ref = client.collection("customers").document(
        email_document_id(normalized_email)
    )
    counter_ref = client.collection("counters").document("customers")
    submission_ref = client.collection("contactSubmissions").document(submission_id)

    @firestore.transactional
    def save_records(transaction: firestore.Transaction) -> int:
        customer_snapshot = customer_ref.get(transaction=transaction)
        existing_customer = customer_snapshot.to_dict() or {}
        existing_id = existing_customer.get("id")

        if isinstance(existing_id, int) and not isinstance(existing_id, bool):
            customer_id = existing_id
        else:
            counter_snapshot = counter_ref.get(transaction=transaction)
            counter_data = counter_snapshot.to_dict() if counter_snapshot.exists else {}
            last_id = (counter_data or {}).get("last_id", 0)
            if not isinstance(last_id, int) or isinstance(last_id, bool):
                raise ValueError("The customer ID counter is invalid.")
            customer_id = last_id + 1
            transaction.set(counter_ref, {"last_id": customer_id})
            customer_data["created_at"] = firestore.SERVER_TIMESTAMP

        customer_record = {
            **customer_data,
            "id": customer_id,
            "updated_at": firestore.SERVER_TIMESTAMP,
        }
        transaction.set(customer_ref, customer_record, merge=True)
        transaction.create(
            submission_ref,
            {**submission_data, "customer_id": customer_id},
        )
        for index, photo_record in enumerate(photo_records, 1):
            photo_ref = client.collection("customerPhotos").document(
                f"{submission_id}-{index}"
            )
            transaction.create(
                photo_ref,
                {**photo_record, "customer_id": customer_id},
            )
        return customer_id

    return save_records(client.transaction())


@app.post(
    "/api/contact",
    response_model=ContactReceipt,
    status_code=201,
)
def create_contact_submission(
    name: str = Form(..., min_length=1, max_length=100),
    address: str = Form(..., min_length=1, max_length=250),
    phone: str = Form(..., min_length=7, max_length=40),
    email: str = Form(..., min_length=3, max_length=254),
    description: str = Form(..., min_length=1, max_length=2000),
    website: str = Form(default="", max_length=200),
    photos: list[UploadFile] | None = File(default=None),
) -> ContactReceipt:
    cleaned_name = name.strip()
    cleaned_address = address.strip()
    cleaned_phone = phone.strip()
    cleaned_description = description.strip()
    if not all((cleaned_name, cleaned_address, cleaned_phone, cleaned_description)):
        raise HTTPException(status_code=422, detail="Complete all required fields.")
    if not is_valid_phone_number(cleaned_phone):
        raise HTTPException(status_code=422, detail="Enter a valid phone number.")
    if website.strip():
        raise HTTPException(status_code=400, detail="The submission could not be accepted.")

    try:
        normalized_email = str(TypeAdapter(EmailStr).validate_python(email.strip())).lower()
    except ValidationError as error:
        raise HTTPException(status_code=422, detail="Enter a valid email address.") from error

    uploaded_photos = [photo for photo in photos or [] if photo.filename]
    if len(uploaded_photos) > MAX_PHOTOS:
        raise HTTPException(
            status_code=413,
            detail=f"Choose no more than {MAX_PHOTOS} photos.",
        )

    photo_data: list[tuple[bytes, str, str, int, int]] = []
    for photo in uploaded_photos:
        content = photo.file.read(MAX_PHOTO_BYTES + 1)
        if len(content) > MAX_PHOTO_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Each photo must be 5 MB or smaller.",
            )
        resized_photo = resize_photo(content)
        if resized_photo is None:
            raise HTTPException(
                status_code=415,
                detail="Photos must be JPG, PNG, or WebP images.",
            )
        photo_data.append(resized_photo)

    try:
        client = get_firestore_client()
        bucket = get_contact_bucket()
        if not reserve_email_submission(client, normalized_email):
            raise HTTPException(
                status_code=429,
                detail="Too many submissions for this email. Please try again later.",
            )
    except (DefaultCredentialsError, GoogleAPICallError) as error:
        logger.exception("Unable to apply contact submission rate limits.")
        raise HTTPException(
            status_code=503,
            detail="The contact form is temporarily unavailable. Please try again later.",
        ) from error
    except HTTPException:
        raise

    customer_document_id = email_document_id(normalized_email)

    submission_id = uuid.uuid4().hex
    uploaded_object_names: list[str] = []
    photo_records: list[dict[str, object]] = []
    try:
        for index, (content, content_type, extension, width, height) in enumerate(
            photo_data,
            1,
        ):
            object_name = (
                f"customer-photos/{customer_document_id}/{submission_id}/"
                f"{index}{extension}"
            )
            bucket.blob(object_name).upload_from_string(
                content,
                content_type=content_type,
                if_generation_match=0,
            )
            uploaded_object_names.append(object_name)
            photo_records.append(
                {
                    "submission_id": submission_id,
                    "object_name": object_name,
                    "content_type": content_type,
                    "size_bytes": len(content),
                    "width": width,
                    "height": height,
                    "created_at": firestore.SERVER_TIMESTAMP,
                }
            )
    except (DefaultCredentialsError, GoogleAPICallError) as error:
        remove_uploaded_objects(bucket, uploaded_object_names)
        logger.exception("Unable to store contact photos.")
        raise HTTPException(
            status_code=503,
            detail="Photos could not be saved. Please try again later.",
        ) from error

    customer_data: dict[str, object] = {
        "name": cleaned_name,
        "email": normalized_email,
        "phone": cleaned_phone,
        "address": cleaned_address,
        "last_submission_id": submission_id,
    }
    submission_data: dict[str, object] = {
        "name": cleaned_name,
        "address": cleaned_address,
        "phone": cleaned_phone,
        "email": normalized_email,
        "description": cleaned_description,
        "photo_ids": [
            f"{submission_id}-{index}"
            for index in range(1, len(photo_records) + 1)
        ],
        "email_status": "pending",
        "status": "new",
        "created_at": firestore.SERVER_TIMESTAMP,
    }
    submission_ref = client.collection("contactSubmissions").document(submission_id)
    try:
        customer_id = save_contact_records(
            client,
            normalized_email,
            submission_id,
            customer_data,
            submission_data,
            photo_records,
        )
    except (DefaultCredentialsError, GoogleAPICallError) as error:
        remove_uploaded_objects(bucket, uploaded_object_names)
        logger.exception("Unable to save customer and contact records.")
        raise HTTPException(
            status_code=503,
            detail="Your request could not be saved. Please try again later.",
        ) from error

    logger.info(
        "Contact request saved customer_id=%s submission_id=%s photo_count=%d",
        customer_id,
        submission_id,
        len(photo_records),
    )

    email_sent = True
    try:
        send_contact_email(
            cleaned_name,
            cleaned_address,
            cleaned_phone,
            normalized_email,
            cleaned_description,
            photo_data,
        )
    except EmailDeliveryError as error:
        email_sent = False
        logger.error(
            "Contact notification email failed submission_id=%s reason=%s",
            submission_id,
            type(error).__name__,
        )
        try:
            submission_ref.update(
                {
                    "email_status": "failed",
                    "email_error": type(error).__name__,
                    "email_attempted_at": firestore.SERVER_TIMESTAMP,
                }
            )
        except (DefaultCredentialsError, GoogleAPICallError):
            logger.exception(
                "Unable to record email failure status submission_id=%s",
                submission_id,
            )
    else:
        logger.info("Contact notification email sent submission_id=%s", submission_id)
        try:
            submission_ref.update(
                {
                    "email_status": "sent",
                    "email_sent_at": firestore.SERVER_TIMESTAMP,
                }
            )
        except (DefaultCredentialsError, GoogleAPICallError):
            logger.exception(
                "Unable to record email success status submission_id=%s",
                submission_id,
            )

    return ContactReceipt(
        message=(
            "Thank you! We'll be in contact as soon as possible."
            if email_sent
            else (
                "Your request was saved, but the notification email could not be sent. "
                "Please contact American Tree Care directly."
            )
        ),
        referenceId=submission_id,
        emailSent=email_sent,
    )
