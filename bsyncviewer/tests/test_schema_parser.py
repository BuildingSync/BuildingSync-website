import os

import xmlschema
from django.test import SimpleTestCase

from bsyncviewer.lib.schema_parser import BuildingSyncSchemaProcessor


class TestSchemaParser(SimpleTestCase):
    def setUp(self):
        xsd = os.path.join(
            os.path.dirname(__file__), "data", "test_ref_complex_type.xsd"
        )
        processor = BuildingSyncSchemaProcessor(xmlschema.XMLSchema(xsd))
        self.rows = processor.walk_root_element()

    def _children(self, parent_path):
        return [r["name"] for r in self.rows if r["parent_path"] == parent_path]

    def _paths(self):
        return {r["path"] for r in self.rows}

    def test_ref_to_global_element_with_named_complex_type(self):
        # <xs:element ref="auc:FanBased"/> -> <xs:element name="FanBased" type="auc:FanBasedType"/>
        self.assertEqual(
            self._children("BuildingSync.FanBased"),
            ["FanBasedDistributionType", "AirSideEconomizer"],
        )
        self.assertEqual(
            self._children("BuildingSync.FanBased.FanBasedDistributionType"),
            ["AirDistribution", "FanCoil"],
        )
        self.assertEqual(
            self._children("BuildingSync.FanBased.AirSideEconomizer"),
            ["Dry bulb temperature", "None"],
        )

    def test_ref_matches_local_named_element_with_same_type(self):
        # the ref'd element and a local name+type element of the same type expand identically
        ref_paths = {
            p[len("BuildingSync.FanBased") :]
            for p in self._paths()
            if p.startswith("BuildingSync.FanBased.")
        }
        local_paths = {
            p[len("BuildingSync.LocalFanBased") :]
            for p in self._paths()
            if p.startswith("BuildingSync.LocalFanBased.")
        }
        self.assertGreater(len(ref_paths), 0)
        self.assertEqual(ref_paths, local_paths)

    def test_tree_levels_and_indexes(self):
        # enumeration rows reuse their parent's path, so leave them out of the lookup
        by_path = {r["path"]: r for r in self.rows if r["type"] != "Enumeration"}
        self.assertEqual(by_path["BuildingSync.FanBased"]["$$treeLevel"], 0)
        self.assertEqual(
            by_path["BuildingSync.FanBased.AirSideEconomizer"]["$$treeLevel"], 1
        )
        indexes = [r["index"] for r in self.rows]
        self.assertEqual(indexes, list(range(1, len(self.rows) + 1)))


class TestSchemaParserElementOrder(SimpleTestCase):
    """Children are walked in schema document order (issue #217)"""

    def setUp(self):
        xsd = os.path.join(os.path.dirname(__file__), "data", "test_element_order.xsd")
        processor = BuildingSyncSchemaProcessor(xmlschema.XMLSchema(xsd))
        self.rows = processor.walk_root_element()

    def _children(self, parent_path):
        return [
            r["name"]
            for r in self.rows
            if r["parent_path"] == parent_path and r["type"] != "Enumeration"
        ]

    def test_root_sequence_keeps_named_ref_and_choice_order(self):
        # walking by kind (named elements, then nested groups, then refs) would give
        # Alpha, LocalComplex, Typed, AllGroup, Omega, ChoiceNamed, ChoiceSeqNamed, ChoiceRef, Beta, Delta
        self.assertEqual(
            self._children("BuildingSync"),
            [
                "Alpha",
                "Beta",
                "LocalComplex",
                "Delta",
                "Typed",
                "ChoiceRef",
                "ChoiceSeqNamed",
                "ChoiceNamed",
                "AllGroup",
                "Omega",
            ],
        )

    def test_locally_declared_complex_type(self):
        self.assertEqual(
            self._children("BuildingSync.LocalComplex"),
            ["LocalFirst", "Shared", "LocalLast"],
        )

    def test_ref_to_element_with_inline_complex_type(self):
        self.assertEqual(self._children("BuildingSync.Beta"), ["Shared", "BetaNamed"])

    def test_named_complex_type_via_ref_and_via_type(self):
        expected = ["Shared", "DeltaNamed", "Other"]
        self.assertEqual(self._children("BuildingSync.Delta"), expected)
        self.assertEqual(self._children("BuildingSync.Typed"), expected)

    def test_all_group_keeps_document_order(self):
        self.assertEqual(self._children("BuildingSync.AllGroup"), ["Other", "AllNamed"])

    def test_rows_are_depth_first(self):
        # every row comes after its parent, and indexes stay contiguous
        seen = {"BuildingSync"}
        for r in self.rows:
            self.assertIn(r["parent_path"], seen, r["path"])
            seen.add(r["path"])
        indexes = [r["index"] for r in self.rows]
        self.assertEqual(indexes, list(range(1, len(self.rows) + 1)))


class TestSchemaParserRefDescriptions(SimpleTestCase):
    """A ref without its own annotation shows the referenced global element's documentation"""

    def setUp(self):
        xsd = os.path.join(
            os.path.dirname(__file__), "data", "test_ref_descriptions.xsd"
        )
        processor = BuildingSyncSchemaProcessor(xmlschema.XMLSchema(xsd))
        self.descriptions = {
            r["path"]: r["description"]
            for r in processor.walk_root_element()
            if r["type"] != "Enumeration"
        }

    def test_ref_uses_referenced_element_documentation(self):
        self.assertEqual(
            self.descriptions["BuildingSync.Story"],
            "The story of the given floor area type.",
        )
        # the same global element reached through a nested ref
        self.assertEqual(
            self.descriptions["BuildingSync.FloorAreas.Story"],
            "The story of the given floor area type.",
        )

    def test_ref_annotation_overrides_referenced_documentation(self):
        self.assertEqual(
            self.descriptions["BuildingSync.FloorAreas"],
            "Local documentation on the ref.",
        )

    def test_ref_to_undocumented_element_stays_empty(self):
        self.assertEqual(self.descriptions["BuildingSync.Undocumented"], "")


class TestSchemaParserRefToGlobalElement(SimpleTestCase):
    """A ref points to the global element, even when a local element has the same name"""

    def test_ref_ignores_local_element_with_same_name(self):
        xsd = os.path.join(
            os.path.dirname(__file__), "data", "test_ref_global_element.xsd"
        )
        rows = BuildingSyncSchemaProcessor(xmlschema.XMLSchema(xsd)).walk_root_element()
        self.assertEqual(
            [(r["path"], r["description"]) for r in rows],
            [
                ("BuildingSync.Controls", "Local controls."),
                ("BuildingSync.Controls.LocalControl", ""),
                ("BuildingSync.Controls.Controls", "Global controls."),
                ("BuildingSync.Controls.Controls.GlobalControl", ""),
            ],
        )
