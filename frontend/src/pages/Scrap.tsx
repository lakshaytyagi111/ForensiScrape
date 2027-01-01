import { useRef, useState } from "react";
import AppLink from "../components/AppLink";
import LimitUsage from "../components/LimitUsage";
import LongList from "../components/LongList";
import LongText from "../components/LongText";
import SaveToCase from "../components/SaveToCase";
import { Button } from "../components/ui/button";
import { useNewQuery } from "../hooks/useNewQuery";
import { useScrapeJob, type ScrapeResult } from "../hooks/useScrapeJob";
import { SCRAPE_LIMITS } from "../services/limits";

type BlockType = Exclude<keyof ScrapeResult, 'session_id' | 'final_url' | 'fetched_at'>;

const BLOCKS: { type: BlockType; title: string; badge: string }[] = [
  { type: "html_content", title: "HTML Content", badge: "bg-blue-100 text-blue-800" },
  { type: "crypto_addresses", title: "Crypto Addresses", badge: "bg-gray-100 text-gray-800" },
  { type: "mail", title: "E-mail addresses found", badge: "bg-yellow-100 text-yellow-800" },
  { type: "urls", title: "URLs Found", badge: "bg-cyan-100 text-cyan-800" },
  { type: "images_data", title: "Images Found", badge: "bg-purple-100 text-purple-800" },
];

const time = (value: string) => new Date(value).toLocaleString();

