import { SONARI_WIKI_URL } from "@/constants";
import { useReleaseNotesContext } from "@/components/ReleaseNotesProvider";
import {
  GithubIcon,
  InstagramIcon,
  MailIcon,
  WebsiteIcon,
} from "@/components/icons";
import { getAppVersion, getReleaseTag } from "@/utils/version";

const FEEDBACK_ADDRESS = "morch@trackit.systems";

const SOCIAL_LINKS = [
  { label: "trackIT on Instagram", title: "Instagram", href: "https://www.instagram.com/trackit_systems/", Icon: InstagramIcon },
  { label: "trackIT on GitHub", title: "GitHub", href: "https://github.com/trackIT-Systems/", Icon: GithubIcon },
  { label: "trackIT Systems website", title: "Website", href: "https://trackit.systems", Icon: WebsiteIcon },
  { label: "E-mail trackIT Systems", title: "E-mail", href: "mailto:info@trackit.systems", Icon: MailIcon },
];

const TEXT_LINK = "text-link underline underline-offset-2";

/**
 * The end of every page except the annotate view, as ecohub's AppFooter: version, feedback
 * address and the trackIT links; for Sonari also what's new and the wiki.
 */
export default function AppFooter() {
  const releaseTag = getReleaseTag();
  const buildVersion = getAppVersion();
  const version = buildVersion === releaseTag ? releaseTag : `${releaseTag} (${buildVersion})`;
  const { hasReleaseNotes, openReleaseNotes } = useReleaseNotesContext();

  return (
    <footer className="shrink-0 border-t border-base-300 bg-base-100" data-testid="app-footer">
      <div className="flex flex-col gap-3 px-4 py-4 text-xs sm:flex-row sm:items-center sm:justify-between lg:px-6">
        <div className="flex flex-col gap-1">
          <p className="tabular">
            Sonari {version} © trackIT Systems
            {hasReleaseNotes && (
              <>
                {" · "}
                <button type="button" className={TEXT_LINK} onClick={openReleaseNotes}>
                  What&apos;s new
                </button>
              </>
            )}
            {" · "}
            <a href={SONARI_WIKI_URL} target="_blank" rel="noopener noreferrer" className={TEXT_LINK}>
              Documentation
            </a>
          </p>
          <p>
            Feedback:{" "}
            <a href={`mailto:${FEEDBACK_ADDRESS}`} className={TEXT_LINK}>
              {FEEDBACK_ADDRESS}
            </a>
          </p>
        </div>
        <div className="flex items-center gap-2">
          {SOCIAL_LINKS.map(({ label, title, href, Icon }) => {
            const external = !href.startsWith("mailto:");
            return (
              <a
                key={href}
                href={href}
                target={external ? "_blank" : undefined}
                rel={external ? "noopener noreferrer" : undefined}
                aria-label={label}
                title={title}
                className="inline-flex h-10 w-10 items-center justify-center rounded text-base-content hover:text-link focus-visible:text-link"
              >
                <Icon className="h-5 w-5" aria-hidden="true" />
              </a>
            );
          })}
        </div>
      </div>
    </footer>
  );
}
