import os
import unittest
from io import BytesIO
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from api.main import (
    EmailDeliveryError,
    app,
    send_contact_email,
    updated_rate_limit_state,
)


class FakeSnapshot:
    def __init__(self, data):
        self.exists = data is not None
        self.data = data

    def to_dict(self):
        return self.data


class FakeDocument:
    def __init__(self, collection, document_id):
        self.collection = collection
        self.document_id = document_id

    def create(self, data):
        if self.document_id in self.collection.documents:
            raise ValueError("Document already exists.")
        self.collection.documents[self.document_id] = dict(data)

    def set(self, data, merge=False):
        if merge:
            existing = self.collection.documents.setdefault(self.document_id, {})
            existing.update(data)
        else:
            self.collection.documents[self.document_id] = dict(data)

    def get(self, transaction=None):
        if transaction is not None:
            return transaction.get(self)
        return FakeSnapshot(self.collection.documents.get(self.document_id))

    def update(self, data):
        self.collection.documents[self.document_id].update(data)


class FakeCollection:
    def __init__(self):
        self.documents = {}

    def document(self, document_id):
        return FakeDocument(self, document_id)


class FakeTransaction:
    def __init__(self):
        self.operations = []

    def get(self, document):
        return FakeSnapshot(document.collection.documents.get(document.document_id))

    def set(self, document, data, merge=False):
        self.operations.append(("set", document, data, merge))

    def create(self, document, data):
        self.operations.append(("create", document, data, False))

    def commit(self):
        for operation, document, data, merge in self.operations:
            if operation == "set":
                document.set(data, merge=merge)
            else:
                document.create(data)


class FakeFirestore:
    def __init__(self):
        self.collections = {}

    def collection(self, name):
        return self.collections.setdefault(name, FakeCollection())

    def transaction(self):
        return FakeTransaction()


class FakeBlob:
    def __init__(self, bucket, name):
        self.bucket = bucket
        self.name = name

    def upload_from_string(self, content, content_type, if_generation_match):
        self.bucket.objects[self.name] = (content, content_type, if_generation_match)

    def delete(self):
        self.bucket.objects.pop(self.name, None)


class FakeBucket:
    def __init__(self):
        self.objects = {}

    def blob(self, name):
        return FakeBlob(self, name)


