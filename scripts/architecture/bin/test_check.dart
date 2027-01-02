import 'package:analyzer/dart/analysis/utilities.dart';
import 'check.dart' as policy;

void main() {
  const names = {'ithute_office', 'ithute_imail'};
  const file = 'products/imail/frontend/lib/main.dart';
  const office = 'package:ithute_office/ithute_office.dart';
  final unit = parseString(
    content:
        """
    import 'package:flutter/widgets.dart'
        if (dart.library.io) '$office';
    export /* cross-package */ 'package:ithute_office/src/model.dart';
    import 'package:imail_mobile/core.dart';
    import 'local.dart';
    part '../../../office/frontend/lib/private.dart';
  """,
  ).unit;
  final results = policy
      .references(unit)
      .map(
        (s) => policy.allowed(file, Uri.parse(s.stringValue!), 'imail', names),
      )
      .toList();
  if (results.join(',') != 'true,false,false,false,true,false') {
    throw StateError('Unexpected directive decisions: $results');
  }
  const bridge = 'apps/imail_mobile/lib/core/contacts.dart';
  final contacts = Uri.parse('package:ithute_imail/contacts.dart');
  if (!policy.allowed(bridge, contacts, null, names) ||
      policy.allowed(
        bridge,
        Uri.parse('package:ithute_imail/src/contacts/api.dart'),
        null,
        names,
      ) ||
      policy.allowed(
        'apps/imail_mobile/lib/core/mail_api.dart',
        contacts,
        null,
        names,
      ) ||
      policy.allowed(
        'products/office/frontend/lib/main.dart',
        contacts,
        'office',
        names,
      )) {
    throw StateError('Unexpected Contacts import');
  }
  final shared = Uri.parse('package:ithute_shared/ithute_shared.dart');
  const helper = 'shared/frontend/lib/src/a.dart';
  if (policy.allowed(file, shared, 'imail', names) ||
      !policy.allowed(file, shared, 'imail', names, usesShared: true) ||
      policy.allowed(
        file,
        Uri.parse('package:ithute_shared/src/api.dart'),
        'imail',
        names,
        usesShared: true,
      ) ||
      policy.allowed(
        helper,
        Uri.parse('package:imail_mobile/core.dart'),
        null,
        names,
      ) ||
      policy.allowed(
        helper,
        Uri.parse('../../../../apps/private.dart'),
        null,
        names,
      )) {
    throw StateError('Unexpected shared dependency decision');
  }
  const drafts = 'apps/imail_mobile/lib/core/drafts.dart';
  final publicDrafts = Uri.parse('package:ithute_imail/drafts.dart');
  if (!policy.allowed(drafts, publicDrafts, null, names) ||
      policy.allowed(
        drafts,
        Uri.parse('package:ithute_imail/src/drafts/draft_bloc.dart'),
        null,
        names,
      ) ||
      policy.allowed(bridge, publicDrafts, null, names) ||
      policy.allowed(drafts, contacts, null, names)) {
    throw StateError('Drafts and contacts require separate public bridges');
  }
  const compose = 'apps/imail_mobile/lib/core/compose.dart';
  final publicCompose = Uri.parse('package:ithute_imail/compose.dart');
  if (!policy.allowed(compose, publicCompose, null, names) ||
      policy.allowed(
        compose,
        Uri.parse('package:ithute_imail/src/compose/submission.dart'),
        null,
        names,
      ) ||
      policy.allowed(bridge, publicCompose, null, names) ||
      policy.allowed(compose, publicDrafts, null, names) ||
      policy.allowed(
        'products/office/frontend/lib/main.dart',
        Uri.parse('package:web/web.dart'),
        'office',
        names,
      )) {
    throw StateError('Compose dependencies must remain local to iMail');
  }
  const editorBridge = 'apps/imail_mobile/lib/core/office.dart';
  final editor = Uri.parse('package:ithute_office/editor.dart');
  if (!policy.allowed(editorBridge, editor, null, names) ||
      policy.allowed(
        editorBridge,
        Uri.parse('package:ithute_office/src/editor/office_cloud.dart'),
        null,
        names,
      ) ||
      policy.allowed(
        'products/imail/frontend/lib/main.dart',
        editor,
        'imail',
        names,
      ) ||
      policy.allowed(
        'products/office/frontend/lib/src/editor/office_preview.dart',
        Uri.parse('package:ithute_imail/inbox.dart'),
        'office',
        names,
      )) {
    throw StateError('The iMail host must bind the public Office editor');
  }
  const business = 'apps/imail_mobile/lib/core/business.dart';
  final publicBusiness = Uri.parse('package:ithute_imail/business.dart');
  if (!policy.allowed(business, publicBusiness, null, names) ||
      policy.allowed(
        business,
        Uri.parse('package:ithute_imail/src/business/document_studio.dart'),
        null,
        names,
      ) ||
      policy.allowed(
        'apps/imail_mobile/lib/core/compose.dart',
        publicBusiness,
        null,
        names,
      )) {
    throw StateError('Business Workspace must use the public iMail library');
  }
  const auth = 'apps/imail_mobile/lib/core/auth.dart';
  final publicAuth = Uri.parse('package:ithute_imail/auth.dart');
  if (!policy.allowed(auth, publicAuth, null, names) ||
      policy.allowed(
        auth,
        Uri.parse('package:ithute_imail/src/auth/accounts_cubit.dart'),
        null,
        names,
      ) ||
      policy.allowed(
        'apps/imail_mobile/lib/core/inbox.dart',
        publicAuth,
        null,
        names,
      )) {
    throw StateError(
      'Account management must use the public iMail auth library',
    );
  }
  const inbox = 'apps/imail_mobile/lib/core/inbox.dart';
  if (!policy.allowed(
        inbox,
        Uri.parse('package:ithute_imail/inbox.dart'),
        null,
        names,
      ) ||
      policy.allowed(
        inbox,
        Uri.parse('package:ithute_imail/src/inbox/browser.dart'),
        null,
        names,
      ) ||
      policy.allowed(
        'products/office/frontend/lib/main.dart',
        Uri.parse('package:pdfrx/pdfrx.dart'),
        'office',
        names,
      )) {
    throw StateError(
      'Inbox internals and preview dependencies must stay in iMail',
    );
  }
  const main = 'apps/imail_mobile/lib/main.dart';
  if (!policy.allowed(main, Uri.parse(office), null, names) ||
      policy.allowed(
        main,
        Uri.parse('package:ithute_office/src/db.dart'),
        null,
        names,
      ) ||
      policy.allowed(
        'shared/frontend/lib/ui.dart',
        Uri.parse(office),
        null,
        names,
      ) ||
      policy.allowed(
        'apps/imail_mobile/lib/mail.dart',
        Uri.parse(office),
        null,
        names,
      )) {
    throw StateError('Composition must use public libraries in main only');
  }
}