export default function Scrap() {
  const [url, setUrl] = useState(() => new URLSearchParams(window.location.search).get("url") ?? "");
  useNewQuery("url", setUrl);
  const [forceRefresh, setForceRefresh] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const job = useScrapeJob();
  const startButton = useRef<HTMLButtonElement>(null);
  const error = formError || job.error;

  /* ---------------- Render helpers ---------------- */
  const renderHtmlContent = (data: ScrapeResult['html_content']) => {
    try {
      return (
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-2 text-sm">
            <div><strong>Page Title:</strong> {data?.title || 'N/A'}</div>
            <div>
              <strong>Page Redirects:</strong><br />
              {data?.redirects?.length ? data.redirects.map((r, idx) => (
                <div key={idx} className="break-all">{r.url || 'Unknown'}</div>
              )) : 'N/A'}
            </div>
            <div className="break-all"><strong>Page Favicon:</strong> {data?.favicon || 'N/A'}</div>
            <div><strong>Content Length:</strong> {data?.content ? data.content.length : 0} characters</div>
            <div><strong>Meta Description:</strong> {data?.meta_description || 'N/A'}</div>
          </div>
          <div>
            <strong className="text-sm">HTML Content:</strong>
            <LongText text={data?.content || 'No content'} />
          </div>
        </div>
      );
    } catch (err) {
      return <div className="text-danger text-sm">Error rendering HTML content: {String(err)}</div>;
    }
  };

  const renderUrls = (data: ScrapeResult['urls']) => {
    try {
      const urlObjects = data.urls;

      return (
        <div className="space-y-3">
          <div className="text-sm"><strong>Total URLs:</strong> {urlObjects.length}</div>
          <LongList items={urlObjects}>{shown => (
            <div className="overflow-x-auto">
              <table className="w-full text-sm border-collapse">
                <thead className="bg-muted/50">
                  <tr>
                    <th className="border p-2 text-left w-[30%]">Text</th>
                    <th className="border p-2 text-left">URL</th>
                  </tr>
                </thead>
                <tbody>
                  {urlObjects.length > 0 ? shown.map((obj, idx) => (
                    <tr key={idx} className="hover:bg-muted/30">
                      <td className="border p-2 [overflow-wrap:anywhere]">{obj?.text || '—'}</td>
                      <td className="border p-2">
                        <code className="text-xs break-all">{obj?.url || '—'}</code>
                      </td>
                    </tr>
                  )) : (
                    <tr>
                      <td colSpan={2} className="border p-2 text-center text-muted-foreground">No URLs found</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}</LongList>
        </div>
      );
    } catch (err) {
      return <div className="text-danger text-sm">Error rendering URLs: {String(err)}</div>;
    }
  };

  const renderMails = (data: ScrapeResult['mail']) => {
    try {
      const regular = data.regular_mails;
      const maybe = data.maybe_mails;

      return (
        <div className="space-y-4">
          <div>
            <div className="text-sm mb-2"><strong>E-mail addresses:</strong> {regular.length}</div>
            <div className="bg-muted/50 p-3 rounded-md max-h-[200px] overflow-y-auto">
              {regular.length > 0 ? (
                <LongList items={regular}>{shown => shown.map((email, idx) => (
                  <div key={idx} className="text-xs mb-1 break-all"><code>{email || 'Unknown'}</code></div>
                ))}</LongList>
              ) : (
                <div className="text-sm text-muted-foreground">No e-mail addresses found</div>
              )}
            </div>
          </div>
          <div>
            <div className="text-sm mb-2"><strong>Possible addresses, rebuilt from disguised text. Check them on the page.</strong> ({maybe.length})</div>
            <div className="bg-muted/50 p-3 rounded-md max-h-[200px] overflow-y-auto">
              {maybe.length > 0 ? (
                <LongList items={maybe}>{shown => shown.map((email, idx) => (
                  <div key={idx} className="text-xs mb-1 break-all"><code>{email || 'Unknown'}</code></div>
                ))}</LongList>
              ) : (
                <div className="text-sm text-muted-foreground">None found</div>
              )}
            </div>
          </div>
        </div>
      );
    } catch (err) {
      return <div className="text-danger text-sm">Error rendering e-mail addresses: {String(err)}</div>;
    }
  };

  const renderCrypto = (data: ScrapeResult['crypto_addresses']) => {
    try {
      const cryptoData = data.crypto_addresses;
      const entries = Object.entries(cryptoData);

      return (
        <div className="space-y-4">
          <div className="text-sm"><strong>Total Blockchains:</strong> {entries.length}</div>
          {entries.length > 0 ? entries.map(([blockchain, addresses]) => (
            <div key={blockchain}>
              <h6 className="text-sm font-semibold uppercase mb-2">{blockchain || 'Unknown'}</h6>
              <LongList items={addresses}>{shown => (
              <div className="overflow-x-auto">
                <table className="w-full text-sm border-collapse">
                  <thead className="bg-muted/50">
                    <tr>
                      <th className="border p-2 text-left w-12">#</th>
                      <th className="border p-2 text-left">Address</th>
                    </tr>
                  </thead>
                  <tbody>
                    {addresses.length > 0 ?
                      shown.map((addr, idx) => (
                        <tr key={idx} className="hover:bg-muted/30">
                          <td className="border p-2">{idx + 1}</td>
                          <td className="border p-2"><code className="text-xs break-all">{addr || 'Invalid'}</code></td>
                        </tr>
                      )) : (
                        <tr>
                          <td colSpan={2} className="border p-2 text-center text-muted-foreground">No addresses found</td>
                        </tr>
                      )
                    }
                  </tbody>
                </table>
              </div>
              )}</LongList>
            </div>
          )) : (
            <div className="text-sm text-muted-foreground">No crypto addresses found</div>
          )}
        </div>
      );
    } catch (err) {
      return <div className="text-danger text-sm">Error rendering crypto addresses: {String(err)}</div>;
    }
  };

  const renderImages = (data: ScrapeResult['images_data']) => {
    try {
      const { images } = data;

      return (
        <div className="space-y-4">
          <div className="text-sm"><strong>Total Images:</strong> {images.length}</div>
          <p className="text-sm text-muted-foreground">Images are never downloaded. Only their address and description are saved.</p>
          <LongList items={images}>{shown => (
            <div className="overflow-x-auto">
              <table className="w-full text-sm border-collapse">
                <thead className="bg-muted/50">
                  <tr>
                    <th className="border p-2 text-left w-12">#</th>
                    <th className="border p-2 text-left">Description</th>
                    <th className="border p-2 text-left">Address</th>
                  </tr>
                </thead>
                <tbody>
                  {images.length > 0 ? shown.map((img, idx) => (
                    <tr key={idx} className="hover:bg-muted/30">
                      <td className="border p-2">{idx + 1}</td>
                      <td className="border p-2 [overflow-wrap:anywhere]">{img.alt || '—'}</td>
                      <td className="border p-2"><code className="text-xs break-all">{img.url}</code></td>
                    </tr>
                  )) : (
                    <tr>
                      <td colSpan={3} className="border p-2 text-center text-muted-foreground">No images found</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}</LongList>
        </div>
      );
    } catch (err) {
      return <div className="text-danger text-sm">Error rendering images: {String(err)}</div>;
    }
  };

  const renderers: Record<BlockType, (result: ScrapeResult) => React.ReactNode> = {
    html_content: r => renderHtmlContent(r.html_content),
    urls: r => renderUrls(r.urls),
    mail: r => renderMails(r.mail),
    crypto_addresses: r => renderCrypto(r.crypto_addresses),
    images_data: r => renderImages(r.images_data),
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (job.busy) return;
    if (!url.trim()) {
      setFormError("Enter an address");
      return;
    }
    setFormError(null);
    job.start(url, forceRefresh);
  };

  /* ---------------- UI ---------------- */
  return (
    <div className="max-w-5xl mx-auto space-y-6 sm:p-8">
      <h1 className="text-2xl font-semibold">Web Intelligence Scraper</h1>

      <form onSubmit={submit} className="rounded-lg border bg-card p-4 space-y-3">
        <div className="flex flex-col gap-3 md:flex-row">
          <input
            value={url}
            onChange={e => setUrl(e.target.value)}
            placeholder="Enter target URL"
            aria-label="Target URL"
            className="min-w-0 flex-1 rounded-md border border-input px-3 py-2 bg-background"
          />

          <button
            ref={startButton}
            type="submit"
            aria-disabled={job.busy}
            className="rounded-md bg-primary text-primary-foreground px-4 py-2 hover:opacity-90 aria-disabled:opacity-50 aria-disabled:cursor-not-allowed"
          >
            {job.busy ? "Processing…" : "Start"}
          </button>
          {job.canCancel && (
            <Button type="button" variant="outline" className="h-auto min-h-9" onClick={async () => { if (await job.cancel()) startButton.current?.focus(); }}>Cancel</Button>
          )}
        </div>

        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          <input
            type="checkbox"
            checked={forceRefresh}
            onChange={e => setForceRefresh(e.target.checked)}
          />
          Scrape again even if a recent result exists
        </label>
        <LimitUsage names={SCRAPE_LIMITS} version={`${job.starting} ${job.busy}`} />
        <p className="text-xs text-muted-foreground">
          Saved pages are shared: other users of this installation can open them. Your chats and cases are not.
        </p>
      </form>

      {error && (
        <div role="alert" className="p-4 rounded-md bg-red-50 border border-red-200 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Always there, or a screen reader would not say the end. The box below shows it to the others */}
      <div role="status" className={job.busy ? "flex items-center gap-3 text-sm text-muted-foreground" : job.cancelled ? "text-sm" : "sr-only"}>
        {job.busy && (
          <>
            <div className="motion-safe:animate-spin w-4 h-4 border-2 border-current border-t-transparent rounded-full" />
            {job.offline
              ? "The app is not running, or this browser cannot reach it. Your scrape is not lost. Asking again…"
              : job.message || "Waiting for the server…"}
          </>
        )}
        {!job.busy && job.cancelled && "Cancelled. Nothing was saved."}
        {!job.busy && job.result && `Finished. Saved as page ${job.result.session_id}.`}
      </div>

      {job.result && (
        <div className="space-y-3">
          <div className="space-y-3 rounded-lg border bg-card p-4 text-sm shadow-sm">
            <h2 className="text-lg font-semibold">Saved as page {job.result.session_id}</h2>
            <p className="break-all">{job.result.final_url}</p>
            <p className="text-muted-foreground">
              {job.reused
                ? `This is an earlier copy from ${time(job.result.fetched_at)}. The site was not opened now. To fetch it again, tick the box above and press Start.`
                : `Fetched ${time(job.result.fetched_at)}`}
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm" asChild>
                <AppLink href={`/scrap-detail/${job.result.session_id}/${encodeURIComponent(job.result.final_url)}`}>Open the saved page</AppLink>
              </Button>
              <SaveToCase key={job.result.session_id} item={{ session_id: job.result.session_id }} />
            </div>
          </div>
          {BLOCKS.map(({ type, title, badge }) => (
            <div key={type} className="rounded-lg border bg-card p-4 shadow-sm">
              <span className={`px-3 py-1 rounded-full text-xs font-semibold ${badge}`}>{title}</span>
              <div className="mt-3">{renderers[type](job.result!)}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
