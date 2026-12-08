"""Setting a password through a link e-mailed to the account's address (security #8): an admin creates an account
without a password and its owner sets the first one (never a password sent by hand), and anyone who forgot theirs
asks for a link on the login page.

The link is `/set-password/<uid>/<token>` on the host it was asked from, so it opens on the brand the student uses
(an admin creates the beta accounts in the admin opened on the teacher's address). The token is Django's
`default_token_generator`: it expires after `PASSWORD_RESET_TIMEOUT` (3 days) and stops working once the password
changes or the account logs in, so a link works once. The e-mail carries the brand's name; an invitation is in
Portuguese (the beta's students are Brazilian), a forgotten password's e-mail in the language of the page that
asked.
"""
from email.utils import formataddr

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils import translation
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.translation import gettext as _

from accounts.models import User
from audit.events import record
from audit.models import Kind
from brands import hosts

INVITATION_LANGUAGE = "pt-br"


def link(request, user: User) -> str:
    """The page that sets the user's password, on the request's host."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return request.build_absolute_uri(f"/set-password/{uid}/{default_token_generator.make_token(user)}")


def user_for(uid: str, token: str) -> User | None:
    """The active account a link is for, if the link still works."""
    try:
        user = User.objects.get(pk=int(force_str(urlsafe_base64_decode(uid))), is_active=True)
    except (ValueError, TypeError, OverflowError, User.DoesNotExist):
        return None
    return user if default_token_generator.check_token(user, token) else None


def send(request, user: User, *, invitation: bool) -> None:
    """E-mail the link to the user's address. `invitation`: a new account's first password, in Portuguese; else a
    forgotten password, in the request's language. Recorded as a security event (without the link)."""
    brand = hosts.current(request)
    name = brand.name if brand else "stdy"  # the platform's name until the product is named (brands/api.py)
    days = settings.PASSWORD_RESET_TIMEOUT // 86400
    with translation.override(INVITATION_LANGUAGE if invitation else translation.get_language()):
        if invitation:
            subject = _("%(brand)s: set your password") % {"brand": name}
            opening = _("An account was created for you at %(brand)s, with the username %(username)s. To start, "
                        "set your password at this link:") % {"brand": name, "username": user.username}
            closing = _("The link works once, for %(days)s days; after that, ask for a new one with \"Forgot your "
                        "password?\" on the login page.") % {"days": days}
        else:
            subject = _("%(brand)s: a new password") % {"brand": name}
            opening = _("To set a new password for %(username)s at %(brand)s, open this link:") % {
                "brand": name, "username": user.username}
            closing = _("The link works once, for %(days)s days. If you didn't ask for it, ignore this e-mail: "
                        "your account stays as it is.") % {"days": days}
    send_mail(subject, f"{opening}\n\n{link(request, user)}\n\n{closing}\n",
              formataddr((name, settings.DEFAULT_FROM_EMAIL)), [user.email])
    # who did it: the admin who sent it, or (a forgotten password) the account's owner
    sender = request.user if request.user.is_authenticated else user
    record(Kind.PASSWORD_LINK_SENT, request, user=sender, account=user.username, invitation=invitation,
           host=request.get_host())
