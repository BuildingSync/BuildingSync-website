import io
import os
import tempfile
import zipfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from bsyncviewer.models.schema import Schema

# Use a custom version that is not an actual version to prevent overwriting saved BEDES mappings
TEST_SCHEMA_VERSION = "0.0.1"

# Not well-formed: a comment before the XML declaration (issue #226). Kept inline because the
# check-xml pre-commit hook rejects malformed .xml files in the repo.
MALFORMED_XML = b'<!-- comment -->\n<?xml version="1.0" encoding="UTF-8"?>\n<root/>\n'


class TestApi(APITestCase):
    def setUp(self):
        self.schema = Schema.objects.filter(version=TEST_SCHEMA_VERSION).first()
        if not self.schema:
            # add schema file - make sure to create a copy since the version will be deleted if
            # the schema is deleted
            sf = os.path.join(os.path.dirname(__file__), "data", "test_schema.xsd")
            file = open(sf, "rb")
            simple_uploaded_file = SimpleUploadedFile(file.name, file.read())

            self.schema = Schema(
                name="Version {}".format(TEST_SCHEMA_VERSION),
                version=TEST_SCHEMA_VERSION,
                schema_file=simple_uploaded_file,
            )
            self.schema.save()  # Calling save also processes the schema and generates the template

        print("SETUP COMPLETE")

    def test_validator_api(self):
        print("START OF TEST_VALIDATOR_API")

        head, tail = os.path.split(os.path.dirname(__file__))
        filepath = os.path.join(
            os.path.join(os.path.dirname(__file__), "data", "test_valid_schema.xml")
        )
        f = open(filepath, "rb")
        simple_uploaded_file = SimpleUploadedFile(f.name, f.read())

        data = {"schema_version": TEST_SCHEMA_VERSION, "file": simple_uploaded_file}

        url = reverse("validate_api")
        print("URL: {}".format(url))
        response = self.client.post(url, data, format="multipart")

        print("RESPONSE STATUS CODE: {}".format(response.status_code))
        print("RESPONSE CONTENT: {}".format(response.data))
        # assert that the call worked
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # assert that the schema validates
        valid_schema = response.data["validation_results"]["schema"]["valid"]
        print("VALID SCHEMA? {}".format(valid_schema))
        self.assertTrue(valid_schema)

    def test_validator_zip_api(self):
        print("START OF TEST_VALIDATOR_ZIP_API")

        head, tail = os.path.split(os.path.dirname(__file__))
        filepath = os.path.join(
            os.path.join(os.path.dirname(__file__), "data", "example_files.zip")
        )
        f = open(filepath, "rb")
        simple_uploaded_file = SimpleUploadedFile(f.name, f.read())

        data = {"schema_version": TEST_SCHEMA_VERSION, "file": simple_uploaded_file}

        url = reverse("validate_api")
        print("URL: {}".format(url))
        response = self.client.post(url, data, format="multipart")

        print("RESPONSE STATUS CODE: {}".format(response.status_code))
        print("RESPONSE CONTENT: {}".format(response.data))
        # assert that the call worked
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # assert that the schema validates
        valid_schema = response.data["all_files_valid"]
        print("VALID SCHEMA? {}".format(valid_schema))
        self.assertTrue(valid_schema)

    def test_validator_api_malformed_xml(self):
        upload = SimpleUploadedFile("malformed.xml", MALFORMED_XML)
        data = {"schema_version": TEST_SCHEMA_VERSION, "file": upload}

        response = self.client.post(reverse("validate_api"), data, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(response.data["success"])
        self.assertEqual(response.data["error_type"], "malformed_xml")
        self.assertIn("not well-formed XML", response.data["error"])
        self.assertIn("XML validator", response.data["error"])
        self.assertEqual(response.data["line"], 2)
        self.assertEqual(response.data["column"], 1)
        self.assertNotIn("validation_results", response.data)

    def test_validator_zip_api_with_malformed_member(self):
        valid_path = os.path.join(
            os.path.dirname(__file__), "data", "test_valid_schema.xml"
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            zf.write(valid_path, "valid.xml")
            zf.writestr("malformed.xml", MALFORMED_XML)
        upload = SimpleUploadedFile("files.zip", buffer.getvalue())
        data = {"schema_version": TEST_SCHEMA_VERSION, "file": upload}

        response = self.client.post(reverse("validate_api"), data, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["success"])
        self.assertFalse(response.data["all_files_valid"])
        results = {r["file"]: r["results"] for r in response.data["validation_results"]}
        self.assertTrue(results["valid.xml"]["schema"]["valid"])
        malformed = results["malformed.xml"]["schema"]
        self.assertFalse(malformed["valid"])
        self.assertFalse(malformed["well_formed"])
        self.assertEqual(len(malformed["errors"]), 1)
        self.assertIn("not well-formed XML", malformed["errors"][0]["message"])
        self.assertNotIn("use_cases", results["malformed.xml"])

    def _post_and_list_leftovers(self, filename, workflow_error=False, content=None):
        """Post a file to the validator API using a private temp dir; return leftover entries."""
        if content is None:
            filepath = os.path.join(os.path.dirname(__file__), "data", filename)
            with open(filepath, "rb") as f:
                content = f.read()
        upload = SimpleUploadedFile(filename, content)
        data = {"schema_version": TEST_SCHEMA_VERSION, "file": upload}

        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(tempfile, "tempdir", tmpdir):
                if workflow_error:
                    with mock.patch(
                        "bsyncviewer.views.ValidationWorkflow.validate_all",
                        side_effect=RuntimeError("boom"),
                    ):
                        response = self.client.post(
                            reverse("validate_api"), data, format="multipart"
                        )
                else:
                    response = self.client.post(
                        reverse("validate_api"), data, format="multipart"
                    )
            return response, os.listdir(tmpdir)

    def test_uploaded_xml_is_not_retained(self):
        response, leftovers = self._post_and_list_leftovers("test_valid_schema.xml")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(leftovers, [])

    def test_uploaded_zip_is_not_retained(self):
        response, leftovers = self._post_and_list_leftovers("example_files.zip")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(leftovers, [])

    def test_uploaded_xml_is_not_retained_on_error(self):
        response, leftovers = self._post_and_list_leftovers(
            "test_valid_schema.xml", workflow_error=True
        )
        self.assertFalse(response.data["success"])
        self.assertEqual(leftovers, [])

    def test_uploaded_malformed_xml_is_not_retained(self):
        response, leftovers = self._post_and_list_leftovers(
            "malformed.xml", content=MALFORMED_XML
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(leftovers, [])

    def tearDown(self):
        # clean-up files on disk
        print("IN TEAR DOWN NOW")
        if self.schema and self.schema.id is not None:
            self.schema.delete()
