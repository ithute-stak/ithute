import type { ReactNode } from "react";
import { MailBrowserNotifications } from "./mail-browser-notifications";
import { MailLinkEnhancer } from "./mail-link-enhancer";
import { MailRealtime } from "./mail-realtime";
import { MailSettingsThemeEnhancer } from "./mail-settings-theme-enhancer";
import { MailThemeBridge } from "./mail-theme-bridge";
import { WebmailAutomationRunner } from "./webmail-automation-runner";
import { WebmailMobileActions } from "./webmail-mobile-actions";
import { WebmailNextNav } from "./webmail-next-nav";
import { WebmailRouteFrame } from "./webmail-route-frame";
import { WebmailServiceWorkerRegister } from "./webmail-sw-register";
import styles from "./webmail.module.css";
import "./source-skin.css";
import "./mobile-responsive.css";
import "./mobile-responsive-polish.css";
import "./approved-webmail.css";
import "./approved-settings.css";
import "./external-workspace-fix.css";
import "./external-connect-premium.css";
import "./internal-webmail-premium.css";
import "./internal-message-content.css";
import "./mailbox-brand-unified.css";
import "./internal-webmail-live-scope.css";
import "./mail-settings-responsive.css";
import "./mail-theme-unified.css";
import "./mail-white600.css";
import "./mail-workspace-unified.css";
import "./hosted-workspace-polish.css";
import "./hosted-message-stability.css";
import "./next-generation-responsive.css";
import "./next-generation-mobile-nav.css";
import "./crystal-clear-theme.css";
import "./imail-palette.css";

export default function WebmailLayout({ children }: { children: ReactNode }) {
  return (
    <div className={`${styles.surface} sourceGmailSkin`}>
      <MailThemeBridge />
      <MailSettingsThemeEnhancer />
      <WebmailServiceWorkerRegister />
      <MailRealtime />
      <MailBrowserNotifications />
      <WebmailAutomationRunner />
      <MailLinkEnhancer />
      <WebmailRouteFrame>{children}</WebmailRouteFrame>
      <WebmailNextNav />
      <WebmailMobileActions />
    </div>
  );
}
