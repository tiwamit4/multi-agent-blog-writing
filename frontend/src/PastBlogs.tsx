import { useId, useState } from "react";
import type { RunSnapshot } from "./types";

const recentBlogCount = 3;

export default function PastBlogs({ runs, disabled, onOpen, onDelete }: {
  runs: RunSnapshot[];
  disabled: boolean;
  onOpen: (run: RunSnapshot) => void;
  onDelete: (run: RunSnapshot) => void;
}) {
  const [showMore, setShowMore] = useState(false);
  const olderId = useId();
  const articles = runs.filter(item => item.current_state.final?.trim());

  function renderArticle(item: RunSnapshot) {
    const { plan, topic, article_version_id: version } = item.current_state;
    const title = plan?.blog_title ?? topic ?? "Saved blog";
    return <div className="saved-blog-row" key={item.run_id}>
      <button type="button" className="history-item" disabled={disabled} onClick={() => onOpen(item)}>
        {title}
        {version && <small>Version {version.slice(0, 8)}</small>}
      </button>
      <button type="button" className="delete-button" aria-label={`Delete ${title}`}
        disabled={disabled} onClick={() => onDelete(item)}>Delete</button>
    </div>;
  }

  return <details className="sidebar-group past-blogs" onToggle={event => {
    if (!event.currentTarget.open) setShowMore(false);
  }}>
    <summary>Past blogs</summary>
    {articles.length ? articles.slice(0, recentBlogCount).map(renderArticle) : <p className="caption">No saved blogs found.</p>}
    {articles.length > recentBlogCount && <>
      <button type="button" className="past-blogs-more" aria-expanded={showMore} aria-controls={olderId}
        onClick={() => setShowMore(previous => !previous)}>{showMore ? "Show less" : "Show more"}</button>
      <div id={olderId} hidden={!showMore}>{showMore && articles.slice(recentBlogCount).map(renderArticle)}</div>
    </>}
  </details>;
}
