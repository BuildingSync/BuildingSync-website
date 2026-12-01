import pathlib
import warnings

import xmlschema
from django.test import SimpleTestCase

LIB_DIR = pathlib.Path(__file__).resolve().parent.parent / "lib"
EXAMPLES_DIR = LIB_DIR / "validator" / "examples"
SCHEMAS_DIR = LIB_DIR / "buildingsync_schemas"
GBXML_NAMESPACE = "http://www.gbxml.org/schema"

# The validator page offers these three examples for every schema version. The use case
# result depends on the public use cases in the database, so only the schema part is checked.
EXPECTED_SCHEMA_VALIDITY = {
    "Example – A Valid Schema.xml": True,
    "Example – Valid Schema Invalid UseCase.xml": True,
    "Example – Invalid Schema.xml": False,
}


class TestValidatorExamples(SimpleTestCase):
    """Each version's standard examples pass or fail schema validation as their names say"""

    def test_examples_match_their_names(self):
        versions = sorted(d.name[len("schema") :] for d in EXAMPLES_DIR.glob("schema*"))
        self.assertGreater(len(versions), 0)
        for version in versions:
            with self.subTest(version=version):
                schema = self._load_schema(version)
                for name, expected in EXPECTED_SCHEMA_VALIDITY.items():
                    path = EXAMPLES_DIR / ("schema" + version) / name
                    with self.subTest(version=version, example=name):
                        self.assertTrue(path.exists(), "missing example")
                        errors = list(schema.iter_errors(str(path)))
                        if expected and errors and self._gbxml_missing(schema):
                            self.skipTest(
                                "gbXML import unavailable (network); can't validate %s"
                                % name
                            )
                        if expected:
                            self.assertEqual(
                                [], ["%s: %s" % (e.path, e.reason) for e in errors[:5]]
                            )
                        else:
                            self.assertNotEqual([], errors)

    @staticmethod
    def _load_schema(version):
        xsd = SCHEMAS_DIR / ("BuildingSync_v%s.xsd" % version)
        with warnings.catch_warnings():
            # a failed gbXML import is reported as a warning in lax mode, like the validator
            warnings.simplefilter("ignore")
            return xmlschema.XMLSchema(str(xsd), validation="lax")

    @staticmethod
    def _gbxml_missing(schema):
        imported = schema.imports.get(GBXML_NAMESPACE, "not imported")
        return imported is None
