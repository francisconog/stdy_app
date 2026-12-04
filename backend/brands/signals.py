"""A teacher added to a brand brings their unbranded decks along (when it's their only brand)."""
from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from brands.models import Brand


@receiver(m2m_changed, sender=Brand.owners.through)
def owners_added(sender, instance, action, reverse, pk_set, **kwargs):
    if action != "post_add" or not pk_set:
        return
    from content.models import ExamEdition  # content depends on brands, not the other way round

    if reverse:  # user.brands.add(brand)
        pairs = [(brand, instance.pk) for brand in Brand.objects.filter(pk__in=pk_set)]
    else:  # brand.owners.add(user)
        pairs = [(instance, pk) for pk in pk_set]
    for brand, user_id in pairs:
        if Brand.only_one_of(user_id) == brand:
            ExamEdition.objects.filter(owner_id=user_id, brand__isnull=True).update(brand=brand)
