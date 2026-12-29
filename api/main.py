import hashlib
import logging
import os
import re
import smtplib
import ssl
import uuid
import warnings
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from io import BytesIO

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from google.api_core.exceptions import GoogleAPICallError
from google.auth.exceptions import DefaultCredentialsError
from google.cloud import firestore, storage
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, EmailStr, ValidationError, TypeAdapter


logger = logging.getLogger(__name__)
MAX_PHOTOS = 3
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_CONTACT_REQUEST_BYTES = 16 * 1024 * 1024
MAX_IMAGE_DIMENSION = 1600
JPEG_QUALITY = 82
EMAIL_RATE_LIMIT = 3
EMAIL_RATE_WINDOW = timedelta(hours=1)
CONTACT_NOTIFICATION_EMAIL = "rob@americantreecareco.com"


class SiteTab(BaseModel):
    id: str
    label: str


class SiteContent(BaseModel):
    businessName: str
    services: str
    gallery: str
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
    gallery="Rob is a very good climber. It was amazing to watch how he pruned my apple tree lowering every limb on ropes.  --- Raul Hernandez",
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


@app.get("/api/site", response_model=SiteContent)
def get_site_content() -> SiteContent:
    return SITE_CONTENT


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
