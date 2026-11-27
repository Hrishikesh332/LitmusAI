"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { vendorInputId } from "@/components/BottomNav";
import { ApiError, startRun } from "@/lib/api";
import { rememberCheck } from "@/lib/recent";

const examples: { domain: string; url: string; hint: string }[] = [
  { domain: "postfix.org", url: "https://www.postfix.org/", hint: "open source mail server" },
  { domain: "keepass.info", url: "https://keepass.info", hint: "password manager" },
  { domain: "bendingspoons.com", url: "https://bendingspoons.com/", hint: "app portfolio owner" },
  { domain: "cadkas.com", url: "https://www.cadkas.com/index.php", hint: "PDF editor shareware" },
  { domain: "nettoeinkommen.de", url: "https://www.nettoeinkommen.de/index.htm", hint: "net income software" },
  { domain: "builder.ai", url: "builder.ai", hint: "collapsed 2025" },
];

export default function UrlForm({
  showExamples = false,
  autoFocus = false,
}: {
  showExamples?: boolean;
  autoFocus?: boolean;
}) {
  const router = useRouter();
  const [value, setValue] = useState("");
  const [starting, setStarting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(input: string) {
    if (starting) return;
    if (!input.trim()) {
      setError("Enter a vendor’s website, for example vendor.com.");
      return;
    }
    const url = toVendorUrl(input);
    if (!url) {
      setError("That doesn’t look like a website address. Try something like vendor.com.");
      return;
    }
    setStarting(input);
    setError(null);
    try {
      const runId = await startRun(url);
      rememberCheck({ runId, url, at: Date.now() });
      router.push(`/r/${encodeURIComponent(runId)}`);
      setStarting(null);
    } catch (failure) {
      setError(
        failure instanceof ApiError
          ? failure.message
          : "The agent isn’t answering right now. Give it a moment and try again.",
      );
      setStarting(null);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(value);
  }

  return (
    <div className="w-full">
      <form onSubmit={handleSubmit} noValidate>
        <label htmlFor={vendorInputId} className="label text-muted">
          Vendor website
        </label>
        <div className="mt-2 flex h-14 items-center rounded-lg border border-line/20 bg-card pl-4 pr-1.5 transition-[border-color,box-shadow] duration-200 focus-within:border-ink focus-within:shadow-soft">
          {/^[a-z][a-z0-9+.-]*:\/\//i.test(value) ? null : (
            <span aria-hidden="true" className="hidden select-none font-mono text-sm text-muted/70 sm:inline">
              https://
            </span>
          )}
          <input
            id={vendorInputId}
            type="text"
            inputMode="url"
            name="url"
            value={value}
            onChange={(event) => {
              setValue(event.target.value);
              setError(null);
            }}
            placeholder="vendor.com"
            aria-describedby="url-hint url-error"
            aria-invalid={error ? true : undefined}
            autoComplete="off"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            autoFocus={autoFocus}
            readOnly={starting !== null}
            className="min-w-0 flex-1 bg-transparent font-mono text-base text-ink outline-none placeholder:text-muted/50 focus-visible:outline-none read-only:opacity-60 sm:pl-0.5"
          />
          <span id="url-hint" className="mr-3 hidden items-center gap-1.5 text-xs text-muted md:flex">
            <kbd className="rounded border border-line/15 bg-bg px-1.5 py-0.5 font-mono text-[11px]">Enter</kbd>
            to run
          </span>
          <button
            type="submit"
            disabled={starting !== null}
            className="inline-flex h-11 shrink-0 cursor-pointer items-center rounded-md bg-ink px-5 text-sm font-medium text-bg transition-colors duration-200 hover:bg-accent disabled:cursor-default disabled:opacity-70"
          >
            {starting === value && starting !== null ? "Starting" : "Check"}
          </button>
        </div>
        <p id="url-error" role="alert" className="mt-3 min-h-5 text-sm text-rust">
          {error}
        </p>
      </form>
      {showExamples ? (
        <div className="mt-8">
          <p className="label text-muted">Try a known case</p>
          <ul className="mt-3 grid grid-cols-2 border-t border-line/10 sm:grid-cols-3">
            {examples.map((example) => (
              <li key={example.domain} className="border-b border-line/10">
                <button
                  type="button"
                  onClick={() => void run(example.url)}
                  disabled={starting !== null}
                  className="group flex w-full cursor-pointer flex-col items-start py-3 pr-3 text-left disabled:cursor-default"
                >
                  <span className="text-[15px] font-medium text-ink transition-colors duration-200 group-hover:text-accent">
                    {example.domain}
                  </span>
                  <span className="mt-0.5 font-mono text-[11px] text-muted">
                    {starting === example.url ? "starting" : example.hint}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function toVendorUrl(input: string): string | null {
  const trimmed = input.trim();
  if (/\s/.test(trimmed)) return null;
  const withScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  try {
    const parsed = new URL(withScheme);
    const isWeb = parsed.protocol === "https:" || parsed.protocol === "http:";
    const hasHost = /\.[a-z]{2,}$/i.test(parsed.hostname) || parsed.hostname === "localhost";
    return isWeb && hasHost ? parsed.toString() : null;
  } catch {
    return null;
  }
}
