import { useEffect, useMemo, useState } from "react";
import api, { ApiError } from "../services/api";
import type { ContentSummary } from "../services/types";
import { cleanTitle } from "../services/utils";
import { Card, CardContent } from "../components/ui/card";
import { Button } from "../components/ui/button";
import AddressWarning from "../components/AddressWarning";
import CopyButton from "../components/CopyButton";
import ErrorPage from "./ErrorPage";
import Provenance, { type Capture } from "../components/Provenance";
import LongList from "../components/LongList";
import ReportPage, { PageHidden, type Reported } from "../components/ReportPage";
import RelatedSites from "../components/RelatedSites";
import SaveToCase from "../components/SaveToCase";

/**
 * /scrap-detail/<session_id>/<encoded_final_url>
 */
function parsePath() {
  const path = window.location.pathname.replace(/^\//, '')
  const parts = path.split('/')

  // Expected: ['scrap-detail', sessionId, encodedUrl]
  if (parts.length < 3) {
    return { sessionId: null, finalUrl: null }
  }

  try {
    const sessionId = parts[1]
    const finalUrl = decodeURIComponent(parts.slice(2).join('/'))
    return { sessionId, finalUrl }
  } catch {
    return { sessionId: null, finalUrl: null }
  }
}

type Link = { url: string; url_text: string | null; in_menu: boolean };
type Email = { email: string; email_type: "regular" | "maybe" };

/** GET /scrap/my-scraps/<id>/<url> */
type SavedPage = {
  session_data: {
    id: number;
    final_url: string;
    content_summary: ContentSummary | null;
    // Only pages saved while the Gemini analysis was in use have one
    gemini_analysis: { summary?: string } | null;
  };
  images: { alt_text: string | null; image_url: string }[];
  urls: Link[];
  emails: Email[];
  crypto_addresses: { id: number; address: string; crypto_type: string }[];
  capture: Capture | null;
};

function ArtifactRow({ label, value, copyLabel }: { label?: string; value: string; copyLabel?: string }) {
  return (
    <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 border rounded-md p-3 text-sm">
      <div className="break-all">
        {label && <span className="font-medium">{label}: </span>}
        {value}
      </div>
      <CopyButton value={value} label={copyLabel} />
    </div>
  );
}

function LinkList({ links }: { links: Link[] }) {
  if (links.length === 0) return <p className="text-sm italic text-muted-foreground">No links only on this page.</p>
  return (
    <LongList items={links}>
      {shown => shown.map((u, i) => <ArtifactRow key={i} label={cleanTitle(u.url_text) || "URL"} value={u.url} copyLabel="Copy address" />)}
    </LongList>
  )
}

function Empty({ label }: { label: string }) {
  return (
    <p className="text-sm italic text-muted-foreground">
      No {label} detected.
    </p>
  );
}

export default function ScrappedData() {
  const { sessionId, finalUrl } = useMemo(() => parsePath(), []);

  const [data, setData] = useState<SavedPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<unknown>(null);
  const [hidden, setHidden] = useState<Reported | null>(null);

  /* ---------------- Fetch ---------------- */

  useEffect(() => {
    if (!sessionId || !finalUrl) return;

    api
      .get(`/api/scrap/my-scraps/${sessionId}/${encodeURIComponent(finalUrl)}`)
      .then(res => setData(res.data))
      .catch(setFailure)
      .finally(() => setLoading(false));
  }, [sessionId, finalUrl]);

  /* ---------------- States ---------------- */

  if (!sessionId || !finalUrl) return <ErrorPage error={400} />;
  if (hidden) return <PageHidden how={hidden} />;
  if (failure instanceof ApiError && failure.status === 404) return <ErrorPage error={404} text="It does not exist, or it was removed." />;
  if (failure) return <ErrorPage error={failure} />;
  if (loading || !data) return <div className="p-6 text-muted-foreground">Loading session…</div>;

  const { session_data: session, images, urls, crypto_addresses: crypto, capture } = data;
  const summary = session.content_summary ?? {};
  const analysis = session.gemini_analysis;
  const menuLinks = urls.filter(u => u.in_menu);
  const guessed = data.emails.filter(e => e.email_type === "maybe");
  const emails = data.emails.filter(e => e.email_type !== "maybe");

  /* ---------------- Render ---------------- */

  return (
    <div className="space-y-6 sm:p-6 max-w-6xl mx-auto">

      {/* Header */}
      <div>
        <h1 className="text-2xl font-semibold">Scraping Session</h1>
        <p className="text-sm text-muted-foreground">
          Session ID: {session.id}
        </p>
      </div>

      {/* Summary */}
      <Card>
        <CardContent className="p-5 space-y-2 text-sm">
          <h2 className="text-lg font-semibold">Content Summary</h2>
          <p><strong>Title:</strong> {cleanTitle(summary.title) || "No title"}</p>
          <p className="break-all"><strong>Final URL:</strong> {session.final_url}</p>
          <p><strong>Total URLs:</strong> {summary.total_urls ?? 0}</p>
          <p><strong>Total Images:</strong> {summary.total_images ?? 0}</p>
          <p><strong>Crypto Addresses:</strong> {summary.total_crypto_addresses ?? 0}</p>
        </CardContent>
      </Card>

      <div className="flex flex-wrap items-center gap-3">
        <a className="inline-block text-sm underline" href={`/investigator?ask=${encodeURIComponent(`About page ${sessionId}: `)}`}>Ask the investigator about this page</a>
        <SaveToCase item={{ session_id: session.id }} />
        <ReportPage id={session.id} url={session.final_url} onHidden={how => { setHidden(how); setData(null) }} />
      </div>
      <RelatedSites sessionId={sessionId} finalUrl={finalUrl} captured={capture !== null} />
      <Provenance capture={capture} />

      {/* Only old pages have one */}
      {analysis?.summary && (
        <Card>
          <CardContent className="p-5 space-y-3">
            <h2 className="text-lg font-semibold">Old summary by a language model</h2>
            <p className="text-sm text-muted-foreground">A lead, not a finding. It was not checked.</p>
            <p className="text-sm">{analysis.summary}</p>
          </CardContent>
        </Card>
      )}

      {/* Crypto */}
      <Card>
        <CardContent className="p-5 space-y-3">
          <h2 className="text-lg font-semibold">Crypto Addresses</h2>
          {crypto.length === 0 ? (
            <Empty label="crypto addresses" />
          ) : (
            <LongList items={crypto}>
              {shown => shown.map(c => <ArtifactRow key={c.id} label={c.crypto_type} value={c.address} />)}
            </LongList>
          )}
        </CardContent>
      </Card>

      {/* Emails */}
      <Card>
        <CardContent className="p-5 space-y-3">
          <h2 className="text-lg font-semibold">E-mail addresses</h2>
          {emails.length === 0 ? (
            <Empty label="e-mail addresses" />
          ) : (
            <LongList items={emails}>
              {shown => shown.map((e, i) => <ArtifactRow key={i} value={e.email} />)}
            </LongList>
          )}
          {guessed.length > 0 && (
            <>
              <h3 className="font-medium pt-2">Possible addresses, rebuilt from disguised text. Check them on the page.</h3>
              <LongList items={guessed}>
                {shown => shown.map((e, i) => <ArtifactRow key={i} value={e.email} />)}
              </LongList>
            </>
          )}
        </CardContent>
      </Card>

      {/* URLs */}
      <Card>
        <CardContent className="p-5 space-y-3">
          <h2 className="text-lg font-semibold">Extracted URLs</h2>
          {urls.length === 0 ? (
            <Empty label="URLs" />
          ) : (
            <>
              <AddressWarning />
              <LinkList links={urls.filter(u => !u.in_menu)} />
            </>
          )}
          {menuLinks.length > 0 && (
            <details>
              <summary className="cursor-pointer text-sm text-muted-foreground">
                {menuLinks.length} menu links that most pages of this site have
              </summary>
              <div className="mt-3 space-y-3">
                <LinkList links={menuLinks} />
              </div>
            </details>
          )}
        </CardContent>
      </Card>

      {/* Images (TEXT ONLY) */}
      <Card>
        <CardContent className="p-5 space-y-3">
          <h2 className="text-lg font-semibold">Images (Metadata)</h2>
          {images.length === 0 ? (
            <Empty label="images" />
          ) : (
            <>
              <AddressWarning />
              <LongList items={images}>
                {shown => shown.map((img, i) => (
                  <ArtifactRow
                    key={i}
                    label={cleanTitle(img.alt_text) || "Image"}
                    value={img.image_url}
                    copyLabel="Copy address"
                  />
                ))}
              </LongList>
            </>
          )}
        </CardContent>
      </Card>

      {/* Back */}
      <Button
        variant="ghost"
        onClick={() => {
          window.history.pushState({}, '', '/my-scraps')
          window.dispatchEvent(new PopStateEvent('popstate'))
        }}
      >
        ← Back to sessions
      </Button>
    </div>
  );
}