class ContactSubmissionTests(unittest.TestCase):
    @staticmethod
    def fake_transactional(function):
        def run(transaction):
            result = function(transaction)
            transaction.commit()
            return result

        return run

    def setUp(self):
        self.client = TestClient(app)
        self.database = FakeFirestore()
        self.bucket = FakeBucket()
        self.firestore_patch = patch(
            "api.main.get_firestore_client",
            return_value=self.database,
        )
        self.bucket_patch = patch(
            "api.main.get_contact_bucket",
            return_value=self.bucket,
        )
        self.rate_limit_patch = patch(
            "api.main.reserve_email_submission",
            return_value=True,
        )
        self.email_patch = patch("api.main.send_contact_email")
        self.transaction_patch = patch(
            "api.main.firestore.transactional",
            new=self.fake_transactional,
        )
        self.firestore_patch.start()
        self.bucket_patch.start()
        self.rate_limit_patch.start()
        self.email_mock = self.email_patch.start()
        self.transaction_patch.start()

    def tearDown(self):
        self.transaction_patch.stop()
        self.email_patch.stop()
        self.rate_limit_patch.stop()
        self.bucket_patch.stop()
        self.firestore_patch.stop()

    def post_data(self):
        return {
            "name": "Jamie Tree",
            "address": "123 Oak Street, Golden, CO",
            "phone": "(303) 555-0134",
            "email": "Jamie@example.com",
            "description": "Please assess a large tree near the house.",
        }

    def test_site_content_starts_with_contact_and_combines_about_into_services(self):
        response = self.client.get("/api/site")

        self.assertEqual(response.status_code, 200)
        content = response.json()
        self.assertEqual(
            content["tabs"],
            [
                {"id": "contact", "label": "Contact"},
                {"id": "services", "label": "Services"},
                {"id": "gallery", "label": "Gallery"},
            ],
        )
        self.assertEqual(
            content["services"],
            "We focus on tree pruning, removals, and plant healthcare. "
            "Our approach is holistic because tree health depends on the health of the surrounding soil and plants. "
            "We offer a full range of services to maintain and improve the health and beauty of your trees and property. "
            "We provide full inspections to identify potential hazards and recommend the best course of action during any free estimation visit. "
            "We prefer the actions that prevent problems and promote long-term tree health before problems arise. "
            "We will be there in an emergency. "
            "We are a licensed and insured ISA Certified Arborist service promoting beauty in Golden, CO and the surrounding area.",
        )
        self.assertNotIn("about", content)

    @staticmethod
    def make_jpeg(size=(3200, 2400), quality=70):
        image = Image.effect_noise(size, 80).convert("RGB")
        output = BytesIO()
        image.save(output, format="JPEG", quality=quality)
        return output.getvalue()

    def test_valid_submission_saves_customer_resized_photo_and_email(self):
        original_photo = self.make_jpeg()
        response = self.client.post(
            "/api/contact",
            data=self.post_data(),
            files=[("photos", ("tree.jpg", original_photo, "image/jpeg"))],
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["emailSent"])
        self.assertEqual(
            response.json()["message"],
            "Thank you! We'll be in contact as soon as possible.",
        )
        customers = self.database.collection("customers").documents
        self.assertEqual(len(customers), 1)
        _, customer = next(iter(customers.items()))
        self.assertIsInstance(customer["id"], int)
        self.assertEqual(customer["email"], "jamie@example.com")
        self.assertEqual(customer["name"], "Jamie Tree")
        self.assertIn("created_at", customer)

        saved = self.database.collection("contactSubmissions").documents
        self.assertEqual(len(saved), 1)
        submission_id, submission = next(iter(saved.items()))
        self.assertEqual(submission["email"], "jamie@example.com")
        self.assertEqual(submission["name"], "Jamie Tree")
        self.assertEqual(submission["customer_id"], customer["id"])
        self.assertEqual(submission["photo_ids"], [f"{submission_id}-1"])
        self.assertEqual(submission["email_status"], "sent")
        self.assertNotIn("photos", submission)

        photos = self.database.collection("customerPhotos").documents
        self.assertEqual(len(photos), 1)
        photo = next(iter(photos.values()))
        self.assertEqual(photo["customer_id"], customer["id"])
        self.assertEqual(photo["submission_id"], submission_id)
        self.assertEqual((photo["width"], photo["height"]), (1600, 1200))
        self.assertEqual(len(self.bucket.objects), 1)
        stored_photo, content_type, _ = next(iter(self.bucket.objects.values()))
        self.assertEqual(content_type, "image/jpeg")
        self.assertLess(len(stored_photo), len(original_photo))
        self.assertNotIn("photo", response.json())
        self.email_mock.assert_called_once()
        mailed_photo = self.email_mock.call_args.args[5][0][0]
        self.assertEqual(mailed_photo, stored_photo)

    def test_customer_id_is_integer_and_insert_timestamp_is_preserved(self):
        first_response = self.client.post("/api/contact", data=self.post_data())
        self.assertEqual(first_response.status_code, 201)
        first_customer = next(
            iter(self.database.collection("customers").documents.values())
        )
        customer_id = first_customer["id"]
        created_at = first_customer["created_at"]

        updated_data = self.post_data()
        updated_data["name"] = "Jamie Tree Updated"
        self.client.post("/api/contact", data=updated_data)

        customers = self.database.collection("customers").documents
        self.assertEqual(len(customers), 1)
        updated_customer = next(iter(customers.values()))
        self.assertEqual(updated_customer["id"], customer_id)
        self.assertEqual(updated_customer["created_at"], created_at)
        self.assertEqual(updated_customer["name"], "Jamie Tree Updated")
        self.assertEqual(
            len(self.database.collection("contactSubmissions").documents),
            2,
        )

    def test_email_failure_keeps_saved_request_and_reports_warning(self):
        self.email_mock.side_effect = EmailDeliveryError("SMTP settings missing.")
        response = self.client.post("/api/contact", data=self.post_data())

        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["emailSent"])
        self.assertIn("request was saved", response.json()["message"])
        submission = next(
            iter(self.database.collection("contactSubmissions").documents.values())
        )
        self.assertEqual(submission["email_status"], "failed")

    def test_honeypot_rejects_submission_before_cloud_storage_access(self):
        data = self.post_data()
        data["website"] = "https://spam.example"
        with patch("api.main.get_firestore_client") as get_database:
            response = self.client.post("/api/contact", data=data)

        self.assertEqual(response.status_code, 400)
        get_database.assert_not_called()
        self.assertEqual(self.bucket.objects, {})

    def test_submission_rate_limit_rejects_before_photo_upload(self):
        self.rate_limit_patch.stop()
        self.rate_limit_patch = patch(
            "api.main.reserve_email_submission",
            return_value=False,
        )
        self.rate_limit_patch.start()
        jpeg = self.make_jpeg()
        response = self.client.post(
            "/api/contact",
            data=self.post_data(),
            files=[("photos", ("tree.jpg", jpeg, "image/jpeg"))],
        )

        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.bucket.objects, {})

    def test_send_contact_email_adds_contact_details_and_photo_attachment(self):
        smtp = MagicMock()
        smtp.return_value.__enter__.return_value = smtp.return_value
        attachment = (b"resized image", "image/jpeg", ".jpg", 800, 600)
        with (
            patch.dict(
                os.environ,
                {
                    "SMTP_HOST": "smtp.example.com",
                    "SMTP_PORT": "587",
                    "SMTP_USERNAME": "sender@example.com",
                    "SMTP_PASSWORD": "test-secret",
                    "SMTP_FROM": "sender@example.com",
                },
            ),
            patch("api.main.smtplib.SMTP", smtp),
        ):
            send_contact_email(
                "Jamie Tree",
                "123 Oak Street, Golden, CO",
                "(303) 555-0134",
                "jamie@example.com",
                "Please assess a large tree.",
                [attachment],
            )

        message = smtp.return_value.send_message.call_args.args[0]
        self.assertEqual(message["To"], "rob@americantreecareco.com")
        self.assertEqual(message["Reply-To"], "jamie@example.com")
        self.assertIn("123 Oak Street", message.get_body().get_content())
        self.assertEqual(len(list(message.iter_attachments())), 1)
        smtp.return_value.starttls.assert_called_once()

    def test_send_contact_email_requires_smtp_configuration(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaises(EmailDeliveryError),
        ):
            send_contact_email("Jamie", "address", "phone", "jamie@example.com", "help", [])

    def test_unsupported_image_is_rejected_before_cloud_storage_access(self):
        response = self.client.post(
            "/api/contact",
            data=self.post_data(),
            files=[("photos", ("tree.txt", b"not an image", "text/plain"))],
        )

        self.assertEqual(response.status_code, 415)
        self.assertEqual(self.bucket.objects, {})

    def test_invalid_phone_format_is_rejected_before_cloud_storage_access(self):
        data = self.post_data()
        data["phone"] = "call me maybe"
        with patch("api.main.get_firestore_client") as get_database:
            response = self.client.post("/api/contact", data=data)

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"], "Enter a valid phone number.")
        get_database.assert_not_called()
        self.assertEqual(self.bucket.objects, {})

    def test_email_rate_limit_allows_three_then_resets_after_one_hour(self):
        now = datetime.now(timezone.utc)
        state = None
        for _ in range(3):
            state = updated_rate_limit_state(state, now)
            self.assertIsNotNone(state)

        self.assertIsNone(updated_rate_limit_state(state, now))
        next_window = updated_rate_limit_state(state, now + timedelta(hours=1))
        if next_window is None:
            self.fail("A new rate-limit window should allow a submission.")
        self.assertEqual(next_window["submission_count"], 1)

if __name__ == "__main__":
    unittest.main()
