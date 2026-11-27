"use client";

import { useRef, useState, type PointerEvent } from "react";
import { assetUrl } from "@/lib/api";
import type { EvidenceItem } from "@/lib/evidence";
import { cleanQuote, domainOf } from "@/lib/labels";

interface EvidenceImageProps {
  item: EvidenceItem;
  size: "card" | "large";
  onOpen?: () => void;
}

export default function EvidenceImage({ item, size, onOpen }: EvidenceImageProps) {
  const [viewIndex, setViewIndex] = useState(0);
  const view = item.views[viewIndex] ?? item.views[0];
  const large = size === "large";

  return (
    <figure className="flex min-w-0 flex-col">
      {item.views.length > 1 ? (
        <div role="tablist" aria-label="Evidence views" className="mb-3 flex gap-5 border-b border-line/10">
          {item.views.map((candidate, index) => (
            <button
              key={candidate.src}
              type="button"
              role="tab"
              aria-selected={index === viewIndex}
              onClick={() => setViewIndex(index)}
              className={`-mb-px cursor-pointer border-b-2 pb-2 text-[13px] font-medium transition-colors duration-200 ${
                index === viewIndex ? "border-ink text-ink" : "border-transparent text-muted hover:text-ink"
              }`}
            >
              {candidate.label}
            </button>
          ))}
        </div>
      ) : null}
      {view ? (
        large ? (
          <Magnifier key={view.src} src={assetUrl(view.src)} alt={view.caption} />
        ) : (
          <button
            type="button"
            onClick={onOpen}
            aria-label={`Open the evidence large: ${view.caption}`}
            className="frame group relative block cursor-zoom-in"
          >
            <img
              key={view.src}
              src={assetUrl(view.src)}
              alt={view.caption}
              className="block max-h-[440px] w-full object-contain transition-opacity duration-300 group-hover:opacity-95"
            />
            <span className="label absolute bottom-2 right-2 rounded-[3px] border border-line/15 bg-card px-1.5 py-0.5 text-muted opacity-0 transition-opacity duration-200 group-hover:opacity-100 group-focus-visible:opacity-100">
              Enlarge
            </span>
          </button>
        )
      ) : (
        <QuoteCard item={item} onOpen={large ? undefined : onOpen} />
      )}
      {view ? <figcaption className="label mt-2.5 text-muted">{view.caption}</figcaption> : null}
    </figure>
  );
}

function QuoteCard({ item, onOpen }: { item: EvidenceItem; onOpen?: () => void }) {
  const quote = item.quote ? cleanQuote(item.quote.quote) : "";
  const domain = item.quote ? domainOf(item.quote.url) : item.sources[0] ? domainOf(item.sources[0].url) : "";
  const body = (
    <span className="flex min-h-64 flex-col justify-between gap-8 p-6 text-left sm:p-8">
      <span className="label text-muted">{domain ? `From ${domain}` : "No image for this point"}</span>
      <span data-verbatim className="text-xl leading-snug tracking-[-0.01em] text-ink sm:text-2xl">
        {quote || item.observation || item.title}
      </span>
    </span>
  );
  return onOpen ? (
    <button type="button" onClick={onOpen} className="frame block w-full cursor-pointer bg-tint">
      {body}
    </button>
  ) : (
    <div className="frame bg-tint">{body}</div>
  );
}

function Magnifier({ src, alt }: { src: string; alt: string }) {
  const imageRef = useRef<HTMLImageElement>(null);
  const [lens, setLens] = useState<{ x: number; y: number; width: number; height: number; zoom: number } | null>(null);
  const lensSize = 200;

  function follow(event: PointerEvent<HTMLAnchorElement>) {
    const image = imageRef.current;
    if (event.pointerType !== "mouse" || !image) return;
    const rect = image.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;
    if (x < 0 || y < 0 || x > rect.width || y > rect.height) {
      setLens(null);
      return;
    }
    const zoom = Math.max(2, image.naturalWidth / rect.width);
    setLens({ x, y, width: rect.width, height: rect.height, zoom });
  }

  return (
    <a
      href={src}
      target="_blank"
      rel="noreferrer"
      onPointerMove={follow}
      onPointerLeave={() => setLens(null)}
      className="frame relative mx-auto block w-fit max-w-full cursor-crosshair"
      aria-label="Open the image full size in a new tab"
    >
      <img ref={imageRef} src={src} alt={alt} className="block max-h-[68vh] w-auto max-w-full" />
      {lens ? (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute rounded-md border border-ink/20 bg-card bg-no-repeat shadow-float"
          style={{
            width: lensSize,
            height: lensSize,
            left: lens.x - lensSize / 2,
            top: lens.y - lensSize / 2,
            backgroundImage: `url("${src}")`,
            backgroundSize: `${lens.width * lens.zoom}px ${lens.height * lens.zoom}px`,
            backgroundPosition: `${-(lens.x * lens.zoom - lensSize / 2)}px ${-(lens.y * lens.zoom - lensSize / 2)}px`,
          }}
        />
      ) : null}
    </a>
  );
}
