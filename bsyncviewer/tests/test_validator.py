import os
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from bsyncviewer.forms import LoadXMLExample, LoadXMLFile
from bsyncviewer.lib.validator.workflow import MalformedXMLError, ValidationWorkflow
from bsyncviewer.models.schema import Schema

# Use a custom version that is not an actual version to prevent overwriting saved BEDES mappings
TEST_SCHEMA_VERSION = "0.0.1"

# Not well-formed: a comment before the XML declaration (issue #226). Kept inline because the
# check-xml pre-commit hook rejects malformed .xml files in the repo.
MALFORMED_XML = b'<!-- comment -->\n<?xml version="1.0" encoding="UTF-8"?>\n<root/>\n'


class TestValidator(TestCase):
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

    def test_init_forms(self):
        # test form init
        LoadXMLFile()
        LoadXMLExample()

    # TODO: test uploading a file through the form
    # def test_file_form_valid_data(self):
    #     form_data = {
    #         'schema_version': DEFAULT_SCHEMA_VERSION,
    #         'form_type': 'file'
    #     }
    #     form = LoadXMLExample(data=form_data)
    #     print("FORM: {}".format(form))
    #     print("VALID? {}".format(form.is_valid()))
    #     self.assertTrue(form.is_valid())

    def test_file_form_no_data(self):
        form_data = {}
        form = LoadXMLFile(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors,
            {
                "schema_version": ["This field is required."],
                "file": ["This field is required."],
                "form_type": ["This field is required."],
            },
        )

    def test_example_form_no_data(self):
        form_data = {}
        form = LoadXMLExample(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors,
            {
                "schema_version": ["This field is required."],
                "file_name": ["This field is required."],
                "form_type": ["This field is required."],
            },
        )

    def test_example_form_valid_data(self):
        file_name = os.path.join(
            os.path.join(os.path.dirname(__file__), "data", "test_valid_schema.xml")
        )

        form_data = {
            "schema_version": TEST_SCHEMA_VERSION,
            "form_type": "example",
            "file_name": file_name,
        }

        client = Client()
        response = client.post("/validator", form_data)
        self.assertEqual(response.status_code, 200)

    def test_validator_workflow(self):
        filepath = os.path.join(
            os.path.join(os.path.dirname(__file__), "data", "test_valid_schema.xml")
        )
        f = open(filepath, "r")
        workflow = ValidationWorkflow(f, filepath, TEST_SCHEMA_VERSION)
        validation_results = workflow.validate_all()
        print("VAL: {}".format(validation_results))
        self.assertIn("schema", validation_results)
        self.assertIn("use_cases", validation_results)

    def test_validator_workflow_malformed_xml(self):
        with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tmp:
            tmp.write(MALFORMED_XML)
        self.addCleanup(os.unlink, tmp.name)

        workflow = ValidationWorkflow(None, tmp.name, TEST_SCHEMA_VERSION)
        with self.assertRaises(MalformedXMLError) as ctx:
            workflow.validate_all()

        self.assertEqual(ctx.exception.line, 2)
        self.assertEqual(ctx.exception.column, 1)
        self.assertIn(
            "XML or text declaration not at start of entity", ctx.exception.reason
        )
        # the parser's own position suffix is replaced by the 1-based line/column
        self.assertNotIn("column 0", ctx.exception.reason)

    def _post_upload(self, content, filename="malformed.xml"):
        """Upload a file through the web validator using a private temp dir."""
        form_data = {
            "schema_version": TEST_SCHEMA_VERSION,
            "form_type": "file",
            "file": SimpleUploadedFile(filename, content),
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(tempfile, "tempdir", tmpdir):
                response = Client().post("/validator", form_data)
            return response, os.listdir(tmpdir)

    def test_file_upload_malformed_xml_shows_message(self):
        response, leftovers = self._post_upload(MALFORMED_XML)

        self.assertEqual(response.status_code, 400)
        self.assertTemplateUsed(response, "validator.html")
        content = response.content.decode()
        self.assertIn("malformed.xml", content)
        self.assertIn("is not well-formed XML", content)
        self.assertIn("XML or text declaration not at start of entity", content)
        self.assertIn("line 2, column 1", content)
        self.assertIn("XML validator", content)
        # the uploaded file is still deleted on the error path (#228)
        self.assertEqual(leftovers, [])

    def test_file_upload_valid_xml_shows_results(self):
        filepath = os.path.join(
            os.path.dirname(__file__), "data", "test_valid_schema.xml"
        )
        with open(filepath, "rb") as f:
            response, leftovers = self._post_upload(f.read(), "test_valid_schema.xml")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "validator_results.html")
        self.assertTrue(response.context["validation_results"]["schema"]["valid"])
        self.assertEqual(leftovers, [])

    def tearDown(self):
        # clean-up files on disk
        if self.schema and self.schema.id is not None:
            self.schema.delete()
