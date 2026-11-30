from django.conf import settings
from django.db import models

# The BEDES online dictionary that the mapping CSVs point to
# (https://bedes.lbl.gov/node/<content_uuid>) was retired when the BEDES pages moved to
# bies.lbl.gov; those URLs now redirect to a "Page not found" page. BEDES terms are now
# looked up in the BEDES Manager, which has no per-term URL (and its term search requires
# a login), so the viewer links to the BEDES Manager. The stored ``url`` values are kept
# as-is because the ``bedes`` command uses them to match terms in the BEDES source files.
#
# Links are built at render time from BEDES_TERM_URL_TEMPLATE, so they can be changed
# without reloading the BEDES mappings. If BEDES publishes per-term pages again, set it in
# settings with a ``{uuid}`` placeholder for the term's Content-UUID.
DEFAULT_BEDES_TERM_URL_TEMPLATE = "https://bedes-manager.lbl.gov"


def bedes_link(content_uuid):
    """Return the public BEDES link for a term or list option Content-UUID."""
    template = getattr(
        settings, "BEDES_TERM_URL_TEMPLATE", DEFAULT_BEDES_TERM_URL_TEMPLATE
    )
    return template.format(uuid=content_uuid)


# Bedes Term


class BedesTerm(models.Model):
    content_uuid = models.CharField(max_length=200, unique=True)
    term = models.CharField(max_length=200)
    category = models.CharField(max_length=200)
    url = models.CharField(max_length=400)
    definition = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.term

    @property
    def link(self):
        return bedes_link(self.content_uuid)


# Bedes Term Mapping to Attribute
class BedesMapping(models.Model):
    attribute = models.ForeignKey("Attribute", on_delete=models.CASCADE, db_index=True)
    bedesTerm = models.ForeignKey("BedesTerm", on_delete=models.CASCADE, db_index=True)
    match_type = models.CharField(max_length=255, null=True)


# Bedes Enumeration
class BedesEnumeration(models.Model):
    content_uuid = models.CharField(max_length=200, unique=True)
    term = models.CharField(max_length=200)
    url = models.CharField(max_length=400)
    definition = models.TextField(blank=True, null=True)
    related_term_uuid = models.CharField(max_length=100, unique=False)

    @property
    def link(self):
        return bedes_link(self.content_uuid)


# Bedes Enumeration Mapping to Attribute Enumeration
class BedesEnumerationMapping(models.Model):
    enumeration = models.ForeignKey(
        "Enumeration", on_delete=models.CASCADE, db_index=True
    )
    bedesEnumeration = models.ForeignKey(
        "BedesEnumeration", on_delete=models.CASCADE, db_index=True
    )
