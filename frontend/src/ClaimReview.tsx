import { useMemo } from "react";
import type { ClaimStatus, EvidenceItem, SectionDraft } from "./types";

export function claimCandidates(markdown: string): string[] {
  const prose = [];
  let fence = "";
  for (const line of markdown.split(/\r?\n/)) {
    const marker = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
    if (fence) {
      if (marker && marker[1].startsWith(fence) && !marker[2].trim()) fence = "";
    } else if (marker) {
      fence = marker[1];
      prose.push("");
    } else if (!/^( {0,3}#| {4}|\t)/.test(line)) {
      prose.push(line);
    }
  }
  return [...new Set(prose.join("\n").split(/\n\s*\n/)
    .map(block => block.trim()).filter(block => {
      const text = block.replace(/https?:\/\/[^\s)>]+/gi, "");
      return /\d|["\u201c\u201d]|^>|\b(than|versus|outperform\w*|faster|slower|higher|lower|more|less)\b/im.test(text);
    }))];
}

export default function ClaimReview({ section, sources, onChange }: {
  section: SectionDraft; sources?: EvidenceItem[]; onChange: (section: SectionDraft) => void;
}) {
  const claims = useMemo(() => claimCandidates(section.markdown), [section.markdown]);
  const approved = sources?.filter(source => /^https?:\/\//i.test(source.url));
  return <details className="claim-review">
    <summary>Claim review ({claims.length} flagged)</summary>
    {!claims.length && <p className="caption">No candidate claims flagged.</p>}
    {claims.length > 0 && <div className={approved ? "claim-review-grid" : "claim-review-list"}>
      <ol>{claims.map((claim, index) => <li key={claim}>
        <p className="claim-excerpt">{claim}</p>
        <label>Claim {index + 1} review
          <select value={section.claim_reviews?.[claim] ?? ""} onChange={event => {
            const value = event.target.value as ClaimStatus | "";
            const reviews = Object.fromEntries(claims.filter(key => key !== claim && section.claim_reviews?.[key])
              .map(key => [key, section.claim_reviews![key]]));
            if (value) reviews[claim] = value;
            onChange({ ...section, claim_reviews: reviews });
          }}>
            <option value="">Not reviewed</option>
            <option value="verified">Verified</option>
            <option value="needs-evidence">Needs evidence</option>
          </select>
        </label>
      </li>)}</ol>
      {approved && <div><h3>Approved source excerpts</h3>
        {approved.length ? <ul>{approved.map((source, index) => <li key={index}>
          <a href={source.url} target="_blank" rel="noreferrer">{source.title || source.url}</a>
          {source.snippet && <p className="caption">{source.snippet}</p>}
        </li>)}</ul> : <p>No approved sources.</p>}
      </div>}
    </div>}
  </details>;
}
