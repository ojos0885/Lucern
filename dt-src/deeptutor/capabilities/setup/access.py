"""Authorise diagnostic reads for the current account."""

from deeptutor.core.identities import is_partner_user_id
from deeptutor.multi_user.context import get_current_user
from deeptutor.services.config.settings_spec import Scope


def can_inspect(scope: Scope) -> bool:
    """Use the same administrator boundary as the deployment settings UI."""
    try:
        caller = get_current_user()
        return not is_partner_user_id(caller.id) and (scope == "personal" or caller.is_admin)
    except Exception:
        return False
