from app.services.mail_drafts import identity

DraftVersion = identity.DraftVersion
require_uidplus = identity.require_uidplus
verify_replacement_target = identity.verify_replacement_target
verify_active_draft = identity.verify_active_draft
retire_replaced_draft = identity.retire_replaced_draft
retire_verified_draft = identity.retire_verified_draft
