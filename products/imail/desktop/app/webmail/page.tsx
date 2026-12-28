import { WebmailExternalShortcut } from "./webmail-external-shortcut";
import { WebmailShell } from "./webmail-shell";

export default function WebmailPage() {
  return (
    <div className="relative">
      <div id="imail-fast" />
      <WebmailShell />
      <WebmailExternalShortcut />
    </div>
  );
}
