import logging

from django.db.models.signals import post_save
from django.dispatch import receiver
from rest_framework.exceptions import ValidationError as RestFrameworkValidationError

from care.emr.models.consent import Consent
from care.emr.models.encounter import Encounter
from care.emr.models.tag_config import TagConfig
from care.emr.resources.tag.config_spec import TagResource, TagSetRequest
from care.emr.tagging.base import SingleFacilityTagManager
from care_auto_tag.settings import plugin_settings as settings

logger = logging.getLogger(__name__)


def get_missing_consent_tag_config():
    tag_config = TagConfig.objects.filter(
        external_id=settings.AUTO_TAG_MISSING_CONSENT_TAG_ID,
        resource=TagResource.encounter,
    ).first()
    if not tag_config:
        logger.error(
            "'Missing Consent' tag config (external_id=%s) not found; run migrate to create it",
            settings.AUTO_TAG_MISSING_CONSENT_TAG_ID,
        )
    return tag_config


@receiver(post_save, sender=Encounter)
def add_missing_consent_tag(sender, instance: Encounter, created: bool, **kwargs):
    if not created:
        return

    if instance.consents.exists() or not get_missing_consent_tag_config():
        return

    tag_manager = SingleFacilityTagManager()
    try:
        tag_manager.set_tags(
            TagResource.encounter,
            instance,
            [TagSetRequest(tag=settings.AUTO_TAG_MISSING_CONSENT_TAG_ID)],
            instance.created_by,
            instance.facility,
        )
    # DRF errors become 4xx responses and never reach Sentry, so log before re-raising
    except Exception as e:
        logger.exception(
            "Failed to add 'Missing Consent' tag to encounter %s", instance.external_id
        )
        if isinstance(e, ValueError):
            raise RestFrameworkValidationError(str(e)) from e
        raise
    logger.info("Added 'Missing Consent' tag to encounter %s", instance.external_id)


@receiver(post_save, sender=Consent)
def remove_missing_consent_tag(sender, instance: Consent, created: bool, **kwargs):
    if not created:
        return

    tag_config = get_missing_consent_tag_config()
    if not tag_config:
        return

    encounter = instance.encounter
    if tag_config.id not in encounter.tags:
        return

    tag_manager = SingleFacilityTagManager()
    try:
        tag_manager.unset_tags(
            TagResource.encounter,
            encounter,
            [TagSetRequest(tag=settings.AUTO_TAG_MISSING_CONSENT_TAG_ID)],
            encounter.created_by,
        )
    except Exception as e:
        logger.exception(
            "Failed to remove 'Missing Consent' tag from encounter %s",
            encounter.external_id,
        )
        if isinstance(e, ValueError):
            raise RestFrameworkValidationError(str(e)) from e
        raise
    logger.info("Removed 'Missing Consent' tag from encounter %s", encounter.external_id)
