import os

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings

from bsyncviewer.models.attribute import Attribute
from bsyncviewer.models.attribute_enumeration_class import AttributeEnumerationClass
from bsyncviewer.models.bedes_models import (
    DEFAULT_BEDES_TERM_URL_TEMPLATE,
    BedesEnumeration,
    BedesEnumerationMapping,
    BedesMapping,
    BedesTerm,
    bedes_link,
)
from bsyncviewer.models.enumeration import Enumeration
from bsyncviewer.models.schema import Schema

# Use a custom version that is not an actual version to prevent overwriting saved BEDES mappings
TEST_SCHEMA_VERSION = "0.0.3"
MAPPED_PATH = "BuildingSync.FanBased.AirSideEconomizer"
TERM_UUID = "ad6bed68-892c-4078-870e-958b41953f8d"
ENUM_UUID = "98764541-f123-40da-8289-383383e0e14c"
# Retired BEDES online dictionary URL, as stored in the mapping CSVs and production data
RETIRED_URL = "https://bedes.lbl.gov/node/{}"


class BedesLinkTests(SimpleTestCase):
    def test_default_link_is_bedes_manager(self):
        self.assertEqual(
            DEFAULT_BEDES_TERM_URL_TEMPLATE, "https://bedes-manager.lbl.gov"
        )
        self.assertEqual(bedes_link(TERM_UUID), "https://bedes-manager.lbl.gov")

    @override_settings(BEDES_TERM_URL_TEMPLATE="https://example.org/term/{uuid}")
    def test_link_template_can_use_uuid(self):
        self.assertEqual(
            bedes_link(TERM_UUID), "https://example.org/term/{}".format(TERM_UUID)
        )

    def test_model_link_ignores_stored_url(self):
        term = BedesTerm(content_uuid=TERM_UUID, url=RETIRED_URL.format(TERM_UUID))
        enum = BedesEnumeration(
            content_uuid=ENUM_UUID, url=RETIRED_URL.format(ENUM_UUID)
        )
        self.assertEqual(term.link, "https://bedes-manager.lbl.gov")
        self.assertEqual(enum.link, "https://bedes-manager.lbl.gov")


class BedesLinkViewTests(TestCase):
    def setUp(self):
        sf = os.path.join(
            os.path.dirname(__file__), "data", "test_ref_complex_type.xsd"
        )
        with open(sf, "rb") as file:
            uploaded = SimpleUploadedFile(file.name, file.read())
        self.schema = Schema(
            name="Version {}".format(TEST_SCHEMA_VERSION),
            version=TEST_SCHEMA_VERSION,
            schema_file=uploaded,
        )
        self.schema.save()  # Calling save also processes the schema

        # rows as loaded from the existing CSVs, with the retired bedes.lbl.gov URLs
        term = BedesTerm.objects.create(
            content_uuid=TERM_UUID,
            term="Economizer",
            category="Premises",
            url=RETIRED_URL.format(TERM_UUID),
        )
        self.attribute = Attribute.objects.get(schema=self.schema, path=MAPPED_PATH)
        BedesMapping.objects.create(
            attribute=self.attribute, bedesTerm=term, match_type="Term"
        )

        enumeration = Enumeration.objects.filter(
            schema=self.schema, name="Dry bulb temperature"
        ).first()
        bedes_enum = BedesEnumeration.objects.create(
            content_uuid=ENUM_UUID,
            term="Dry Bulb",
            url=RETIRED_URL.format(ENUM_UUID),
            related_term_uuid=TERM_UUID,
        )
        BedesEnumerationMapping.objects.create(
            enumeration=enumeration, bedesEnumeration=bedes_enum
        )
        self.enum_attribute_id = (
            AttributeEnumerationClass.objects.filter(
                enumeration_class=enumeration.enumeration_class
            )
            .first()
            .attribute_id
        )

    def tearDown(self):
        if self.schema and self.schema.id is not None:
            self.schema.delete()

    def _get(self, element_id):
        response = Client().get("/ajax/enum/", {"element_id": element_id})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_term_link_is_built_at_render_time(self):
        data = self._get(self.attribute.id)
        self.assertEqual(len(data["bedes_terms"]), 1)
        term = data["bedes_terms"][0]
        self.assertEqual(term["content_uuid"], TERM_UUID)
        self.assertEqual(term["link"], "https://bedes-manager.lbl.gov")

    def test_enumeration_link_is_built_at_render_time(self):
        data = self._get(self.enum_attribute_id)
        mapped = [e for e in data["enums"] if e["bedes_term"]]
        self.assertEqual(len(mapped), 1)
        self.assertEqual(mapped[0]["bedes_term"]["content_uuid"], ENUM_UUID)
        self.assertEqual(
            mapped[0]["bedes_term"]["link"], "https://bedes-manager.lbl.gov"
        )

    @override_settings(BEDES_TERM_URL_TEMPLATE="https://example.org/term/{uuid}")
    def test_links_follow_template_setting(self):
        term = self._get(self.attribute.id)["bedes_terms"][0]
        self.assertEqual(term["link"], "https://example.org/term/{}".format(TERM_UUID))
